import axe from 'axe-core'
import { type ElectronApplication, type Page, _electron as electron, expect } from '@playwright/test'
import { mkdtempSync, rmSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'

export const appDir = resolve(__dirname, '..')
export const evidenceDir = join(appDir, 'evidence')
const mockServer = join(appDir, 'tests', 'mock-daemon', 'server.mjs')

export const STATIONS = [
  'intake',
  'analysis',
  'route',
  'build',
  'numeric_verify',
  'visual_verify',
  'mesh_prep',
  'printability',
  'slice',
  'feedback',
  'deliver'
]

async function freePort(): Promise<number> {
  return new Promise((res, rej) => {
    const s = createServer()
    s.listen(0, '127.0.0.1', () => {
      const { port } = s.address() as { port: number }
      s.close(() => res(port))
    })
    s.on('error', rej)
  })
}

export interface MockStats {
  pid: number
  token: string
  port: number
  sseConnects: { run_id: string; lastEventId: string | null }[]
  runs: {
    id: string
    status: string
    revision: number
    lastSeq: number
    answers: Record<string, string>
    submissions: number
  }[]
  decisionsKeyed: number
  decisionsRefused: number
  keyLeaks: number
  decisionKey: string | null
  allowedFolders: string[]
}

export interface Launched {
  app: ElectronApplication
  page: Page
  stats(): Promise<MockStats>
  control(path: string): Promise<unknown>
  close(): Promise<void>
}

/** Starts the Electron app with the mock daemon (scenario-scripted) as its daemon process. */
export async function launch(
  scenario: Record<string, unknown> = {},
  env: Record<string, string> = {},
  /** Reuse a user-data folder (a "restart" of the app); the caller removes it. */
  opts: { userData?: string; decisionKey?: 'required' | 'optional' | null } = {}
): Promise<Launched> {
  const controlPort = await freePort()
  const userData = opts.userData ?? mkdtempSync(join(tmpdir(), 'cadai-e2e-'))
  const cmd = [
    process.execPath,
    mockServer,
    '--parent-watch',
    // Like the real default command line: the mock refuses decisions that come without the app's key.
    ...(opts.decisionKey === null ? [] : ['--decision-key', opts.decisionKey ?? 'required']),
    '--control-port',
    String(controlPort),
    '--scenario',
    JSON.stringify({ stationMs: 150, ...scenario })
  ]
  const app = await electron.launch({
    args: [appDir, `--user-data-dir=${userData}`],
    cwd: appDir,
    env: { ...process.env, CADAI_DAEMON_CMD: JSON.stringify(cmd), CADAI_GUIDE: 'off', ...env }
  })
  const page = await app.firstWindow()
  const control = async (path: string): Promise<unknown> =>
    (await fetch(`http://127.0.0.1:${controlPort}${path}`)).json()
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'connected')
  return {
    app,
    page,
    control,
    stats: () => control('/stats') as Promise<MockStats>,
    close: async () => {
      await app.close().catch(() => {})
      if (!opts.userData) rmSync(userData, { recursive: true, force: true })
    }
  }
}

export const isAlive = (pid: number): boolean => {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

export async function waitDead(pid: number, ms = 10_000): Promise<boolean> {
  const end = Date.now() + ms
  while (Date.now() < end) {
    if (!isAlive(pid)) return true
    await new Promise((r) => setTimeout(r, 100))
  }
  return false
}

/** New project -> input text -> start the line (mouse). */
export async function startRun(page: Page, text = '40x60 mm, 4 delikli L braket'): Promise<void> {
  await page.getByTestId('project-name').fill('L braket')
  await page.getByTestId('create-project').click()
  await page.getByTestId('brief-text').fill(text)
  await page.getByTestId('start-run').click()
}

export const station = (page: Page, id: string) => page.getByTestId(`station-${id}`)

const THEME_VALUE = { Açık: 'light', Koyu: 'dark', Sistem: 'system' } as const

export async function setTheme(page: Page, theme: keyof typeof THEME_VALUE): Promise<void> {
  // The radio input overlays its label text (visually hidden), so it is the click target.
  await page.getByTestId('theme').locator(`input[value="${THEME_VALUE[theme]}"]`).click()
}

/**
 * Runs axe-core inside the page. (@axe-core/playwright opens a second page, which Electron does not
 * support, so the engine is injected directly.)
 */
export async function expectNoViolations(page: Page, label: string): Promise<void> {
  // Colour transitions in flight (a theme switch, a button appearing) give axe in-between colours: let them end.
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => undefined))
    )
  )
  await page.evaluate(axe.source)
  const violations = await page.evaluate(async () => {
    const results = await (window as unknown as { axe: typeof axe }).axe.run(document, {
      runOnly: {
        type: 'tag',
        values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']
      }
    })
    return results.violations.map(
      (v) =>
        `${v.id}: ${v.nodes
          .map(
            (n) => `${n.target.join(' ')}${v.id === 'color-contrast' ? ` [${n.any[0]?.message ?? ''}]` : ''}`
          )
          .join(' | ')}`
    )
  })
  expect(violations, `axe violations in ${label}`).toEqual([])
}

/** What a Claude (MCP) session would do, straight against the mock daemon's HTTP API. */
export function agentApi(stats: MockStats) {
  const base = `http://127.0.0.1:${stats.port}`
  const post = (path: string, body: unknown = {}): Promise<Response> =>
    fetch(`${base}${path}`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${stats.token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    })
  return {
    submit: (runId: string, station: string, workId: string, content: string) =>
      post(`/v1/runs/${runId}/submissions`, { station, work_id: workId, content }),
    advance: (runId: string) => post(`/v1/runs/${runId}/advance`)
  }
}

/**
 * True layout check: nothing may poke out of the page or out of the panel it sits in, and no panel may
 * scroll sideways. Returns the offending elements (empty = fine).
 */
export async function layoutOverflow(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const out: string[] = []
    const doc = document.scrollingElement!
    if (doc.scrollWidth > window.innerWidth + 1)
      out.push(`document scrolls sideways (${doc.scrollWidth} > ${window.innerWidth})`)
    for (const region of document.querySelectorAll<HTMLElement>(
      '[data-region], .topbar, .statusbar, .toast'
    )) {
      if (region.scrollWidth > region.clientWidth + 1)
        out.push(
          `${region.dataset.region ?? region.className} scrolls sideways (${region.scrollWidth} > ${region.clientWidth})`
        )
      const box = region.getBoundingClientRect()
      for (const el of region.querySelectorAll<HTMLElement>('*')) {
        if (
          el.closest(
            '[hidden], details:not([open]) > :not(summary), .sr-only, .view-keys, .xterm-helpers, .xterm-char-measure-element, .live-region'
          )
        )
          continue
        const r = el.getBoundingClientRect()
        if (r.width === 0 || r.height === 0) continue
        if (r.right > box.right + 1 || r.left < box.left - 1)
          out.push(
            `${region.dataset.region ?? region.className} > <${el.tagName.toLowerCase()} ${el.className}> sticks out by ${Math.round(Math.max(r.right - box.right, box.left - r.left))}px: ${(el.textContent ?? '').slice(0, 30)}`
          )
      }
    }
    return out.slice(0, 12)
  })
}

/** Pixels of the 3D canvas (the renderer keeps its drawing buffer): the corner colour, the brightest pixel and how many pixels differ from the background. */
export async function canvasStats(page: Page): Promise<{
  corner: number[]
  cornerLum: number
  maxLum: number
  nonBackground: number
  width: number
  height: number
}> {
  return page.evaluate(() => {
    const canvas = document.querySelector<HTMLCanvasElement>('[data-testid="viewer-canvas"] canvas')!
    const copy = document.createElement('canvas')
    copy.width = canvas.width
    copy.height = canvas.height
    const g = copy.getContext('2d')!
    g.drawImage(canvas, 0, 0)
    const { data } = g.getImageData(0, 0, copy.width, copy.height)
    const lum = (r: number, gr: number, b: number): number => 0.2126 * r + 0.7152 * gr + 0.0722 * b
    const bg = [data[0]!, data[1]!, data[2]!]
    let max = 0
    let diff = 0
    for (let i = 0; i < data.length; i += 4) {
      const l = lum(data[i]!, data[i + 1]!, data[i + 2]!)
      if (l > max) max = l
      if (
        Math.abs(data[i]! - bg[0]!) + Math.abs(data[i + 1]! - bg[1]!) + Math.abs(data[i + 2]! - bg[2]!) >
        24
      )
        diff++
    }
    return {
      corner: bg,
      cornerLum: lum(bg[0]!, bg[1]!, bg[2]!),
      maxLum: max,
      nonBackground: diff,
      width: copy.width,
      height: copy.height
    }
  })
}

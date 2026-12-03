// Helpers for the "Yapay zekâ" panel suites: a launch with the FAKE AI program (tests/fake-ai/), a private
// data directory, and readers for what the fake wrote down about its own process.
import { type Page, expect } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, realpathSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { type Launched, appDir, isAlive, launch, waitDead } from './fixtures'

export const FAKE_AI = join(appDir, 'tests', 'fake-ai', 'fake-ai.mjs')

export interface FakeRecord {
  event: string
  [key: string]: unknown
}

export interface AiLaunched extends Launched {
  dataDir: string
  /** The folder the fake AI program runs in (outside `dataDir`). */
  workspace: string
  record: string
  /** Everything the fake wrote down (JSON lines), oldest first. */
  events(): FakeRecord[]
  start(): FakeRecord | undefined
  /** All text the fake received as input, joined. */
  inputText(): string
}

const dirs: string[] = []
export function cleanupAiDirs(): void {
  dirs.splice(0).forEach((d) => rmSync(d, { recursive: true, force: true }))
}

/** Launches the app (mock daemon) with the fake AI program as "the" AI program and a private data folder. */
export async function launchAi(
  scenario: Record<string, unknown> = {},
  env: Record<string, string> = {},
  opts: { userData?: string } = {}
): Promise<AiLaunched> {
  const dataDir = realpathSync(mkdtempSync(join(tmpdir(), 'cadai-ai-data-')))
  dirs.push(dataDir)
  // The program's working folder is outside the data folder (it is not the app's data); a private one per launch.
  const workspace = realpathSync(mkdtempSync(join(tmpdir(), 'cadai-ai-work-')))
  dirs.push(workspace)
  const record = join(dataDir, 'fake-ai-record.jsonl')
  const h = await launch(
    scenario,
    {
      CADAI_DATA_DIR: dataDir,
      CADAI_AI_WORKSPACE: workspace,
      CADAI_AI_BIN: FAKE_AI,
      FAKE_AI_RECORD: record,
      FAKE_USER_SETTING: 'from-the-users-environment',
      ANTHROPIC_BASE_URL: 'https://model-routing.example/api',
      CLAUDECODE: '1', // a nested-session mark inherited from a parent session: must not reach the program
      ...env
    },
    opts
  )
  const events = (): FakeRecord[] => {
    try {
      return readFileSync(record, 'utf8')
        .split('\n')
        .filter(Boolean)
        .map((l) => JSON.parse(l) as FakeRecord)
    } catch {
      return []
    }
  }
  return {
    ...h,
    dataDir,
    workspace,
    record,
    events,
    start: () => events().find((e) => e.event === 'start'),
    inputText: () =>
      events()
        .filter((e) => e.event === 'input')
        .map((e) => String(e.data))
        .join('')
  }
}

export const panel = (page: Page) => page.getByTestId('ai-panel')
export const terminal = (page: Page) => page.getByTestId('ai-terminal')

export async function openPanel(page: Page): Promise<void> {
  if ((await page.getByTestId('ai-toggle').getAttribute('aria-expanded')) !== 'true') {
    await page.getByTestId('ai-toggle').click()
  }
  await expect(panel(page)).toBeVisible()
}

/** Opens the panel and starts the fake with an optional first message; waits for its banner. */
export async function startFake(page: Page, prompt?: string): Promise<void> {
  await openPanel(page)
  if (prompt !== undefined) await page.getByTestId('ai-prompt').fill(prompt)
  await expect(page.getByTestId('ai-client-claude-code-state')).toContainText('Bulundu')
  await page.getByTestId(prompt === undefined ? 'ai-terminal-only' : 'ai-start-btn').click()
  await expect(terminal(page)).toContainText('FAKE-AI READY')
}

export async function waitForEvent(
  h: AiLaunched,
  pred: (e: FakeRecord) => boolean,
  what: string,
  ms = 10_000
): Promise<FakeRecord> {
  let found: FakeRecord | undefined
  await expect
    .poll(
      () => {
        found = h.events().find(pred)
        return found !== undefined
      },
      { timeout: ms, message: `waiting for ${what}` }
    )
    .toBe(true)
  return found!
}

export { isAlive, waitDead }

/** Process ids whose command line contains `needle` (ps). */
export function pidsWith(needle: string): number[] {
  const out = execFileSync('ps', ['-axo', 'pid=,command='], { encoding: 'utf8' })
  return out
    .split('\n')
    .map((l) => /^\s*(\d+)\s+(.*)$/.exec(l))
    .filter((m): m is RegExpExecArray => m !== null && m[2]!.includes(needle) && Number(m[1]) !== process.pid)
    .map((m) => Number(m[1]))
}

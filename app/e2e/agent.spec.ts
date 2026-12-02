import { expect, test } from '@playwright/test'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import {
  type Launched,
  agentApi,
  evidenceDir,
  expectNoViolations,
  launch,
  layoutOverflow,
  setTheme,
  startRun,
  station
} from './fixtures'

let h: Launched
test.afterEach(async () => {
  await h?.close()
})

const tmp: string[] = []
test.afterAll(() => tmp.forEach((d) => rmSync(d, { recursive: true, force: true })))
function tempFile(rel: string, body = 'x'): string {
  const dir = mkdtempSync(join(tmpdir(), 'cadai-e2e-in-'))
  tmp.push(dir)
  const path = join(dir, rel)
  mkdirSync(join(path, '..'), { recursive: true })
  writeFileSync(path, body)
  return path
}

const shot = (page: import('@playwright/test').Page, name: string, theme: 'Açık' | 'Koyu') =>
  page.screenshot({ path: join(evidenceDir, `${name}-${theme === 'Koyu' ? 'koyu' : 'acik'}.png`) })

test('(i) waiting for the AI: calm face, live counter, hidden instructions, polite announcement', async () => {
  h = await launch({ agentAt: 'analysis' })
  const { page } = h
  await startRun(page)

  const row = station(page, 'analysis')
  await expect(row).toHaveAttribute('data-status', 'waiting_agent')
  await expect(row).toContainText('Yapay zekâ bekleniyor')
  await expect(page.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')
  const dock = page.getByTestId('dock-agent')
  await expect(dock).toBeVisible()
  await expect(page.getByTestId('agent-title')).toHaveText('Yapay zekâ bekleniyor: Tasarım özeti')
  await expect(dock).toContainText('2 · Analiz')
  // Not an error, not a question: no alert, no stop band, no decision buttons.
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.getByTestId('dock-halt')).toHaveCount(0)
  await expect(page.getByTestId('retry')).toHaveCount(0)
  await expect(page.getByTestId('live-region-polite')).toHaveText('Yapay zekâ bekleniyor: Tasarım özeti')
  await expect(page.getByTestId('live-region')).toHaveText('')
  await expect(page.getByTestId('viewer')).toContainText('Yapay zekâ bekleniyor: Tasarım özeti')

  // The counter runs.
  const first = await page.getByTestId('agent-elapsed').textContent()
  await expect.poll(() => page.getByTestId('agent-elapsed').textContent(), { timeout: 5000 }).not.toBe(first)

  // No AI client attached: says what to do, with a way to the connection screen (the user's stuck-point).
  await expect(dock).toHaveAttribute('data-agent', 'absent')
  await expect(page.getByTestId('agent-absent')).toContainText(
    'Bu adımı yapay zekâ tamamlar. Yapay zekâ çalışmıyor.'
  )
  // The main action is the in-app AI; the old way is a quiet, advanced link.
  await expect(page.getByTestId('agent-ai-start')).toHaveText('Yapay zekâyı başlat')
  await expect(page.getByTestId('agent-connect')).toHaveText('Gelişmiş: başka bir programdan bağlan')
  await expect(page.getByTestId('agent-absent')).not.toContainText(/claude/i)
  await expect(page.getByTestId('agent-mcp-help')).toHaveCount(0)

  // Raw instructions: hidden by default, opened with the keyboard (native <details>).
  const instructions = page.getByTestId('agent-instructions-design_brief')
  await expect(instructions.locator('pre')).toBeHidden()
  await instructions.locator('summary').focus()
  await page.keyboard.press('Enter')
  await expect(instructions.locator('pre')).toBeVisible()
  await expect(instructions.locator('pre')).toContainText('design brief')
  await page.keyboard.press('Enter')
  await expect(instructions.locator('pre')).toBeHidden()

  // The report panel explains it too.
  await station(page, 'analysis').click()
  await expect(page.getByTestId('report-agent')).toContainText('yapay zekâdan iş bekliyor')

  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(450) // colour transitions of the theme switch must have settled
    await expectNoViolations(page, `waiting for the AI, not connected (${theme})`)
  }
})

test('(i2) evidence: "Yapay zekâ bekleniyor" with and without an AI client, light and dark', async () => {
  mkdirSync(evidenceDir, { recursive: true })
  h = await launch({ agentAt: 'analysis' })
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('dock-agent')).toHaveAttribute('data-agent', 'absent')
  await page.waitForTimeout(2200) // let the counter show a believable time
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(250)
    await shot(page, '5-yapay-zeka-bekleniyor-bagsiz', theme)
  }

  await h.control('/scenario?mcp=1') // an AI client (MCP) attaches; the app notices within a poll
  const dock = page.getByTestId('dock-agent')
  await expect(dock).toHaveAttribute('data-agent', 'connected')
  await expect(page.getByTestId('agent-connected')).toContainText('Yapay zekâ çalışıyor…')
  await expect(page.getByTestId('mcp-badge')).toBeVisible()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(450)
    await expectNoViolations(page, `waiting for the AI, connected (${theme})`)
    await shot(page, '6-yapay-zeka-bekleniyor-bagli', theme)
  }
  // It follows the session leaving, too.
  await h.control('/scenario?mcp=0')
  await expect(dock).toHaveAttribute('data-agent', 'absent')
})

test('(j) the AI submits: "Yapay zekâ gönderdi", the list in the report, then advance continues the line', async () => {
  h = await launch({ agentAt: 'analysis' })
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('dock-agent')).toBeVisible()
  const stats = await h.stats()
  const runId = stats.runs[0]!.id
  const claude = agentApi(stats)

  expect((await claude.submit(runId, 'analysis', 'design_brief', '{"part":"L braket"}')).status).toBe(201)
  await expect(page.getByTestId('toast')).toContainText('Yapay zekâ gönderdi: Tasarım özeti.')
  await expect(page.getByTestId('toast')).toHaveAttribute('data-kind', 'info')
  await expect(page.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor') // a submission alone does not advance
  await station(page, 'analysis').click()
  const item = page.getByTestId('submission')
  await expect(item).toHaveCount(1)
  await expect(item).toContainText('Tasarım özeti')
  await expect(item).toContainText('19 B')
  await expect(item.locator('time')).toHaveAttribute('datetime', /^\d{4}-/)

  expect((await claude.advance(runId)).status).toBe(202)
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await expect(station(page, 'analysis')).toHaveAttribute('data-status', 'passed')
  await expect(page.getByTestId('dock-agent')).toHaveCount(0)
})

test('(k) a "bad" submission leaves the gate closed; a corrected one and Yeniden dene get through', async () => {
  h = await launch({ agentAt: 'analysis' })
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('dock-agent')).toBeVisible()
  const stats = await h.stats()
  const runId = stats.runs[0]!.id
  const claude = agentApi(stats)

  await claude.submit(runId, 'analysis', 'design_brief', 'bad')
  await claude.advance(runId)
  await expect(page.getByTestId('dock-halt')).toBeVisible() // a real gate failure: the red, "Hat durdu" face
  await expect(page.getByTestId('run-pill')).toContainText('Hat durdu')
  await expect(page.getByTestId('halt-check-label')).toHaveText('Gönderim geçerliliği')
  await expect(page.getByTestId('accept')).toBeDisabled()
  await expect(page.getByTestId('dock-agent')).toHaveCount(0)

  await claude.submit(runId, 'analysis', 'design_brief', '{"fixed":true}')
  await expect(page.getByTestId('toast')).toContainText('Yapay zekâ gönderdi')
  await page.getByTestId('retry').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await station(page, 'analysis').click()
  await expect(page.getByTestId('submission')).toHaveCount(2)
})

test('(l) a file the daemon refuses is explained in words (extension, folder), accepted types are listed', async () => {
  mkdirSync(evidenceDir, { recursive: true })
  h = await launch()
  const { page } = h
  await page.getByTestId('project-name').fill('Dosya')
  await page.getByTestId('create-project').click()

  const types = page.getByTestId('dz-types')
  await expect(types).toContainText('PNG, JPG, JPEG, WEBP, HEIC, GIF, BMP, TIF, TIFF')
  await expect(types).toContainText('STL, STEP, STP, 3MF, OBJ, PLY, GLB, DXF, SVG, PDF, TXT, MD, JSON, CSV')
  await expect(types).toContainText('200 MiB')

  const exe = tempFile('tool.exe')
  const secret = tempFile('.ssh/notes.txt')
  const good = tempFile('part.step')
  await page.getByTestId('file-picker').setInputFiles([exe, secret, good])
  await expect(page.getByTestId('attachment')).toHaveCount(3)
  await page.getByTestId('start-run').click()

  const box = page.getByTestId('dz-rejected')
  await expect(box).toBeVisible()
  await expect(box).toHaveAttribute('role', 'alert')
  await expect(box).toContainText('tool.exe')
  await expect(box).toContainText('File type ".exe" is not accepted as a file input.')
  await expect(box).toContainText('Accepted files: stl, step')
  await expect(box).toContainText('notes.txt')
  await expect(box).toContainText('cannot be used as an input')
  await expect(box).toContainText('Copy the file to another folder')
  await expect(page.getByTestId('dz-rejected-reason')).toHaveCount(2)
  await expect(page.getByTestId('start-run')).toBeDisabled()
  await expect(page.getByTestId('run-pill')).not.toContainText('çalışıyor')

  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(250)
    await expectNoViolations(page, `refused file (${theme})`)
    await shot(page, '7-dosya-reddedildi', theme)
  }

  // Remove the two refused files with the keyboard-reachable buttons; the accepted one stays and starts the line.
  await page.getByRole('button', { name: 'tool.exe dosyasını kaldır' }).click()
  await page.getByRole('button', { name: 'notes.txt dosyasını kaldır' }).click()
  await expect(page.getByTestId('dz-rejected')).toHaveCount(0)
  await page.getByTestId('start-run').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await expect(page.getByTestId('tab-input')).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('inputs')).toContainText('part.step')
  await expect(page.getByTestId('inputs')).not.toContainText('tool.exe')
})

const HOSTILE = '<img src=x onerror="window.__pwn=1"><script>window.__pwn=1</script>javascript:window.__pwn=1'
// Right-to-left override + zero-width space (written as code points so no tool rewrites them).
const BIDI = `${String.fromCharCode(0x202e)}rtl${String.fromCharCode(0x200b)}`
const LONG = `${'W'.repeat(240)}_${'0123456789'.repeat(20)}`

test('(m) hostile daemon text: nothing is injected and nothing sticks out of its panel', async () => {
  const text = `${HOSTILE} ${LONG} ${BIDI}`
  h = await launch({
    askAt: 'analysis',
    questions: [{ id: 'q1', text, unit: null, options: [text] }],
    agentAt: 'route',
    agentWork: [{ id: 'brief', kind: 'design_brief', instructions: text }],
    failAt: 'numeric_verify',
    checkMessage: text,
    fixHint: text,
    stationMs: 120
  })
  const { page } = h
  const pwned = (): Promise<unknown> => page.evaluate(() => (window as unknown as { __pwn?: unknown }).__pwn)
  const injected = (): Promise<number> =>
    page.evaluate(
      () =>
        document.querySelectorAll(
          'img, script:not([src]), iframe, a[href^="javascript"], [onerror], [onload]'
        ).length
    )
  const clean = async (label: string): Promise<void> => {
    expect(await pwned(), `${label}: script ran`).toBeUndefined()
    // Our bundle's own <script type=module src> is the only script element allowed.
    expect(await injected(), `${label}: injected element`).toBe(0)
    expect(await layoutOverflow(page), `${label}: layout`).toEqual([])
  }

  // A hostile project name typed by the user comes back from the daemon in every list.
  await page.getByTestId('project-name').fill(`${HOSTILE}${LONG}`)
  await page.getByTestId('create-project').click()
  await page.getByTestId('brief-text').fill('x')
  await clean('empty run')
  await page.getByTestId('start-run').click()

  await expect(page.getByTestId('question-text')).toBeVisible()
  await expect(page.getByTestId('question-text')).toContainText('<img src=x')
  await clean('question')
  await page.getByTestId('question-input').fill(LONG)
  await page.getByTestId('question-submit').click()

  await expect(page.getByTestId('dock-agent')).toBeVisible()
  await page.getByTestId('agent-instructions-brief').locator('summary').click()
  await expect(page.getByTestId('agent-instructions-brief').locator('pre')).toContainText('<script>')
  await clean('waiting for the AI (instructions open)')
  const stats = await h.stats()
  const claude = agentApi(stats)
  await claude.submit(stats.runs[0]!.id, 'route', 'brief', 'ok')
  await claude.submit(stats.runs[0]!.id, 'route', LONG, 'ok') // a work id of hostile length
  await page.getByTestId('tab-report').click()
  await station(page, 'route').click()
  await expect(page.getByTestId('submission')).toHaveCount(2)
  await clean('submission list with a very long id')
  await claude.advance(stats.runs[0]!.id)

  await expect(page.getByTestId('dock-halt')).toBeVisible()
  await expect(page.getByTestId('halt-message')).toContainText('<img src=x')
  await clean('stop strip')
  await station(page, 'numeric_verify').click()
  await page.getByTestId('tab-report').click()
  await clean('report')
  await page.getByTestId('project-button').click()
  await expect(page.getByTestId('projects-dialog')).toBeVisible()
  await expect(layoutOverflow(page)).resolves.toEqual([])
})

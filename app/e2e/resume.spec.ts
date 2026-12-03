// "It is your turn": the app tells the AI session when the line hands the turn back to it after the USER acted.
// Electron + mock daemon + the FAKE AI program (tests/fake-ai). The real AI program is never started.
//
// The timing of the idle check and of the repeated nudges is shortened through the environment of the main process
// (CADAI_AI_IDLE_MS, CADAI_AI_TYPING_MS, CADAI_AI_NUDGE_GAPS_MS, CADAI_AI_STALE_MS). Nothing here waits for "a while to
// pass" without a marker: the fake program records when it is idle, when it gets a line and what the line says.
import { type Page, expect, test } from '@playwright/test'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { agentApi, evidenceDir, expectNoViolations, setTheme } from './fixtures'
import {
  type AiLaunched,
  cleanupAiDirs,
  launchAi,
  openPanel,
  startFake,
  terminal,
  waitForEvent
} from './ai-harness'

let h: AiLaunched
const scratch: string[] = []
test.afterEach(async () => {
  await h?.close()
})
test.afterAll(() => {
  cleanupAiDirs()
  scratch.splice(0).forEach((d) => rmSync(d, { recursive: true, force: true }))
})

/** The user's real case: a design summary, a question about a value, and a new summary after the answer. */
const SCENARIO = { agentAt: 'analysis', askAt: 'analysis', reviseAfterAnswer: true }
const FAST = {
  CADAI_AI_IDLE_MS: '800',
  CADAI_AI_TYPING_MS: '800',
  CADAI_AI_NUDGE_GAPS_MS: '60000,180000',
  CADAI_AI_STALE_MS: '120000'
}

const nudges = (x: AiLaunched) => x.events().filter((e) => e.event === 'nudge')
const lines = (x: AiLaunched) => x.events().filter((e) => e.event === 'line')
const turnLine = (runId: string) =>
  `[cadai app] It is your turn again on run ${runId}: call line status, do the requested work, and continue.`

/** A script file for the fake AI: what it does (HTTP calls to the mock daemon) after it gets the your-turn line. */
async function scriptFor(x: AiLaunched, file: string): Promise<void> {
  const stats = await x.stats()
  writeFileSync(
    file,
    JSON.stringify({
      base: `http://127.0.0.1:${stats.port}`,
      token: stats.token,
      actions: [
        {
          post: '/v1/runs/{run}/submissions',
          body: { station: 'analysis', work_id: 'design_brief', content: '{"updated":true}' }
        },
        { post: '/v1/runs/{run}/advance' }
      ]
    })
  )
}

function scriptPath(): string {
  const dir = mkdtempSync(join(tmpdir(), 'cadai-script-'))
  scratch.push(dir)
  return join(dir, 'script.json')
}

async function startRun(page: Page): Promise<void> {
  await page.getByTestId('project-name').fill('Plaka')
  await page.getByTestId('create-project').click()
  await page.getByTestId('brief-text').fill('40x60 mm plaka')
  await page.getByTestId('start-run').click()
  await expect(page.getByTestId('dock-agent')).toBeVisible()
}

interface Reached {
  runId: string
}

/**
 * The user's session up to the moment that matters: the AI (the test, through the daemon's API) hands in the summary
 * and ENDS ITS TURN; the line asks the user; the user answers in the app with a changed value. Returns when the line
 * waits for the AI again.
 */
async function userAnswers(x: AiLaunched, opts: { aiSession: boolean }): Promise<Reached> {
  const { page } = x
  await startRun(page)
  if (opts.aiSession) {
    await startFake(page)
    await waitForEvent(x, (e) => e.event === 'idle', 'the fake program idle at its prompt')
  }
  const stats = await x.stats()
  const runId = stats.runs[0]!.id
  const api = agentApi(stats)
  expect((await api.submit(runId, 'analysis', 'design_brief', '{"v":1}')).status).toBe(201)
  expect((await api.advance(runId)).status).toBe(202)
  await expect(page.getByTestId('question-text')).toHaveText('Duvar kalınlığı kaç mm?')
  // the AI "said the user has to confirm" and finished its turn: nothing was sent to it
  expect(nudges(x)).toHaveLength(0)
  await page.getByTestId('question-input').fill('2,8') // a changed value
  await page.getByTestId('question-submit').click()
  await expect(page.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')
  expect((await x.stats()).runs[0]!.answers).toEqual({ wall_mm: '2.8' })
  return { runId }
}

test("(a) the user's own session: answer in the app -> the app tells the AI exactly once -> the new summary comes -> the line moves on", async () => {
  const file = scriptPath()
  h = await launchAi(SCENARIO, { ...FAST, FAKE_AI_SCRIPT: file })
  await scriptFor(h, file)
  const { runId } = await userAnswers(h, { aiSession: true })

  // the line was handed back to the AI by the user's answer: the app types the fixed line into the terminal
  const nudge = await waitForEvent(h, (e) => e.event === 'nudge', 'the your-turn line reaching the AI')
  expect(nudge.run).toBe(runId)
  expect(lines(h).map((l) => l.text)).toEqual([turnLine(runId)])
  await expect(page(h).locator('.xterm')).toContainText('It is your turn again')

  // the AI answers the way a real one would: it sends the updated summary and continues the line
  await expect(page(h).getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 30_000 })
  const done = await h.stats()
  expect(done.runs).toHaveLength(1) // no second run was opened
  expect(done.runs[0]!.submissions).toBe(2) // the summary and its update
  expect(nudges(h)).toHaveLength(1) // exactly once
  expect(
    h
      .events()
      .filter((e) => e.event === 'action')
      .map((e) => e.status)
  ).toEqual([201, 202])
})

const page = (x: AiLaunched): Page => x.page

test('(i) a permission question is open: the turn comes to the AI, but not one byte is typed; the user answers, then it is told', async () => {
  h = await launchAi(SCENARIO, { ...FAST, FAKE_AI_PERMISSION: '1' })
  const { page: p } = h
  await startRun(p)
  await startFake(p)
  await waitForEvent(h, (e) => e.event === 'dialog', 'the fake program showing its question')
  const stats = await h.stats()
  const runId = stats.runs[0]!.id
  const api = agentApi(stats)
  await api.submit(runId, 'analysis', 'design_brief', '{"v":1}')
  await api.advance(runId)
  await expect(p.getByTestId('question-text')).toBeVisible()
  await p.getByTestId('question-input').fill('2,8')
  await p.getByTestId('question-submit').click()
  await expect(p.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')

  // the screen says a question waits for the user, in the dock and (panel closed) in the top bar
  await expect(p.getByTestId('agent-asking')).toContainText(
    'Yapay zekâ senden bir onay bekliyor: terminale bak'
  )
  await expect(p.getByTestId('ai-asking')).toBeVisible()
  await p.getByTestId('ai-toggle').click() // close the panel
  await expect(p.getByTestId('ai-toggle-asking')).toContainText('Onay bekliyor')

  // long enough for the quiet time and several polls: nothing at all reached the program
  await p.waitForTimeout(4000)
  expect(nudges(h)).toHaveLength(0)
  expect(h.events().filter((e) => e.event === 'dialog-input' || e.event === 'input')).toEqual([])
  // not even the button's request goes through (the renderer cannot make the app answer a question)
  const manual = await p.evaluate((id) => window.cadai.aiNudge({ runId: id, manual: true }), runId)
  expect(manual).toEqual({ ok: false, code: 'dialog' })
  expect(h.events().filter((e) => e.event === 'dialog-input' || e.event === 'input')).toEqual([])

  // the user answers in the terminal; the input box comes back; only then the app tells the AI
  await openPanel(p)
  await terminal(p).click()
  await p.keyboard.type('1')
  await p.keyboard.press('Enter')
  await waitForEvent(h, (e) => e.event === 'dialog-answered', 'the answer to the question')
  const nudge = await waitForEvent(
    h,
    (e) => e.event === 'nudge',
    'the your-turn line after the answer',
    30_000
  )
  expect(nudge.run).toBe(runId)
  expect(
    h
      .events()
      .filter((e) => e.event === 'dialog-input')
      .map((e) => e.data)
      .join('')
  ).toBe('1\r') // only what the user typed
  expect(nudges(h)).toHaveLength(1)
  await expect(p.getByTestId('agent-asking')).toHaveCount(0)
})

test('(b) while the AI is busy nothing is typed; once it falls idle with the turn still its own, it is told', async () => {
  const file = scriptPath()
  h = await launchAi(SCENARIO, { ...FAST, FAKE_AI_SCRIPT: file, FAKE_AI_BUSY_START_MS: '12000' })
  await scriptFor(h, file)
  const { page: p } = h
  await startRun(p)
  await startFake(p) // the fake works (busy) for 12 s right after it starts
  const stats = await h.stats()
  const runId = stats.runs[0]!.id
  const api = agentApi(stats)
  await api.submit(runId, 'analysis', 'design_brief', '{"v":1}')
  await api.advance(runId)
  await expect(p.getByTestId('question-text')).toBeVisible()
  await p.getByTestId('question-input').fill('2,8')
  await p.getByTestId('question-submit').click()
  await expect(p.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')

  // busy: the screen says it works, and a few polls later still nothing was typed
  await expect(p.getByTestId('agent-ai-running')).toContainText('Yapay zekâ çalışıyor.')
  await expect(p.getByTestId('agent-last-activity')).toContainText('son etkinlik')
  await p.waitForTimeout(2500)
  expect(
    h.events().some((e) => e.event === 'idle'),
    'the fake must still be busy for this check to mean something'
  ).toBe(false)
  expect(nudges(h)).toHaveLength(0)

  // it falls idle -> it is told, once, and the line goes on
  await waitForEvent(h, (e) => e.event === 'idle', 'the fake program falling idle', 30_000)
  const nudge = await waitForEvent(h, (e) => e.event === 'nudge', 'the your-turn line', 30_000)
  expect(nudge.run).toBe(runId)
  await expect(p.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 30_000 })
  expect(nudges(h)).toHaveLength(1)
})

test('(c) while the user is typing nothing is typed for them; the line they sent is intact, the nudge comes after a pause', async () => {
  const file = scriptPath()
  h = await launchAi(SCENARIO, { ...FAST, CADAI_AI_TYPING_MS: '5000', FAKE_AI_SCRIPT: file })
  await scriptFor(h, file)
  const { page: p } = h
  await startRun(p)
  await startFake(p)
  await waitForEvent(h, (e) => e.event === 'idle', 'idle')
  const stats = await h.stats()
  const runId = stats.runs[0]!.id
  const api = agentApi(stats)
  await api.submit(runId, 'analysis', 'design_brief', '{"v":1}')
  await api.advance(runId)
  await expect(p.getByTestId('question-text')).toBeVisible()

  // the user types in the terminal (a whole line, then Enter) right before answering the question in the app
  await p.getByTestId('ai-terminal').click()
  await p.keyboard.type('merhaba')
  await p.keyboard.press('Enter')
  await waitForEvent(h, (e) => e.event === 'line' && e.text === 'merhaba', "the user's line")
  const typedAt = h.events().find((e) => e.event === 'line' && e.text === 'merhaba')!.at as number
  await p.getByTestId('question-input').fill('2,8')
  await p.getByTestId('question-submit').click()
  await expect(p.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')

  const nudge = await waitForEvent(h, (e) => e.event === 'nudge', 'the your-turn line', 30_000)
  // not before the 5 s typing pause is over (the fake's clock and the app's are the same machine's)
  expect((nudge.at as number) - typedAt).toBeGreaterThanOrEqual(4800)
  expect(lines(h).map((l) => l.text)).toEqual(['merhaba', turnLine(runId)])
  await expect(p.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 30_000 })
})

test('(d) an AI that does not answer: three nudges with growing gaps, then "yanıt vermiyor" with a "Devam ettir" button; no fourth by itself', async () => {
  h = await launchAi(SCENARIO, {
    ...FAST,
    CADAI_AI_NUDGE_GAPS_MS: '2000,3000',
    CADAI_AI_STALE_MS: '600000',
    FAKE_AI_IGNORE_NUDGE: '1'
  })
  const { page: p } = h
  const { runId } = await userAnswers(h, { aiSession: true })

  await waitForEvent(h, (e) => e.event === 'nudge', 'the first nudge')
  await expect(p.getByTestId('agent-resuming')).toContainText('Yapay zekâ boşta: devam ettiriliyor…')
  await expect.poll(() => nudges(h).length, { timeout: 30_000 }).toBe(3)
  const at = nudges(h).map((n) => n.at as number)
  expect(at[1]! - at[0]!).toBeGreaterThanOrEqual(1900) // the first gap
  expect(at[2]! - at[1]!).toBeGreaterThanOrEqual(2900) // the second gap, longer

  // used up: a clear warning and a way forward, never quiet
  const stuck = p.getByTestId('agent-stuck')
  await expect(stuck).toBeVisible({ timeout: 30_000 })
  await expect(stuck).toContainText('Yapay zekâ yanıt vermiyor.')
  await expect(p.getByTestId('agent-resume')).toBeVisible()
  await expect(p.getByTestId('agent-ai-restart')).toBeVisible()
  const before = nudges(h).length
  await p.waitForTimeout(4000)
  expect(nudges(h)).toHaveLength(before) // no fourth by itself

  // the button types the line again (by hand)
  await p.getByTestId('agent-resume').click()
  await expect.poll(() => nudges(h).length, { timeout: 15_000 }).toBe(before + 1)
  expect(nudges(h).every((n) => n.run === runId)).toBe(true)
})

test('(e) with the setting off nothing is typed by itself, the screen says so, after the silence limit it warns, and the button works', async () => {
  h = await launchAi(SCENARIO, { ...FAST, CADAI_AI_STALE_MS: '4000' })
  const { page: p } = h
  // Ayarlar: "Sıra yapay zekâya gelince kendiliğinden devam ettir" is on by default; turn it off
  await p.getByTestId('tab-settings').click()
  const toggle = p.getByTestId('ai-auto-resume')
  await expect(toggle).toBeChecked()
  await expect(p.getByTestId('ai-lean')).toBeChecked()
  await toggle.uncheck()
  await expect.poll(async () => (await p.evaluate(() => window.cadai.aiGetSettings())).autoResume).toBe(false)
  await p.getByTestId('tab-input').click()

  const { runId } = await userAnswers(h, { aiSession: true })
  await expect(p.getByTestId('agent-idle')).toContainText('Yapay zekâ boşta.')
  await expect(p.getByTestId('agent-resume')).toBeVisible()
  // silent for longer than the "stale" time while the line waits: a warning, whatever the setting
  await expect(p.getByTestId('agent-stuck')).toBeVisible({ timeout: 20_000 })
  expect(nudges(h)).toHaveLength(0)

  await p.getByTestId('agent-resume').click()
  const nudge = await waitForEvent(h, (e) => e.event === 'nudge', 'the manual nudge')
  expect(nudge.run).toBe(runId)
  expect(nudges(h)).toHaveLength(1)
})

test('(f) no session (it ended): "Yapay zekâ çalışmıyor." and "Yapay zekâyı başlat" continues THIS run, it does not open a new one', async () => {
  const file = scriptPath()
  h = await launchAi(SCENARIO, { ...FAST, FAKE_AI_SCRIPT: file })
  await scriptFor(h, file)
  const { page: p } = h
  await startRun(p)
  await startFake(p)
  await waitForEvent(h, (e) => e.event === 'idle', 'idle')
  const stats = await h.stats()
  const runId = stats.runs[0]!.id
  const api = agentApi(stats)
  await api.submit(runId, 'analysis', 'design_brief', '{"v":1}')
  await api.advance(runId)
  await expect(p.getByTestId('question-text')).toBeVisible()

  // the AI program ends (a crash, a closed terminal)
  await p.getByTestId('ai-terminal').click()
  await p.keyboard.type('exit 0')
  await p.keyboard.press('Enter')
  await expect(p.getByTestId('ai-ended')).toBeVisible()
  await openPanel(p) // stays open; the dock below is what matters

  await p.getByTestId('question-input').fill('2,8')
  await p.getByTestId('question-submit').click()
  await expect(p.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')
  await expect(p.getByTestId('agent-absent')).toContainText(
    'Bu adımı yapay zekâ tamamlar. Yapay zekâ çalışmıyor.'
  )
  expect(nudges(h)).toHaveLength(0) // there is nobody to tell

  await p.getByTestId('agent-ai-start').click()
  await waitForEvent(h, (e) => e.event === 'nudge', 'the first message with the your-turn line')
  const start = h
    .events()
    .filter((e) => e.event === 'start')
    .at(-1)!
  const first = ((start.argv as string[])[0] ?? '').split('\n')
  expect(first[0]).toMatch(
    new RegExp(`^\\[cadai app\\] Continue run ${runId} in project \\S+; do not create a new run\\.$`)
  )
  expect(first[1]).toBe('[cadai app] The user added 1 input in the app: look at them with line view.')
  expect(first[2]).toBe(turnLine(runId))
  expect(first).toHaveLength(3)
  await expect(p.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 30_000 })
  expect((await h.stats()).runs).toHaveLength(1)
})

test('(g) a message written in the start box while a run is open continues that run', async () => {
  h = await launchAi(SCENARIO, FAST)
  const { page: p } = h
  await startRun(p)
  const runId = (await h.stats()).runs[0]!.id
  await openPanel(p)
  await p.getByTestId('ai-prompt').fill('Kalınlık 3 mm olsun')
  await p.getByTestId('ai-start-btn').click()
  await expect(p.getByTestId('ai-terminal')).toContainText('FAKE-AI READY')
  const argv = h.start()!.argv as string[]
  const first = argv[0]!.split('\n')
  expect(first[0]).toMatch(
    new RegExp(`^\\[cadai app\\] Continue run ${runId} in project \\S+; do not create a new run\\.$`)
  )
  expect(first.at(-1)).toBe('Kalınlık 3 mm olsun')
  expect(first).toHaveLength(3) // the run has one input (the text of the start form)
  expect(first[1]).toBe('[cadai app] The user added 1 input in the app: look at them with line view.')
})

// ---------------------------------------------------------------------------------------------------- evidence

const shot = (p: Page, name: string, theme: 'Açık' | 'Koyu') =>
  p.screenshot({ path: join(evidenceDir, `${name}-${theme === 'Koyu' ? 'koyu' : 'acik'}.png`) })

async function themed(p: Page, name: string, label: string): Promise<void> {
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(p, theme)
    await p.waitForTimeout(450)
    await expectNoViolations(p, `${label} (${theme})`)
    await shot(p, name, theme)
  }
}

test('(h) evidence: working / being resumed / does not answer, light and dark', async () => {
  mkdirSync(evidenceDir, { recursive: true })
  // working: the AI is busy for a long time
  h = await launchAi(SCENARIO, { ...FAST, FAKE_AI_BUSY_START_MS: '60000' })
  let p = h.page
  await startRun(p)
  await startFake(p)
  const stats = await h.stats()
  const api = agentApi(stats)
  await api.submit(stats.runs[0]!.id, 'analysis', 'design_brief', '{"v":1}')
  await api.advance(stats.runs[0]!.id)
  await p.getByTestId('question-input').fill('2,8')
  await p.getByTestId('question-submit').click()
  await expect(p.getByTestId('agent-ai-running')).toContainText('Yapay zekâ çalışıyor.')
  await p.waitForTimeout(2200)
  await themed(p, 'ai-bekleniyor-calisiyor', 'AI working')
  await h.close()

  // resumed: idle, the nudge was typed, the AI has not reacted yet (long gaps keep the state steady)
  h = await launchAi(SCENARIO, {
    ...FAST,
    CADAI_AI_NUDGE_GAPS_MS: '600000,600000',
    FAKE_AI_IGNORE_NUDGE: '1'
  })
  p = h.page
  await userAnswers(h, { aiSession: true })
  await waitForEvent(h, (e) => e.event === 'nudge', 'the nudge')
  await expect(p.getByTestId('agent-resuming')).toBeVisible()
  await p.waitForTimeout(2200)
  await themed(p, 'ai-bekleniyor-devam-ettiriliyor', 'AI being resumed')
  await h.close()

  // does not answer: all nudges used
  h = await launchAi(SCENARIO, {
    ...FAST,
    CADAI_AI_NUDGE_GAPS_MS: '1500,1500',
    CADAI_AI_STALE_MS: '600000',
    FAKE_AI_IGNORE_NUDGE: '1'
  })
  p = h.page
  await userAnswers(h, { aiSession: true })
  await expect(p.getByTestId('agent-stuck')).toBeVisible({ timeout: 30_000 })
  await themed(p, 'ai-bekleniyor-yanit-vermiyor', 'AI does not answer')
})

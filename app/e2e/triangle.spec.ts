// The product's real way of working: Claude (the MCP server) drives the line while the user watches
// and decides in the desktop app. REAL daemon + REAL MCP server + the Electron app, one data
// directory per test (e2e/triangle-harness.ts). S1..S9 = tasks/1.8.
import { expect, test } from '@playwright/test'
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { FAKE_AI } from './ai-harness'
import { STATIONS, canvasStats, evidenceDir, expectNoViolations, setTheme, station } from './fixtures'
import {
  type McpSession,
  Triangle,
  corePython,
  processes,
  daemonFlags,
  pidAlive,
  pidRunning,
  realFlags,
  shortId,
  sleep,
  until
} from './triangle-harness'
import { REAL_DATA_DIR, realBytes, realPath, realText } from '../tests/fixtures/real'

test.skip(process.platform === 'win32', 'process handling is POSIX only')

let t: Triangle
test.beforeEach(() => {
  t = new Triangle()
})
test.afterEach(async () => {
  await t.dispose()
})

/** project create -> new_run -> add_input; returns the ids. */
async function newJob(mcp: McpSession, name = 'Claude braketi') {
  const project = (await mcp.ok('project', { action: 'create', name })).data as { id: string }
  const run = (await mcp.ok('project', { action: 'new_run', project_id: project.id })).data as {
    run_id: string
  }
  await mcp.ok('line', {
    action: 'add_input',
    run_id: run.run_id,
    input: {
      kind: 'text',
      text: '60x40x34 mm L braket, 4 adet M4 delik. Delikler yan kenardan 15 mm; tabanda köşeden 28 mm, dik kanatta 22 mm yükseklikte.'
    }
  })
  return { projectId: project.id, runId: run.run_id }
}

const statuses = (data: { stations: { id: string; status: string }[] }) =>
  Object.fromEntries(data.stations.map((s) => [s.id, s.status]))

test('S1 Claude first: the app replaces the idle daemon with its own (it needs the decision key) and shows the stopped run', async () => {
  const mcp = await t.mcp(daemonFlags(['--demo-fail-at', 'numeric_verify']))
  const { runId } = await newJob(mcp)
  await mcp.ok('line', { action: 'advance', run_id: runId })
  const stopped = await mcp.ok('line', { action: 'wait', run_id: runId, timeout_s: 60 })
  expect(stopped.data).toMatchObject({ status: 'halted', halted_at: 'numeric_verify' })
  const before = t.gate()

  const page = await t.app() // same CADAI_DATA_DIR

  // Nothing was running, so the app stopped Claude's daemon politely and started its own, with the decision key.
  expect(t.gate().pid).not.toBe(before.pid)
  expect(pidRunning(before.pid)).toBe(false)
  expect(t.daemonPids()).toEqual([t.gate().pid])
  expect((await t.api<{ decision_key: string }>('/v1/settings')).decision_key).toBe('required')
  await expect(page.getByTestId('decision-key-banner')).toHaveCount(0)
  await expect(page.getByTestId('project-button')).toContainText('Claude braketi')
  await expect(page.getByTestId('run-meta')).toContainText(shortId(runId))
  await expect(page.getByTestId('dock-halt')).toBeVisible()
  await expect(page.getByTestId('run-pill')).toContainText('Hat durdu')
  for (const id of STATIONS.slice(0, 4))
    await expect(station(page, id)).toHaveAttribute('data-status', 'passed')
  await expect(station(page, 'numeric_verify')).toHaveAttribute('data-status', 'failed')
  for (const id of STATIONS.slice(5))
    await expect(station(page, id)).toHaveAttribute('data-status', 'pending')
  const m = page.getByTestId('measure')
  await expect(m).toContainText('Beklenen40,00 mm')
  await expect(m).toContainText('Ölçülen38,50 mm')
})

test('S1b Claude first with a job RUNNING: the app does not stop it, says why, and takes over by itself once the job is done', async () => {
  const flags = daemonFlags(['--demo-delay', '1.2', '--idle-exit', '60', '--decision-key', 'required'])
  const mcp = await t.mcp(flags)
  const { runId } = await newJob(mcp)
  await mcp.ok('line', { action: 'advance', run_id: runId })
  const before = t.gate()

  const page = await t.app(flags)
  const banner = page.getByTestId('decision-key-banner')
  await expect(banner).toBeVisible()
  await expect(banner).toContainText('Karar vermek için arka plan hizmetinin yeniden başlatılması gerekiyor')
  await expect(banner).toContainText('pasif')
  expect(t.gate().pid).toBe(before.pid) // the running job is not cut off
  expect(pidAlive(before.pid)).toBe(true)

  // The job ends; the app replaces the daemon on its own and the notice goes away.
  await expect(banner).toHaveCount(0, { timeout: 60_000 })
  expect(t.gate().pid).not.toBe(before.pid)
  expect(pidRunning(before.pid)).toBe(false)
  const done = await mcp.ok('line', { action: 'status', run_id: runId }) // the run is on disk: the new daemon has it
  expect(done.data.status).toBe('completed')
})

test('S1c "Şimdi yeniden başlat" replaces a daemon with a running job at the user\'s word; the run stays as interrupted', async () => {
  const flags = daemonFlags(['--demo-delay', '3', '--idle-exit', '60', '--decision-key', 'required'])
  const mcp = await t.mcp(flags)
  const { runId } = await newJob(mcp)
  await mcp.ok('line', { action: 'advance', run_id: runId })
  const before = t.gate()
  const page = await t.app(flags)
  await expect(page.getByTestId('decision-key-banner')).toBeVisible()

  await page.getByTestId('take-over-daemon').click()
  await until(() => t.hasGate() && t.gate().pid !== before.pid, 30_000, 'the app to start its own daemon')
  await expect(page.getByTestId('decision-key-banner')).toHaveCount(0)
  expect(pidRunning(before.pid)).toBe(false)
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'connected')
  const status = await mcp.ok('line', { action: 'status', run_id: runId })
  expect(status.data.status).toBe('halted') // the station the old daemon was running comes back as interrupted
})

test('S2 live watching: MCP advance and rerun move the app with no user input', async () => {
  const flags = daemonFlags(['--demo-fail-at', 'numeric_verify'])
  const mcp = await t.mcp(flags)
  const { runId } = await newJob(mcp)
  const page = await t.app(flags) // the same daemon flags: the app replaces Claude's idle daemon with its own
  await expect(page.getByTestId('run-meta')).toContainText(shortId(runId))
  await expect(page.getByTestId('run-pill')).toContainText('Hat boşta') // idle, nobody touched anything

  await mcp.ok('line', { action: 'advance', run_id: runId })
  await expect(station(page, 'intake')).toHaveAttribute('data-status', /running|passed/)
  await expect(station(page, 'numeric_verify')).toHaveAttribute('data-status', 'failed')
  await expect(page.getByTestId('dock-halt')).toBeVisible()

  await mcp.ok('line', { action: 'rerun', run_id: runId, station: 'build' })
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  for (const id of STATIONS) await expect(station(page, id)).toHaveAttribute('data-status', 'passed')
  const status = await mcp.ok('line', { action: 'status', run_id: runId })
  expect(status.data.status).toBe('completed')
})

test('S3a Claude starts a job while the app is idle: the app opens it by itself', async () => {
  const page = await t.app() // the app starts the daemon; empty data dir
  await expect(page.getByTestId('new-project')).toBeVisible()
  const mcp = await t.mcp() // finds the app's daemon
  const { runId } = await newJob(mcp, 'Otomatik açılan')
  await expect(page.getByTestId('project-button')).toContainText('Otomatik açılan')
  await expect(page.getByTestId('run-meta')).toContainText(shortId(runId))
  await expect(page.getByTestId('agent-run-notice')).toHaveCount(0)
  await mcp.ok('line', { action: 'advance', run_id: runId })
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
})

test('S3b Claude starts a job while the user looks at another run: offered, not forced', async () => {
  const page = await t.app()
  await page.getByTestId('project-name').fill('Benim işim')
  await page.getByTestId('create-project').click()
  const meta = page.getByTestId('run-meta')
  await expect(meta).toContainText('r-')
  const mine = (await meta.textContent())!.split(' ')[0]!

  const mcp = await t.mcp()
  const { runId } = await newJob(mcp, 'Claude işi')
  const notice = page.getByTestId('agent-run-notice')
  await expect(notice).toBeVisible()
  await expect(notice).toContainText('Yapay zekâ yeni bir çalıştırma başlattı')
  await expect(notice).toContainText('Claude işi')
  await sleep(2500) // several polls: it never switches by itself
  await expect(meta).toContainText(mine)
  await expect(page.getByTestId('project-button')).toContainText('Benim işim')

  await page.getByTestId('agent-run-open').click()
  await expect(meta).toContainText(shortId(runId))
  await expect(page.getByTestId('project-button')).toContainText('Claude işi')
  await expect(notice).toHaveCount(0)
})

test('S4a question bridge: MCP wait returns the question, the user answers in the app', async () => {
  const flags = daemonFlags(['--demo-ask-at', 'analysis'])
  const page = await t.app(flags)
  const mcp = await t.mcp(flags)
  const { runId } = await newJob(mcp)
  await expect(page.getByTestId('run-meta')).toContainText(shortId(runId))
  await mcp.ok('line', { action: 'advance', run_id: runId })
  const asked = await mcp.ok('line', { action: 'wait', run_id: runId, timeout_s: 60 })
  expect(asked.data.status).toBe('waiting_user')
  expect(asked.data.blocking.questions.length).toBeGreaterThan(0)

  await expect(page.getByTestId('dock-wait')).toBeVisible()
  await page.getByTestId('question-input').fill('2,5')
  await page.getByTestId('question-submit').click()

  // Claude's next status shows the answer took effect; its next wait sees the line finish.
  await until(
    async () => (await mcp.ok('line', { action: 'status', run_id: runId })).data.status !== 'waiting_user',
    15_000,
    'the answer to reach the MCP side'
  )
  const after = await mcp.ok('line', { action: 'wait', run_id: runId, timeout_s: 60 })
  expect(after.data.status).toBe('completed')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
})

test('S4b question bridge: MCP answers, the question form in the app closes', async () => {
  const flags = daemonFlags(['--demo-ask-at', 'analysis'])
  const page = await t.app(flags)
  const mcp = await t.mcp(flags)
  const { runId } = await newJob(mcp)
  await mcp.ok('line', { action: 'advance', run_id: runId })
  const asked = await mcp.ok('line', { action: 'wait', run_id: runId, timeout_s: 60 })
  const question = asked.data.blocking.questions[0] as { id: string }
  await expect(page.getByTestId('question-input')).toBeVisible()

  await mcp.ok('line', { action: 'answer', run_id: runId, answers: { [question.id]: '2,5' } })
  await expect(page.getByTestId('question-input')).toHaveCount(0)
  await expect(page.getByTestId('dock-wait')).toHaveCount(0)
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
})

test('S5 accepting a warning is only possible in the app; MCP sees passed_waived', async () => {
  const flags = daemonFlags(['--demo-waive-at', 'numeric_verify'])
  const mcp = await t.mcp(flags)
  expect(await mcp.tools()).toEqual(['project', 'line']) // no waive tool
  const { runId } = await newJob(mcp)
  await mcp.ok('line', { action: 'advance', run_id: runId })
  const halted = await mcp.ok('line', { action: 'wait', run_id: runId, timeout_s: 60 })
  expect(halted.data).toMatchObject({ status: 'halted', halted_at: 'numeric_verify' })
  const tried = await mcp.call('line', { action: 'waive', run_id: runId })
  expect(tried.is_error).toBe(true)
  expect((await mcp.ok('line', { action: 'status', run_id: runId })).data.status).toBe('halted')

  const page = await t.app(flags)
  await expect(page.getByTestId('dock-halt')).toBeVisible()
  await page.getByTestId('accept').click()
  await page.getByTestId('waive-reason').fill('Kozmetik, kabul ediyorum')
  await page.getByTestId('waive-confirm').click()
  await expect(station(page, 'numeric_verify')).toHaveAttribute('data-status', 'passed_waived')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')

  const done = await mcp.ok('line', { action: 'wait', run_id: runId, timeout_s: 60 })
  expect(statuses(done.data).numeric_verify).toBe('passed_waived')
  expect(done.text).toContain('completed with warnings')
})

test('S6a a daemon the app took over from Claude outlives the app while Claude is connected', async () => {
  const mcp = await t.mcp(daemonFlags(['--idle-exit', '4']))
  const { runId } = await newJob(mcp)
  const first = t.gate().pid
  const page = await t.app(daemonFlags(['--idle-exit', '4']))
  await expect(page.getByTestId('run-meta')).toContainText(shortId(runId))
  const pid = t.gate().pid
  expect(pid).not.toBe(first) // the idle daemon of Claude was replaced by the app's own

  await t.quitApp()
  await sleep(1500)
  expect(pidAlive(pid)).toBe(true)
  const list = await mcp.ok('project', { action: 'list' }) // still the same daemon
  expect(list.text).toContain('Claude braketi')
  expect(t.gate().pid).toBe(pid)

  await mcp.close() // nobody left: it idles out by itself
  await until(() => !pidAlive(pid), 30_000, 'the idle daemon to exit')
  expect(t.hasGate()).toBe(false)
})

test('S6b a daemon the app started outlives it while Claude is connected, then idles out', async () => {
  const flags = daemonFlags(['--idle-exit', '3'])
  const page = await t.app(flags)
  const pid = t.gate().pid
  const mcp = await t.mcp(flags)
  await mcp.ok('project', { action: 'list' })
  await expect(page.getByTestId('mcp-badge')).toBeVisible()

  await t.quitApp()
  await sleep(5000) // longer than the idle time: only the MCP session keeps it alive
  expect(pidAlive(pid)).toBe(true)
  expect(t.gate().pid).toBe(pid)
  const created = await mcp.ok('project', { action: 'create', name: 'Uygulama kapandıktan sonra' })
  expect(created.text).toContain('Created project')

  await mcp.close()
  await until(() => !pidAlive(pid), 30_000, 'the idle daemon to exit')
})

test('S6c a daemon the app started and nobody uses leaves after the idle time, not at once', async () => {
  await t.app(daemonFlags(['--idle-exit', '4']))
  const pid = t.gate().pid
  await t.quitApp()
  expect(pidAlive(pid)).toBe(true) // handed over, not killed
  await until(() => !pidAlive(pid), 30_000, 'the idle daemon to exit')
  expect(t.hasGate()).toBe(false)
})

test('S7 the daemon Claude started is killed: the app says so, restart recovers the run', async () => {
  const flags = daemonFlags(['--demo-delay', '1.5', '--idle-exit', '60'])
  const mcp = await t.mcp(flags)
  const { runId } = await newJob(mcp)
  const page = await t.app(flags)
  await expect(page.getByTestId('run-meta')).toContainText(shortId(runId))
  await mcp.ok('line', { action: 'advance', run_id: runId })
  await expect(station(page, 'analysis')).toHaveAttribute('data-status', 'running')
  const old = t.gate().pid

  process.kill(old, 'SIGKILL')
  const banner = page.getByTestId('conn-banner')
  await expect(banner).toHaveAttribute('data-kind', 'down')
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'lost')
  await page.getByTestId('restart-daemon').click()
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'connected')
  expect(t.gate().pid).not.toBe(old)

  // The station that was running is "interrupted"; the run is halted, with its history intact.
  await expect(page.getByTestId('dock-halt')).toBeVisible()
  await expect(station(page, 'intake')).toHaveAttribute('data-status', 'passed')
  await expect(station(page, 'analysis')).toHaveAttribute('data-status', 'failed')
  await expect(page.getByTestId('halt-error')).toContainText('interrupted')
  expect(t.daemonPids()).toEqual([t.gate().pid])

  const status = await mcp.ok('line', { action: 'status', run_id: runId }) // finds the new daemon
  expect(status.data.status).toBe('halted')
  expect(status.text).toContain('interrupted')
  expect(t.daemonPids()).toEqual([t.gate().pid]) // MCP did not start a second one
})

test('S8 reopening the app brings the last viewed run back; without it, a clean empty state', async () => {
  const flags = daemonFlags(['--idle-exit', '2'])
  const first = await t.app(flags)
  await first.getByTestId('project-name').fill('Proje A')
  await first.getByTestId('create-project').click()
  const meta = first.getByTestId('run-meta')
  await expect(meta).toContainText('r-')
  const runA = (await meta.textContent())!.split(' ')[0]!
  await first.getByTestId('project-button').click()
  await first.getByRole('textbox', { name: 'Yeni proje' }).fill('Proje B')
  await first.getByRole('button', { name: 'Oluştur' }).click()
  await expect(first.getByTestId('project-button')).toContainText('Proje B')
  await first.getByTestId('project-button').click() // go back to A: B is the newest, A the last viewed
  await first
    .getByTestId('projects-dialog')
    .getByRole('button', { name: /Proje A/ })
    .click()
  await expect(first.getByTestId('project-button')).toContainText('Proje A')
  await expect(meta).toContainText(runA)
  const pid = t.gate().pid

  await t.quitApp()
  await until(() => !pidAlive(pid), 30_000, 'the old daemon to idle out')
  const second = await t.app(flags)
  await expect(second.getByTestId('project-button')).toContainText('Proje A')
  await expect(second.getByTestId('run-meta')).toContainText(runA)
  await t.quitApp()

  // The remembered run is not in this (fresh) data directory: nothing dangles.
  const fresh = new Triangle()
  try {
    const third = await t.app(flags, { dataDir: fresh.dataDir })
    await expect(third.getByTestId('new-project')).toBeVisible()
    await expect(third.getByTestId('run-meta')).toHaveCount(0)
    await expect(third.getByTestId('project-button')).toContainText('Proje seç')
  } finally {
    await fresh.dispose()
  }
})

test('S9 the status bar shows whether a Claude (MCP) session is attached', async () => {
  const page = await t.app()
  await expect(page.getByTestId('connection')).toContainText('Daemon bağlı')
  await expect(page.getByTestId('mcp-badge')).toHaveCount(0)

  const mcp = await t.mcp()
  await mcp.ok('project', { action: 'list' })
  // The daemon reports the client's own name from its MCP initialize; the SDK driver calls itself "mcp"
  // (the neutral "Yapay zekâ bağlı (MCP)" wording is for a client that sends no name, see the mock tests).
  await expect(page.getByTestId('mcp-badge')).toHaveText('mcp bağlı')
  await sleep(4000) // longer than the client ttl: the heartbeat keeps it
  await expect(page.getByTestId('mcp-badge')).toBeVisible()
  expect(await page.content()).not.toContain(t.gate().token)

  await mcp.close()
  await expect(page.getByTestId('mcp-badge')).toHaveCount(0, { timeout: 20_000 })
})

test('S10 the AI started INSIDE the app attaches to the line: real MCP server from the app-written config, real daemon, one data folder', async () => {
  const record = join(t.dataDir, 'fake-ai-record.jsonl')
  const page = await t.app(daemonFlags(), {
    env: { CADAI_AI_BIN: FAKE_AI, FAKE_AI_RECORD: record, FAKE_AI_MCP: '1', FAKE_AI_PYTHON: corePython }
  })
  await expect(page.getByTestId('mcp-badge')).toHaveCount(0)
  // a project made in the app: the AI must see THE SAME data folder through its own MCP server
  await page.getByTestId('project-name').fill('Uygulamadan plaka')
  await page.getByTestId('create-project').click()
  await expect(page.getByTestId('project-button')).toContainText('Uygulamadan plaka')

  await page.getByTestId('ai-toggle').click()
  await expect(page.getByTestId('ai-connection')).toHaveCount(0) // no session yet
  await page.getByTestId('ai-prompt').fill('Bir plaka yap')
  await page.getByTestId('ai-start-btn').click()
  const term = page.getByTestId('ai-terminal')
  await expect(term).toContainText('FAKE-AI READY')
  await expect(term).toContainText('MCP: connected', { timeout: 60_000 })
  await expect(term).toContainText('MCP: project list ok=True', { timeout: 60_000 })
  await expect(term).toContainText('Uygulamadan plaka') // the AI's `project list` shows the app's own project

  // the app notices by itself: the panel and the status bar say who is attached
  await expect(page.getByTestId('ai-connection')).toHaveAttribute('data-connected', 'true', {
    timeout: 30_000
  })
  await expect(page.getByTestId('ai-connection')).toHaveText('Fake AI bağlı')
  await expect(page.getByTestId('mcp-badge')).toHaveText('Fake AI bağlı')
  expect(await page.content()).not.toContain(t.gate().token)

  // the configuration the app wrote: private, and the very server command the connections screen shows
  const cfgPath = join(t.dataDir, 'ai', 'cadai-mcp.json')
  if (process.platform !== 'win32') expect(statSync(cfgPath).mode & 0o777).toBe(0o600)
  const cfg = JSON.parse(readFileSync(cfgPath, 'utf8')) as {
    mcpServers: { cadai: { args: string[] } }
  }
  expect(cfg.mcpServers.cadai.args.slice(-2)).toEqual(['--data-dir', t.dataDir])
  const started = (
    readFileSync(record, 'utf8')
      .split('\n')
      .filter(Boolean)
      .map((l) => JSON.parse(l)) as {
      event: string
      argv?: string[]
    }[]
  ).find((e) => e.event === 'start')!
  // the project made in the app already has an open run: the first message says "continue it", then the user's text
  expect(started.argv![0]!.split('\n')).toEqual([
    expect.stringMatching(/^\[cadai app\] Continue run r_\w+ in project p_\w+; do not create a new run\.$/),
    'Bir plaka yap'
  ])

  // stopping the session takes the MCP server (and so the "connected" mark) with it
  await page.getByTestId('ai-stop').click()
  await expect(page.getByTestId('ai-ended')).toHaveText('Oturum durduruldu.')
  await expect(page.getByTestId('mcp-badge')).toHaveCount(0, { timeout: 30_000 })
  await until(
    () => processes(t.dataDir).filter((p) => p.cmd.includes('cadai_core.mcp')).length === 0,
    15_000,
    'the MCP server process to be gone'
  )
})

// ---------------------------------------------------------------------------------------------
// The real line (no demo stations): the screens of task 2.7 against real artifacts.

test('T1 a completed REAL run (a copy of a trial run) opens: summary numbers, a real model, the four delivered files', async () => {
  cpSync(REAL_DATA_DIR, t.dataDir, { recursive: true }) // the fixture itself is never touched
  const page = await t.app(realFlags())

  await expect(page.getByTestId('project-button')).toContainText('L braket M4')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await expect(page.getByTestId('dock-done')).toBeVisible()

  // Summary: the numbers of the real brief.json, each with its source.
  await page.getByTestId('tab-input').click()
  await expect(page.getByTestId('brief-title')).toHaveText('L braket 60x40x34, M4')
  const size = page.getByTestId('brief-size')
  await expect(size).toContainText('60 mm ± 0,2')
  await expect(size).toContainText('40 mm ± 0,2')
  await expect(size).toContainText('34 mm ± 0,2')
  await expect(size).toContainText('Kullanıcı')
  await expect(page.getByTestId('brief-holes').locator('.brief-hole')).toHaveCount(4)
  const kanat = page.getByTestId('brief-hole-kanat1')
  await expect(kanat).toContainText('Ø4,5 mm ± 0,1')
  await expect(kanat).toContainText('Standart')
  await expect(kanat).toContainText('ISO 273 orta geçiş, M4')
  await expect(kanat).toContainText('(15; 0; 22) mm')
  await expect(kanat).toContainText('+Y · boydan boya')
  await expect(page.getByTestId('brief-params')).toContainText('Deliklerin yan kenardan uzaklığı')
  await expect(page.getByTestId('brief-assumptions')).toContainText('Delikler M4 geçiş deliği')
  await expect(page.getByTestId('brief-purpose')).toContainText('Raf ya da panel sabitlemek')

  // 3D: the real GLB (metres, Y-up root) is shown in millimetres, Z up, and the canvas is not empty.
  await expect(page.getByTestId('viewer')).toHaveAttribute('data-model-state', 'loaded')
  await expect(page.getByTestId('viewer-canvas')).toHaveAttribute('data-model', '0,0,0,60,40,34')
  const pixels = await canvasStats(page)
  expect(pixels.nonBackground).toBeGreaterThan(5000)
  await page.getByTestId('tool-dims').click()
  await expect(page.getByTestId('label-dim-x')).toHaveText('X 60 mm')
  await expect(page.getByTestId('label-dim-z')).toHaveText('Z 34 mm')
  await expect(page.getByTestId('label-hole-kanat2')).toContainText('(45; 0; 22)')

  // Line panel: real attempts, skipped stations apart from passed ones, with their reasons.
  await expect(station(page, 'analysis')).toContainText('Geçti · 1 deneme') // 5 rounds, 4 of them waiting
  await expect(station(page, 'numeric_verify')).toContainText('2 deneme (kaldı: 1)')
  await expect(station(page, 'printability')).toHaveAttribute('data-status', 'skipped')
  await expect(page.getByTestId('skip-reason-printability')).toContainText("Faz 3'te eklenecek")

  // Delivery panel: the four files, the measured model, the skipped stations and nothing accepted.
  const files = page.getByTestId('delivery-files')
  await expect(files.getByRole('listitem')).toHaveCount(4)
  for (const ext of ['py', 'step', 'stl', 'glb'])
    await expect(page.getByTestId(`delivery-file-l_braket_60x40x34_m4.${ext}`)).toBeVisible()
  await expect(page.getByTestId('delivery-file-l_braket_60x40x34_m4.stl')).toContainText('100,3 KB')
  await expect(page.getByTestId('delivery-size')).toContainText('60 × 40 × 34 mm')
  await expect(page.getByTestId('delivery-volume')).toContainText('16 545,53 mm³')
  await expect(page.getByTestId('skipped-printability')).toContainText(
    "Basılabilirlik: atlandı — Faz 3'te eklenecek"
  )
  await expect(page.getByTestId('skipped-mesh_prep')).toContainText('Yalnızca mesh yolunda çalışır')
  await expect(page.getByTestId('delivery-no-waivers')).toBeVisible()

  // Visual verification: the real contact sheet from the real daemon, and Claude's real verdict, item by item.
  await station(page, 'visual_verify').click()
  const sheet = page.getByTestId('render-overview-open').locator('img')
  await expect.poll(() => sheet.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBe(1092)
  await expect(page.getByTestId('verdict-matches')).toContainText('Model isteğe benziyor')
  await expect(page.getByTestId('verdict-items').getByRole('listitem')).toHaveCount(7)
  await expect(page.getByTestId('verdict-item-cavity')).toContainText('Uygun')
  await expectNoViolations(page, 'a real completed run')

  // "Klasörde göster" and "Farklı kaydet…" against the real data directory (the OS dialogs are stood in for).
  const target = join(t.userData, 'kopya.stl')
  await t.lastApp.evaluate(({ dialog, shell }, path) => {
    ;(globalThis as unknown as { __revealed: string[] }).__revealed = []
    shell.showItemInFolder = (p: string) =>
      (globalThis as unknown as { __revealed: string[] }).__revealed.push(p)
    dialog.showSaveDialog = (async () => ({
      canceled: false,
      filePath: path
    })) as unknown as typeof dialog.showSaveDialog
  }, target)
  const stl = page.getByTestId('delivery-file-l_braket_60x40x34_m4.stl')
  await stl.getByTestId('file-reveal').click()
  await expect
    .poll(() =>
      t.lastApp.evaluate(() => (globalThis as unknown as { __revealed: string[] }).__revealed.length)
    )
    .toBe(1)
  const revealed = (
    await t.lastApp.evaluate(() => (globalThis as unknown as { __revealed: string[] }).__revealed)
  )[0]!
  expect(revealed).toBe(
    join(
      t.dataDir,
      'projects',
      'p_0488e9bfb82805107b4fc178',
      'runs',
      'r_2f51aaf48db23f94db7dacbf',
      'deliverables',
      'l_braket_60x40x34_m4.stl'
    )
  )
  expect(existsSync(revealed)).toBe(true)
  await stl.getByTestId('file-save').click()
  await expect.poll(() => existsSync(target)).toBe(true)
  expect(statSync(target).size).toBe(102684)
  expect(readFileSync(target).equals(realBytes('deliverables', 'l_braket_60x40x34_m4.stl'))).toBe(true)
})

test('T2 the real line live: Claude sends the summary, the app asks for approval, the user approves, the line waits for the model source', async () => {
  const flags = realFlags()
  const page = await t.app(flags)
  const mcp = await t.mcp(flags)
  const { runId } = await newJob(mcp, 'Gerçek hat')
  await expect(page.getByTestId('run-meta')).toContainText(shortId(runId))

  // Nothing to show yet: the summary area waits for the analysis.
  await mcp.ok('line', { action: 'advance', run_id: runId })
  await expect(page.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')
  await expect(page.getByTestId('viewer')).toContainText('Yapay zekâ bekleniyor: Tasarım özeti')
  await expect(page.getByTestId('brief-waiting')).toContainText('Yapay zekâ özeti hazırlıyor')

  // Claude hands in the summary; the station asks the USER to approve it.
  const brief = realText('submissions', '01-analysis', 'design_brief', 'v2.txt')
  await mcp.ok('line', {
    action: 'submit',
    run_id: runId,
    station: 'analysis',
    work_id: 'design_brief',
    content: brief
  })
  await mcp.ok('line', { action: 'advance', run_id: runId })
  await expect(page.getByTestId('dock-wait')).toBeVisible()
  await expect(page.getByTestId('brief-waiting')).toContainText('Özet senden yanıt bekliyor')
  await expect(page.getByTestId('question-text')).toContainText('L braket 60x40x34, M4')

  // The user approves in the app.
  await page.getByRole('button', { name: 'Onayla', exact: true }).click()
  await page.getByTestId('question-submit').click()

  // The line moves on and now waits for Claude's model source.
  await expect(station(page, 'analysis')).toHaveAttribute('data-status', 'passed')
  await expect(station(page, 'route')).toHaveAttribute('data-status', 'passed')
  await expect(station(page, 'build')).toHaveAttribute('data-status', 'waiting_agent')
  await expect(page.getByTestId('viewer')).toContainText('Yapay zekâ bekleniyor: Model kaynağı')
  await expect(page.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')
  await expect(station(page, 'analysis')).toContainText('Geçti · 1 deneme') // 3 rounds, one evaluated gate

  // The summary panel now shows the approved brief.
  await page.getByTestId('tab-input').click()
  await expect(page.getByTestId('brief-title')).toHaveText('L braket 60x40x34, M4')
  await expect(page.getByTestId('brief-size')).toContainText('60 mm')
  await expect(page.getByTestId('brief-hole-taban1')).toContainText('Standart')
  const status = await mcp.ok('line', { action: 'status', run_id: runId })
  expect(status.data.status).toBe('waiting_agent')
  expect(status.data.blocking.work[0].kind).toBe('model_source')
})

test('T2c the decision key on the real daemon: a client that knows the token but not the key cannot approve the summary; the app can', async () => {
  const flags = realFlags()
  const page = await t.app(flags)
  const mcp = await t.mcp(flags)
  const { runId } = await newJob(mcp, 'Anahtar kanıtı')
  expect((await t.api<{ decision_key: string }>('/v1/settings')).decision_key).toBe('required')

  await mcp.ok('line', { action: 'advance', run_id: runId })
  await mcp.ok('line', {
    action: 'submit',
    run_id: runId,
    station: 'analysis',
    work_id: 'design_brief',
    content: realText('submissions', '01-analysis', 'design_brief', 'v2.txt')
  })
  await mcp.ok('line', { action: 'advance', run_id: runId })
  await expect(page.getByTestId('question-text')).toContainText('L braket 60x40x34, M4')

  // Someone who read the door file (token) and does NOT send the MCP header: no key, no decision.
  const g = t.gate()
  const summary = await t.api<{ blocking: { questions: { id: string; decision: boolean }[] } }>(
    `/v1/runs/${runId}/summary`
  )
  const question = summary.blocking.questions.find((q) => q.decision)!
  const post = (headers: Record<string, string>) =>
    fetch(`http://127.0.0.1:${g.port}/v1/runs/${runId}/answers`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${g.token}`, 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify({ answers: { [question.id]: 'Onayla' } })
    })
  const noKey = await post({})
  expect(noKey.status).toBe(403)
  expect(((await noKey.json()) as { error: { code: string } }).error.code).toBe('decision_key_required')
  const wrongKey = await post({ 'X-Cadai-Decision-Key': 'x'.repeat(43) })
  expect(wrongKey.status).toBe(403)
  expect(((await wrongKey.json()) as { error: { code: string } }).error.code).toBe('forbidden')
  // The same for the other decisions: settings and the folders the AI may read.
  const put = (path: string, body: unknown) =>
    fetch(`http://127.0.0.1:${g.port}${path}`, {
      method: 'PUT',
      headers: { Authorization: `Bearer ${g.token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    })
  expect((await put('/v1/settings', { human_decisions: 'relay' })).status).toBe(403)
  expect((await put('/v1/settings/allowed-folders', { folders: [homedir()] })).status).toBe(403)
  expect((await t.api<{ human_decisions: string }>('/v1/settings')).human_decisions).toBe('app_only')

  // Nothing happened to the question: it still waits for the user, who approves in the app (with the key).
  expect((await mcp.ok('line', { action: 'status', run_id: runId })).data.status).toBe('waiting_user')
  await page.getByRole('button', { name: 'Onayla', exact: true }).click()
  await page.getByTestId('question-submit').click()
  await expect(station(page, 'analysis')).toHaveAttribute('data-status', 'passed')
  await expect(station(page, 'build')).toHaveAttribute('data-status', 'waiting_agent')
})

test('T2b the user approves in the app and the line moves on with NO hand on it: the app tells the AI session, the AI (real MCP) sends the model source', async () => {
  test.setTimeout(420_000)
  const flags = realFlags()
  const record = join(t.dataDir, 'fake-ai-record.jsonl')
  const script = join(t.dataDir, 'mcp-script.json')
  // What the AI does when it is told it is its turn: through the REAL MCP server, the model source and `advance`.
  writeFileSync(
    script,
    JSON.stringify({
      actions: [
        {
          tool: 'line',
          args: {
            action: 'submit',
            run_id: '{run}',
            station: 'build',
            work_id: 'model_source',
            content: `@file:${realPath('submissions', '03-build', 'model_source', 'v2.txt')}`
          }
        },
        { tool: 'line', args: { action: 'advance', run_id: '{run}' } }
      ]
    })
  )
  const page = await t.app(flags, {
    env: {
      CADAI_AI_BIN: FAKE_AI,
      FAKE_AI_RECORD: record,
      FAKE_AI_PYTHON: corePython,
      FAKE_AI_MCP_SCRIPT: script,
      CADAI_AI_IDLE_MS: '1500'
    }
  })
  const records = (): { event: string; [k: string]: unknown }[] =>
    existsSync(record)
      ? readFileSync(record, 'utf8')
          .split('\n')
          .filter(Boolean)
          .map((l) => JSON.parse(l) as { event: string })
      : []
  const mcp = await t.mcp(flags) // the AI of this test hands in the summary and ends its turn
  const { runId } = await newJob(mcp, 'Elsiz hat')
  await expect(page.getByTestId('run-meta')).toContainText(shortId(runId))

  // the AI session of the app is up and idle at its prompt
  await page.getByTestId('ai-toggle').click()
  await page.getByTestId('ai-terminal-only').click()
  await expect(page.getByTestId('ai-terminal')).toContainText('FAKE-AI READY')
  await page.getByTestId('ai-close').click() // the drawer would cover the decision area; the session keeps running
  await until(() => records().some((e) => e.event === 'idle'), 15_000, 'the fake AI idle at its prompt')

  await mcp.ok('line', { action: 'advance', run_id: runId })
  await mcp.ok('line', {
    action: 'submit',
    run_id: runId,
    station: 'analysis',
    work_id: 'design_brief',
    content: realText('submissions', '01-analysis', 'design_brief', 'v2.txt')
  })
  await mcp.ok('line', { action: 'advance', run_id: runId })
  await expect(page.getByTestId('dock-wait')).toBeVisible()
  await expect(page.getByTestId('question-text')).toContainText('L braket 60x40x34, M4')
  expect(records().filter((e) => e.event === 'nudge')).toHaveLength(0) // the AI ended its turn; nothing was sent to it

  // The user approves in the app. From here on nobody touches the line.
  await page.getByRole('button', { name: 'Onayla', exact: true }).click()
  await page.getByTestId('question-submit').click()

  await until(
    () => records().some((e) => e.event === 'nudge'),
    60_000,
    'the app telling the AI it is its turn'
  )
  const lines = records().filter((e) => e.event === 'line')
  expect(lines.map((l) => l.text)).toEqual([
    `[cadai app] It is your turn again on run ${runId}: call line status, do the requested work, and continue.`
  ])
  // the AI answered through the real MCP server: submit + advance
  const acts = (): string =>
    records()
      .filter((e) => e.event === 'mcp-act')
      .map((e) => String(e.text))
      .join('')
  await until(() => acts().includes('MCP: line advance error=False'), 90_000, 'the AI calling advance')
  expect(acts()).toContain('MCP: line submit error=False')

  // and the line moved on by itself: the model source was taken, the model is built and checked
  await expect(station(page, 'build')).toHaveAttribute('data-status', 'passed', { timeout: 240_000 })
  const status = await t.api<{ stations: { id: string; status: string }[] }>(`/v1/runs/${runId}`)
  expect(Object.fromEntries(status.stations.map((s) => [s.id, s.status])).build).toBe('passed')
  expect(records().filter((e) => e.event === 'nudge')).toHaveLength(1) // exactly once
})

// ---------------------------------------------------------------------------------------------
// The printing side against the REAL daemon and the REAL OrcaSlicer (task 3.7). The slicer is the shared test
// install of core/tests/slicer/conftest.py (CADAI_SLICER_TEST_HOME, default ~/.cache/cadai-maker-tests/slicer):
// nothing is downloaded here. Without it the test skips and says why.

const SLICER_HOME =
  process.env.CADAI_SLICER_TEST_HOME ?? join(homedir(), '.cache', 'cadai-maker-tests', 'slicer')
const HAVE_SLICER = existsSync(join(SLICER_HOME, 'slicers', 'orca', 'state.json'))

test('T3 real line to G-code: L bracket to the model, printer chosen in the app, confirmed, sliced by the real OrcaSlicer, G-code in the delivery', async () => {
  test.skip(
    !HAVE_SLICER,
    `no shared OrcaSlicer test install at ${SLICER_HOME}; run the slicer tests of core once (core/tests/slicer/conftest.py) to create it`
  )
  test.setTimeout(600_000)
  mkdirSync(evidenceDir, { recursive: true })
  const flags = realFlags(['--slicer-home', SLICER_HOME, '--no-update-check'])
  const page = await t.app(flags)
  const mcp = await t.mcp(flags)
  const { runId, projectId } = await newJob(mcp, 'Gerçek baskı')
  await mcp.ok('line', { action: 'advance', run_id: runId })
  await expect(page.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')

  // The AI (here the MCP driver) hands in the summary and the model source; the USER approves the summary in the app.
  await mcp.ok('line', {
    action: 'submit',
    run_id: runId,
    station: 'analysis',
    work_id: 'design_brief',
    content: realText('submissions', '01-analysis', 'design_brief', 'v2.txt')
  })
  await mcp.ok('line', { action: 'advance', run_id: runId })
  await expect(page.getByTestId('dock-wait')).toBeVisible()
  await expect(page.getByTestId('decision-tag')).toContainText('Senin kararın') // a decision: only the app answers it
  await page.getByRole('button', { name: 'Onayla', exact: true }).click()
  await page.getByTestId('question-submit').click()
  await expect(station(page, 'build')).toHaveAttribute('data-status', 'waiting_agent')
  await mcp.ok('line', {
    action: 'submit',
    run_id: runId,
    station: 'build',
    work_id: 'model_source',
    content: realText('submissions', '03-build', 'model_source', 'v2.txt')
  })
  await mcp.ok('line', { action: 'advance', run_id: runId })

  // The model is built and verified by the real stations; only the visual verdict needs the AI.
  await expect(station(page, 'visual_verify')).toHaveAttribute('data-status', 'waiting_agent', {
    timeout: 240_000
  })
  const arts = await t.api<{ artifacts: { kind: string; meta: Record<string, unknown> }[] }>(
    `/v1/runs/${runId}/artifacts?kind=render&current=true`
  )
  const renderId = arts.artifacts.map((a) => a.meta.render_id).find((id) => typeof id === 'string')
  expect(renderId).toBeTruthy()
  const verdict = {
    ...JSON.parse(realText('submissions', '05-visual_verify', 'visual_verdict', 'v1.txt')),
    render_id: renderId
  }
  await mcp.ok('line', {
    action: 'submit',
    run_id: runId,
    station: 'visual_verify',
    work_id: 'visual_verdict',
    content: JSON.stringify(verdict)
  })
  await mcp.ok('line', { action: 'advance', run_id: runId })

  // Printability asks for a setup; the user does not wait for the AI: "Yazıcımı kendim seçeyim".
  await expect(station(page, 'printability')).toHaveAttribute('data-status', 'waiting_agent', {
    timeout: 120_000
  })
  await expect(page.getByTestId('agent-title')).toHaveText('Yapay zekâ bekleniyor: Baskı kurulumu')
  await expect(page.getByTestId('slicer-chip')).toContainText('Dilimleyici hazır')
  await page.getByTestId('selfpick-open').click()
  const picker = page.getByTestId('sp-picker')
  await page.getByTestId('sp-search').fill('MK4S 0.4')
  await expect(picker.getByTestId('pp-machine-item').first()).toBeVisible({ timeout: 30_000 })
  await picker.getByTestId('pp-machine-item').first().click()
  await expect(picker.getByTestId('sp-filaments')).toBeVisible({ timeout: 30_000 })
  await picker.getByTestId('pp-filament-item').filter({ hasText: /PLA/ }).first().click()
  await picker.getByTestId('pp-process-item').first().click()
  const plates = picker.getByTestId('pp-plate-item')
  await expect(page.getByTestId('sp-summary')).toContainText('°C', { timeout: 30_000 })
  if ((await plates.count()) > 1) await plates.first().check()
  await expect(page.getByTestId('sp-save')).toBeEnabled({ timeout: 30_000 })
  await shotReal(page, '50-gercek-yazici-secici')
  await page.getByTestId('sp-save').click()
  await expect(page.getByTestId('printer-badge')).toContainText('MK4S')

  // The line asks the user to confirm the setup (and maybe a plate, an orientation, the feedback): the app answers.
  const deadline = Date.now() + 420_000
  let sawCard = false
  let feedbackAnswered = false
  while (Date.now() < deadline) {
    if (/Tamamlandı/.test(await page.getByTestId('run-pill').innerText())) break
    if (await page.getByTestId('setup-card').isVisible()) {
      if (!sawCard) {
        sawCard = true
        await expect(page.getByTestId('setup-card-summary')).toContainText('°C')
        await shotReal(page, '51-gercek-kurulum-karti')
      }
      await page.getByTestId('setup-approve').click()
    } else if (await page.getByTestId('feedback-card').isVisible()) {
      await shotReal(page, '52-gercek-geri-besleme')
      await page.getByTestId('feedback-accept').click()
      feedbackAnswered = true
    } else if (await page.getByTestId('dock-wait').isVisible()) {
      // a plate or an orientation question: take the first offered answer
      await page.locator('.dock-wait .chip').first().click()
      await page.getByTestId('question-submit').click()
    } else if (await page.getByTestId('dock-halt').isVisible()) {
      throw new Error(`the real line stopped: ${await page.getByTestId('dock-halt').innerText()}`)
    }
    await page.waitForTimeout(700)
  }
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  expect(sawCard).toBe(true)
  void feedbackAnswered

  // The reports: numbers from the real G-code, readable on screen.
  await station(page, 'printability').click()
  await expect(page.getByTestId('printability-verdict')).toBeVisible()
  await expect(page.getByTestId('orientation-chosen')).toBeVisible()
  await shotReal(page, '53-gercek-basilabilirlik')
  await station(page, 'slice').click()
  const nozzle = (await page.getByTestId('slice-nozzle').innerText()).trim()
  const bed = (await page.getByTestId('slice-bed').innerText()).trim()
  expect(nozzle).toMatch(/^\d+(,\d+)? °C/)
  expect(bed).toMatch(/^\d+(,\d+)? °C/)
  await expect(page.getByTestId('slice-time')).toHaveText(/\d/)
  await expect(page.getByTestId('slice-verify')).toHaveAttribute('data-verified', 'true')
  await shotReal(page, '54-gercek-dilim-raporu')

  // The delivery lists the G-code, and the temperatures on screen are the ones the G-code itself carries.
  const files = page.getByTestId('delivery-files')
  const gcodeName = await files.locator('[data-testid$=".gcode"]').first().getAttribute('data-testid')
  expect(gcodeName).toBeTruthy()
  await expect(page.getByTestId('gcode-help')).toContainText('yazıcının doğrudan okuduğu dosya')
  await shotReal(page, '55-gercek-teslim-gcode')
  const dir = join(t.dataDir, 'projects', projectId, 'runs', runId, 'deliverables')
  const gcodeFile = readdirSync(dir).find((f) => f.endsWith('.gcode'))!
  const gcode = readFileSync(join(dir, gcodeFile), 'utf8')
  const fromGcode = Number(/; nozzle_temperature = (\d+)/.exec(gcode)?.[1])
  expect(Number.isFinite(fromGcode)).toBe(true)
  expect(Number(nozzle.split(' ')[0]!.replace(',', '.'))).toBe(fromGcode)
  await expectNoViolations(page, 'the real run with G-code')
})

async function shotReal(page: import('@playwright/test').Page, name: string): Promise<void> {
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(400)
    await page.screenshot({ path: join(evidenceDir, `${name}-${theme === 'Koyu' ? 'koyu' : 'acik'}.png`) })
  }
  await setTheme(page, 'Açık')
}

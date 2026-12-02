// The real client, stream and controller against the in-process mock daemon (API.md semantics).
import { mkdirSync, mkdtempSync, rmSync, truncateSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
// @ts-expect-error plain .mjs without types
import { createMockDaemon } from '../mock-daemon/daemon.mjs'
import { ApiError, type Event as RunEvent, createClient, streamRunEvents } from '../../src/renderer/api'
import type { DaemonState } from '../../src/shared/bridge'
import { AppController } from '../../src/renderer/state/controller'
import { blocking } from '../../src/renderer/state/selectors'

type Mock = ReturnType<typeof createMockDaemon>
let mock: Mock | null = null
afterEach(async () => {
  await mock?.stop()
  mock = null
})

async function boot(scenario: Record<string, unknown> = {}) {
  mock = createMockDaemon({ scenario: { stationMs: 30, ...scenario } }) as Mock
  const port = await mock.start()
  const baseUrl = `http://127.0.0.1:${port}`
  return { mock: mock as Mock, baseUrl, client: createClient({ baseUrl, token: mock.token }) }
}

const until = async (cond: () => boolean, ms = 8000): Promise<void> => {
  const end = Date.now() + ms
  while (!cond()) {
    if (Date.now() > end) throw new Error('timeout')
    await new Promise((r) => setTimeout(r, 15))
  }
}

describe('mock daemon security and errors', () => {
  it('401 without token, 403 for a foreign Origin, health needs no token', async () => {
    const { baseUrl } = await boot()
    expect((await fetch(`${baseUrl}/v1/projects`)).status).toBe(401)
    expect((await fetch(`${baseUrl}/v1/health`, { headers: { Origin: 'http://evil.example' } })).status).toBe(
      403
    )
    const health = await (await fetch(`${baseUrl}/v1/health`, { headers: { Origin: 'app://cadai' } })).json()
    expect(health).toMatchObject({ status: 'ok', ready: true })
  })
  it('maps validation and conflict errors into the documented shape', async () => {
    const { client } = await boot()
    expect(await client.createProject('  ').catch((e: unknown) => e)).toMatchObject({
      code: 'invalid_request',
      status: 400
    })
    const p = await client.createProject('x')
    const run = await client.createRun(p.id)
    expect(await client.retry(run.id, null).catch((e: unknown) => e)).toBeInstanceOf(ApiError)
    expect(await client.getRun('nope').catch((e: unknown) => e)).toMatchObject({ code: 'not_found' })
  })
})

describe('event stream against the mock', () => {
  it('replays history for a late subscriber and survives a dropped connection without loss', async () => {
    const { mock, baseUrl, client } = await boot({ stationMs: 60 })
    const p = await client.createProject('x')
    const run = await client.createRun(p.id)
    await client.advance(run.id)
    const events: RunEvent[] = []
    const stream = streamRunEvents({
      baseUrl,
      token: mock.token,
      runId: run.id,
      onEvent: (e) => events.push(e),
      backoff: { initialMs: 20, maxMs: 40, factor: 2 }
    })
    await until(() => events.length > 5)
    mock.holdSse(300) // events pile up while the client cannot reconnect
    mock.dropSse()
    const final = await (async () => {
      for (;;) {
        const r = await client.getRun(run.id)
        if (r.status === 'completed') return r
        await new Promise((r2) => setTimeout(r2, 30))
      }
    })()
    await until(() => events.length === final.last_event_seq)
    stream.close()
    expect(events.map((e) => e.seq)).toEqual(Array.from({ length: final.last_event_seq }, (_, i) => i + 1))
    const connects = mock.stats().sseConnects
    expect(connects[0].lastEventId).toBeNull()
    expect(connects.slice(1).some((c: { lastEventId: string | null }) => c.lastEventId !== null)).toBe(true)
  })
})

function memoryStorage(): Pick<Storage, 'getItem' | 'setItem'> {
  const m = new Map<string, string>()
  return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => void m.set(k, v) }
}

describe('AppController against the mock', () => {
  /** `storage` is the "last viewed" memory; each test gets its own unless it shares one on purpose. */
  function controllerFor(
    baseUrl: string,
    token: string,
    storage: Pick<Storage, 'getItem' | 'setItem'> = memoryStorage()
  ) {
    const up: DaemonState = { status: 'up', info: { baseUrl, token } }
    const c = new AppController({
      bridge: { getDaemon: async () => up, restartDaemon: async () => up, onDaemonState: () => () => {} },
      healthIntervalMs: { waiting: 30, connected: 100 },
      storage
    })
    c.start()
    return c
  }

  it('creates a project, runs to a gate failure, retries and completes', async () => {
    const { mock, baseUrl } = await boot({ failAt: 'numeric_verify' })
    const c = controllerFor(baseUrl, mock.token)
    try {
      await until(() => c.getState().connection.health === 'ok')
      await c.createProject('Deneme')
      await until(() => c.getState().run?.status === 'idle')
      expect((await c.startRun([{ kind: 'text', text: 'L braket' }])).started).toBe(true)
      await until(() => c.getState().run?.status === 'halted')
      await until(() => blocking(c.getState().run!) !== null)
      const b = blocking(c.getState().run!)!
      expect(b.station).toBe('numeric_verify')
      expect(b.checks[0]).toMatchObject({
        id: 'hole.2.position',
        expected: 45,
        actual: 42.4,
        tolerance: 0.1,
        unit: 'mm',
        waivable: true,
        fix_station: 'build'
      })
      expect(
        c
          .getState()
          .run!.stations.slice(0, 4)
          .every((s) => s.status === 'passed')
      ).toBe(true)
      expect(await c.retry()).toBe(true)
      await until(() => c.getState().run?.status === 'completed')
      expect(c.getState().run!.stations.every((s) => s.status === 'passed')).toBe(true)
      expect(c.getState().run!.stations[4]!.attempts).toBe(2)
    } finally {
      c.dispose()
    }
  })

  it('answers a question, and waives a failed check then continues', async () => {
    const { mock, baseUrl } = await boot({ askAt: 'analysis', failAt: 'build' })
    const c = controllerFor(baseUrl, mock.token)
    try {
      await until(() => c.getState().connection.health === 'ok')
      await c.createProject('Soru')
      await until(() => c.getState().run?.status === 'idle')
      await c.startRun([{ kind: 'text', text: 'x' }])
      await until(() => c.getState().run?.status === 'waiting_user')
      await until(() => (blocking(c.getState().run!)?.questions.length ?? 0) > 0)
      expect(await c.answer({ wall_mm: '3.5' })).toBe(true)
      await until(() => c.getState().run?.status === 'halted')
      await until(() => blocking(c.getState().run!) !== null)
      const ids = blocking(c.getState().run!)!.checks.map((x) => x.id)
      expect(await c.waive('build', ids, 'ok')).toBe(false) // reason too short is rejected by the daemon
      expect(c.getState().notice?.text).toContain('3 characters')
      expect(await c.waive('build', ids, 'kabul ediyorum')).toBe(true)
      await until(() => c.getState().run?.status === 'completed')
      expect(c.getState().run!.stations[3]!.status).toBe('passed_waived')
    } finally {
      c.dispose()
    }
  })

  it('shows the MCP badge while an AI client is attached and drops it when it leaves', async () => {
    const { mock, baseUrl } = await boot()
    const c = controllerFor(baseUrl, mock.token)
    try {
      await until(() => c.getState().connection.health === 'ok')
      expect(c.getState().agent).toEqual({ connected: false, name: null, lastSeenAt: null })
      mock.scenario.mcp = 1
      mock.scenario.mcpName = 'Codex'
      await until(() => c.getState().agent.connected)
      expect(c.getState().agent.name).toBe('Codex')
      expect(c.getState().agent.lastSeenAt).not.toBeNull()
      mock.scenario.mcp = 2 // seen a while ago, gone now
      await until(() => !c.getState().agent.connected)
      expect(c.getState().agent).toMatchObject({ name: 'Codex', lastSeenAt: expect.any(String) })
      mock.scenario.mcp = 0
      await until(() => c.getState().agent.lastSeenAt === null)
    } finally {
      c.dispose()
    }
  })

  it('opens a run another client created when nothing is open, and keeps the list fresh', async () => {
    const { mock, baseUrl, client } = await boot()
    const c = controllerFor(baseUrl, mock.token)
    try {
      await until(() => c.getState().connection.health === 'ok')
      expect(c.getState().run).toBeNull()
      const p = await client.createProject('Claude projesi')
      await until(() => c.getState().projects.some((x) => x.id === p.id))
      expect(c.getState().run).toBeNull() // a project without a run is not a run
      const run = await client.createRun(p.id)
      await until(() => c.getState().run?.runId === run.id)
      expect(c.getState().projectId).toBe(p.id)
      expect(c.getState().agentRun).toBeNull()
    } finally {
      c.dispose()
    }
  })

  it('only offers a run another client created while the user looks at a different one', async () => {
    const { mock, baseUrl, client } = await boot()
    const c = controllerFor(baseUrl, mock.token)
    try {
      await until(() => c.getState().connection.health === 'ok')
      await c.createProject('Benim')
      await until(() => c.getState().run?.status === 'idle')
      const mine = c.getState().run!.runId
      const p = await client.createProject('Claude')
      const run = await client.createRun(p.id)
      await until(() => c.getState().agentRun?.runId === run.id)
      expect(c.getState().agentRun).toMatchObject({ projectId: p.id, projectName: 'Claude' })
      expect(c.getState().run!.runId).toBe(mine) // never switched by force
      c.openAgentRun()
      expect(c.getState().run!.runId).toBe(run.id)
      expect(c.getState().agentRun).toBeNull()
    } finally {
      c.dispose()
    }
  })

  it("does not mistake its own new runs for Claude's", async () => {
    const { mock, baseUrl } = await boot()
    const c = controllerFor(baseUrl, mock.token)
    try {
      await until(() => c.getState().connection.health === 'ok')
      await c.createProject('Birinci')
      for (let i = 0; i < 4; i++) await c.newRun()
      await new Promise((r) => setTimeout(r, 400)) // several workspace polls
      expect(c.getState().agentRun).toBeNull()
    } finally {
      c.dispose()
    }
  })

  it('remembers the last viewed run across a restart and ignores one that is gone', async () => {
    const { mock, baseUrl, client } = await boot()
    const storage = memoryStorage()
    const first = controllerFor(baseUrl, mock.token, storage)
    await until(() => first.getState().connection.health === 'ok')
    await first.createProject('A')
    const a = first.getState().run!.runId
    const pa = first.getState().projectId!
    const second = await client.createRun(pa)
    await first.createProject('B') // latest project, but the user goes back to A's older run
    const aRun = (await client.listProjects()).find((p) => p.id === pa)!.run_ids[0]!
    expect(aRun).toBe(a)
    await first.selectProject(pa) // opens A's latest run (the second one)
    expect(first.getState().run!.runId).toBe(second.id)
    first.dispose()

    const reopened = controllerFor(baseUrl, mock.token, storage)
    try {
      await until(() => reopened.getState().run !== null)
      expect(reopened.getState().run!.runId).toBe(second.id)
      expect(reopened.getState().projectId).toBe(pa)
    } finally {
      reopened.dispose()
    }

    const stranger = controllerFor(baseUrl, mock.token, {
      getItem: () => JSON.stringify({ projectId: 'p_gone', runId: 'r_gone' }),
      setItem: () => {}
    })
    try {
      await until(() => stranger.getState().run !== null) // falls back to the latest project
      expect(stranger.getState().projectId).not.toBe('p_gone')
    } finally {
      stranger.dispose()
    }
  })

  it('reports "preparing" while the daemon is not ready', async () => {
    const { mock, baseUrl } = await boot({ notReadyMs: 400 })
    const c = controllerFor(baseUrl, mock.token)
    try {
      await until(() => c.getState().connection.health === 'preparing')
      await until(() => c.getState().connection.health === 'ok')
    } finally {
      c.dispose()
    }
  })
})

describe('Claude (waiting_agent) against the mock', () => {
  const submit = (baseUrl: string, token: string, rid: string, body: Record<string, unknown>) =>
    fetch(`${baseUrl}/v1/runs/${rid}/submissions`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    })

  function controllerFor(baseUrl: string, token: string) {
    const up: DaemonState = { status: 'up', info: { baseUrl, token } }
    const c = new AppController({
      bridge: { getDaemon: async () => up, restartDaemon: async () => up, onDaemonState: () => () => {} },
      healthIntervalMs: { waiting: 30, connected: 100 },
      storage: { getItem: () => null, setItem: () => {} }
    })
    c.start()
    return c
  }

  it('waits for work, shows "Yapay zekâ gönderdi", and continues after submission + advance', async () => {
    const { mock, baseUrl, client } = await boot({ agentAt: 'analysis' })
    const c = controllerFor(baseUrl, mock.token)
    try {
      await until(() => c.getState().connection.health === 'ok')
      await c.createProject('Claude')
      await until(() => c.getState().run?.status === 'idle')
      await c.startRun([{ kind: 'text', text: 'x' }])
      await until(() => c.getState().run?.status === 'waiting_agent')
      await until(() => (blocking(c.getState().run!)?.work.length ?? 0) > 0)
      const run = c.getState().run!
      expect(run.stations.find((x) => x.id === 'analysis')!.status).toBe('waiting_agent')
      expect(blocking(run)!.work[0]).toMatchObject({ id: 'design_brief', kind: 'design_brief' })
      const summary = await client.getSummary(run.runId)
      expect(summary).toMatchObject({ status: 'waiting_agent', halted_at: 'analysis' })
      expect(summary.blocking!.work).toHaveLength(1)

      const res = await submit(baseUrl, mock.token, run.runId, {
        station: 'analysis',
        work_id: 'design_brief',
        content: '{"part":"bracket"}'
      })
      expect(res.status).toBe(201)
      expect(await res.json()).toMatchObject({ revision: 1 })
      await until(() => c.getState().run!.submissions.length === 1)
      expect(c.getState().run!.submissions[0]).toMatchObject({
        station: 'analysis',
        workId: 'design_brief',
        kind: 'design_brief',
        sizeBytes: 18
      })
      expect(c.getState().notice).toMatchObject({ kind: 'info', text: 'Yapay zekâ gönderdi: Tasarım özeti.' })
      expect(c.getState().run!.status).toBe('waiting_agent') // a submission never advances

      await client.advance(run.runId) // what Claude does next
      await until(() => c.getState().run?.status === 'completed')
    } finally {
      c.dispose()
    }
  })

  it('a "bad" submission stops at the gate; a corrected one and a retry get through', async () => {
    const { mock, baseUrl, client } = await boot({ agentAt: 'analysis', stationMs: 30 })
    const c = controllerFor(baseUrl, mock.token)
    try {
      await until(() => c.getState().connection.health === 'ok')
      await c.createProject('Kötü')
      await until(() => c.getState().run?.status === 'idle')
      await c.startRun([{ kind: 'text', text: 'x' }])
      await until(() => c.getState().run?.status === 'waiting_agent')
      const rid = c.getState().run!.runId
      await submit(baseUrl, mock.token, rid, { station: 'analysis', work_id: 'design_brief', content: 'bad' })
      await client.advance(rid)
      await until(() => c.getState().run?.status === 'halted')
      await until(() => blocking(c.getState().run!) !== null)
      expect(blocking(c.getState().run!)!.checks[0]).toMatchObject({
        id: 'design_brief.valid',
        waivable: false
      })
      await client.advance(rid).catch(() => {})
      expect(c.getState().run!.status).toBe('halted') // still stopped: nothing new was handed in

      await submit(baseUrl, mock.token, rid, {
        station: 'analysis',
        work_id: 'design_brief',
        content: '{"ok":1}'
      })
      expect(await c.retry()).toBe(true)
      await until(() => c.getState().run?.status === 'completed')
      expect(c.getState().run!.submissions).toHaveLength(2)
    } finally {
      c.dispose()
    }
  })

  it('refuses a submission while the run is running or completed (409) and checks its fields (400)', async () => {
    const { mock, baseUrl, client } = await boot({ stationMs: 300 })
    const p = await client.createProject('x')
    const run = await client.createRun(p.id)
    await client.addInput(run.id, { kind: 'text', text: 'x' })
    await client.advance(run.id)
    const ok = { station: 'analysis', work_id: 'w', content: 'c' }
    expect((await submit(baseUrl, mock.token, run.id, ok)).status).toBe(409)
    expect((await submit(baseUrl, mock.token, run.id, { ...ok, station: 'nope' })).status).toBe(400)
    expect(
      (await submit(baseUrl, mock.token, run.id, { ...ok, content: 'x'.repeat(1024 * 1024 + 1) })).status
    ).toBe(400)
    await until(() => mock.stats().runs[0].status === 'completed')
    expect((await submit(baseUrl, mock.token, run.id, ok)).status).toBe(409)
  })
})

describe('input file policy (API.md) against the mock', () => {
  let dir = ''
  afterEach(() => rmSync(dir, { recursive: true, force: true }))
  function files() {
    dir = mkdtempSync(join(tmpdir(), 'cadai-in-'))
    const file = (rel: string, size = 3): string => {
      const path = join(dir, rel)
      mkdirSync(join(path, '..'), { recursive: true })
      writeFileSync(path, 'x'.repeat(size))
      return path
    }
    return { file, dir }
  }

  it('accepts listed extensions and refuses the rest, with the daemon message and hint', async () => {
    const { client } = await boot()
    const { file, dir } = files()
    const p = await client.createProject('x')
    const run = await client.createRun(p.id)
    await client.addInput(run.id, { kind: 'file', path: file('part.STEP') })
    await client.addInput(run.id, { kind: 'image', path: file('photo.heic') })
    const bad = await client
      .addInput(run.id, { kind: 'file', path: file('tool.exe') })
      .catch((e: unknown) => e)
    expect(bad).toMatchObject({ code: 'invalid_request', status: 400 })
    expect((bad as ApiError).message).toContain('".exe" is not accepted')
    expect((bad as ApiError).hint).toContain('stl')
    expect(
      await client.addInput(run.id, { kind: 'image', path: file('part2.stl') }).catch((e: unknown) => e)
    ).toMatchObject({ code: 'invalid_request' })
    for (const rel of [
      '.ssh/notes.txt',
      '.aws/config.txt',
      '.env/a.txt',
      'proj/.env.local/a.txt',
      '.claude/x.md'
    ]) {
      const err = await client.addInput(run.id, { kind: 'file', path: file(rel) }).catch((e: unknown) => e)
      expect(err, rel).toMatchObject({ code: 'invalid_request' })
      expect((err as ApiError).message).toContain('cannot be used')
      expect((err as ApiError).hint).toContain('Copy the file')
    }
    expect(
      await client.addInput(run.id, { kind: 'file', path: join(dir, 'missing.stl') }).catch((e: unknown) => e)
    ).toMatchObject({ code: 'invalid_request' })
  })

  it('refuses a file over the size limit', async () => {
    const { client } = await boot({ maxInputBytes: 1024 })
    const { file } = files()
    const p = await client.createProject('x')
    const run = await client.createRun(p.id)
    const big = file('big.stl', 2048)
    expect(
      (await client.addInput(run.id, { kind: 'file', path: big }).catch((e: unknown) => e)) as ApiError
    ).toMatchObject({
      code: 'invalid_request',
      message: expect.stringContaining('larger than')
    })
    truncateSync(big, 10)
    await client.addInput(run.id, { kind: 'file', path: big })
  })

  it('controller.startRun reports refused files, keeps the line idle, and does not resend accepted ones', async () => {
    const { mock, baseUrl } = await boot()
    const { file } = files()
    const up: DaemonState = { status: 'up', info: { baseUrl, token: mock.token } }
    const c = new AppController({
      bridge: { getDaemon: async () => up, restartDaemon: async () => up, onDaemonState: () => () => {} },
      healthIntervalMs: { waiting: 30, connected: 100 },
      storage: { getItem: () => null, setItem: () => {} }
    })
    c.start()
    try {
      await until(() => c.getState().connection.health === 'ok')
      await c.createProject('Dosya')
      await until(() => c.getState().run?.status === 'idle')
      const good = { kind: 'file' as const, path: file('ok.step') }
      const bad = { kind: 'file' as const, path: file('bad.exe') }
      const first = await c.startRun([good, bad, { kind: 'text', text: 'tarif' }])
      expect(first.started).toBe(false)
      expect(first.posted).toEqual([good, { kind: 'text', text: 'tarif' }])
      expect(first.rejected).toHaveLength(1)
      expect(first.rejected[0]!.message).toContain('".exe" is not accepted')
      expect(first.rejected[0]!.message).toContain('Accepted files')
      expect(c.getState().run!.status).toBe('idle')
      expect(c.getState().notice).toBeNull() // shown in the drop zone, not as a toast
      const second = await c.startRun([])
      expect(second.started).toBe(true)
      await until(() => c.getState().run?.status === 'completed')
    } finally {
      c.dispose()
    }
  })
})

// How the app starts the daemon, where the decision key goes (the main process memory and nowhere else), and what it
// does when the daemon it finds was started by someone else.
import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { resolveDaemonCommand } from '../../src/main/config'
import { DaemonManager, parseHandshakeFull } from '../../src/main/daemon'
import type { TakeoverDeps } from '../../src/main/takeover'
import type { DaemonState } from '../../src/shared/bridge'

const KEY = 'DECISION-KEY-' + 'k'.repeat(30)
const TOKEN = 'TOKEN-' + 't'.repeat(30)
const dir = mkdtempSync(join(tmpdir(), 'cadai-daemonkey-'))

/** A stand-in "daemon": prints a handshake line and then waits for stdin to close (or exits with `exit`). */
function script(name: string, handshake: Record<string, unknown>, exit?: number): string {
  const file = join(dir, `${name}.mjs`)
  writeFileSync(
    file,
    `console.log(JSON.stringify(${JSON.stringify(handshake)}))\n` +
      (exit === undefined
        ? 'process.stdin.resume(); process.stdin.on("end", () => process.exit(0))\n'
        : `setTimeout(() => process.exit(${exit}), 30)\n`)
  )
  return file
}
const cmd = (file: string, ...extra: string[]) => ({
  command: process.execPath,
  args: [file, ...extra],
  cwd: dir
})

const own = script('own', { port: 4321, token: TOKEN, pid: 111, version: '1', decision_key: KEY })
const foreign = script('foreign', { port: 4322, token: TOKEN, pid: 4242, version: '1' }, 3)

function fakeDeps(over: { busy?: boolean; mode?: string | null; killWorks?: boolean } = {}) {
  let alive = true
  const kills: number[] = []
  const deps: TakeoverDeps = {
    fetch: (async (url: string) => {
      const path = String(url).replace(/^http:\/\/127\.0\.0\.1:\d+/, '')
      if (!alive) throw new Error('refused')
      const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200 })
      if (path === '/v1/health') return json({})
      if (path === '/v1/settings')
        return json(over.mode === null ? {} : { decision_key: over.mode ?? 'required' })
      if (path === '/v1/projects') return json({ projects: [{ run_ids: ['r'] }] })
      if (path.startsWith('/v1/runs/')) return json({ status: over.busy ? 'running' : 'completed' })
      return new Response('{}', { status: 404 })
    }) as unknown as typeof fetch,
    kill: (pid) => {
      kills.push(pid)
      if (over.killWorks !== false) alive = false
    },
    sleep: async () => {},
    exited: async () => !alive,
    ownPid: process.pid
  }
  return { deps, kills }
}

let manager: DaemonManager | null = null
afterEach(async () => {
  await manager?.stop()
  manager = null
})

describe('parseHandshakeFull', () => {
  it('reads the key and the pid', () => {
    const hs = parseHandshakeFull(JSON.stringify({ port: 1234, token: TOKEN, pid: 7, decision_key: KEY }))
    expect(hs.decisionKey).toBe(KEY)
    expect(hs.pid).toBe(7)
    expect(hs.info).toEqual({ baseUrl: 'http://127.0.0.1:1234', token: TOKEN })
  })
  it('has no key when the daemon issued none (another process started it)', () => {
    const hs = parseHandshakeFull(JSON.stringify({ port: 1234, token: TOKEN, pid: 7 }))
    expect(hs.decisionKey).toBeNull()
  })
  it('ignores a malformed key or pid instead of trusting it', () => {
    const hs = parseHandshakeFull(JSON.stringify({ port: 1234, token: TOKEN, pid: '7', decision_key: 5 }))
    expect(hs.decisionKey).toBeNull()
    expect(hs.pid).toBeNull()
  })
  it('does not put the key in the info object that goes to the renderer', () => {
    const hs = parseHandshakeFull(JSON.stringify({ port: 1234, token: TOKEN, decision_key: KEY }))
    expect(JSON.stringify(hs.info)).not.toContain(KEY)
  })
})

describe('the daemon command line', () => {
  it('starts the daemon with --decision-key required', () => {
    const c = resolveDaemonCommand('/app', { CADAI_DAEMON_PYTHON: process.execPath }, null)
    const i = c.args.indexOf('--decision-key')
    expect(i).toBeGreaterThan(-1)
    expect(c.args[i + 1]).toBe('required')
  })
  it('never carries a key itself (the daemon makes it)', () => {
    const c = resolveDaemonCommand('/app', { CADAI_DAEMON_PYTHON: process.execPath }, null)
    expect(c.args.join(' ')).not.toMatch(/KEY-|[A-Za-z0-9_-]{40,}/)
  })
})

describe('DaemonManager and the decision key', () => {
  it('keeps the key in the main process only: it is not in the state the renderer gets', async () => {
    manager = new DaemonManager(() => cmd(own, '--decision-key', 'required'), fakeDeps().deps)
    const seen: DaemonState[] = []
    manager.onState((s) => seen.push(s))
    const state = await manager.start()
    expect(state.status).toBe('up')
    expect(manager.decisionKey()).toBe(KEY)
    expect(JSON.stringify([state, ...seen, manager.state])).not.toContain(KEY)
  })

  it('without --decision-key in the command (a test double) it neither takes over nor claims a key', async () => {
    const f = fakeDeps()
    manager = new DaemonManager(() => cmd(foreign), f.deps)
    const state = await manager.start()
    expect(state).toMatchObject({ status: 'up' })
    expect(state.status === 'up' && state.keyless).toBeUndefined()
    expect(f.kills).toEqual([])
    expect(manager.decisionKey()).toBeNull()
  })
})

describe('taking over a daemon the app did not start', () => {
  const keyed = (file: string) => () => cmd(file, '--decision-key', 'required')

  it('idle: stops it politely and starts its own with the key', async () => {
    const f = fakeDeps({ busy: false })
    let spawns = 0
    manager = new DaemonManager(
      () => cmd(spawns++ === 0 ? foreign : own, '--decision-key', 'required'),
      f.deps
    )
    const seen: DaemonState[] = []
    manager.onState((s) => seen.push(s))
    const state = await manager.start()
    expect(f.kills).toEqual([4242])
    expect(spawns).toBe(2)
    expect(state.status).toBe('up')
    expect(state.status === 'up' && state.info.baseUrl).toBe('http://127.0.0.1:4321')
    expect(manager.decisionKey()).toBe(KEY)
    // the user never sees the foreign daemon as "up", then gone
    expect(seen.filter((s) => s.status === 'up' && s.info.baseUrl.endsWith(':4322'))).toEqual([])
    expect(seen.some((s) => s.status === 'down')).toBe(false)
  })

  it('a job is running: leaves it alone, stays attached and says it has no key', async () => {
    const f = fakeDeps({ busy: true })
    manager = new DaemonManager(keyed(foreign), f.deps, 3_600_000)
    const state = await manager.start()
    expect(f.kills).toEqual([])
    expect(state).toMatchObject({ status: 'up', keyless: { mode: 'required' } })
    expect(state.status === 'up' && state.info.baseUrl).toBe('http://127.0.0.1:4322')
    expect(manager.decisionKey()).toBeNull()
  })

  it('keeps looking while busy but does not tell the renderer the same thing again and again', async () => {
    const f = fakeDeps({ busy: true })
    manager = new DaemonManager(keyed(foreign), f.deps, 10)
    const seen: DaemonState[] = []
    manager.onState((s) => seen.push(s))
    await manager.start()
    await new Promise((r) => setTimeout(r, 120))
    expect(seen.filter((s) => s.status === 'up')).toHaveLength(1)
  })

  it('"Şimdi yeniden başlat" replaces it even though a job runs', async () => {
    const f = fakeDeps({ busy: true })
    let spawns = 0
    manager = new DaemonManager(
      () => cmd(spawns++ === 0 ? foreign : own, '--decision-key', 'required'),
      f.deps,
      3_600_000
    )
    await manager.start()
    const state = await manager.takeOverNow()
    expect(f.kills).toEqual([4242])
    expect(state.status === 'up' && state.keyless).toBeUndefined()
    expect(manager.decisionKey()).toBe(KEY)
  })

  it('retries by itself and takes over once the job is done', async () => {
    const f = fakeDeps({ busy: true })
    let spawns = 0
    manager = new DaemonManager(
      () => cmd(spawns++ === 0 ? foreign : own, '--decision-key', 'required'),
      f.deps,
      20
    )
    await manager.start()
    expect(f.kills).toEqual([])
    const next = new Promise<DaemonState>((resolve) =>
      manager!.onState((s) => {
        if (s.status === 'up' && !s.keyless) resolve(s)
      })
    )
    // the job finishes
    f.deps.fetch = (async (url: string) => {
      const p = String(url)
      const ok = (b: unknown) => new Response(JSON.stringify(b), { status: 200 })
      if (p.endsWith('/v1/projects')) return ok({ projects: [] })
      if (p.endsWith('/v1/print/status')) return new Response('{}', { status: 503 })
      if (p.endsWith('/v1/settings')) return ok({ decision_key: 'required' })
      throw new Error('refused')
    }) as unknown as typeof fetch
    await next
    expect(f.kills).toEqual([4242])
    expect(manager.decisionKey()).toBe(KEY)
  })

  it('a daemon that cannot take a key (old, no decision_key setting) is left alone without a notice', async () => {
    const f = fakeDeps({ mode: null })
    manager = new DaemonManager(keyed(foreign), f.deps)
    const state = await manager.start()
    expect(f.kills).toEqual([])
    expect(state.status === 'up' && state.keyless).toBeUndefined()
  })

  it('an optional-mode foreign daemon is still replaced when idle (the app wants the key)', async () => {
    const f = fakeDeps({ mode: 'optional' })
    let spawns = 0
    manager = new DaemonManager(
      () => cmd(spawns++ === 0 ? foreign : own, '--decision-key', 'required'),
      f.deps
    )
    await manager.start()
    expect(f.kills).toEqual([4242])
  })

  it('when it cannot stop the daemon it stays attached and keeps the notice', async () => {
    const f = fakeDeps({ busy: false, killWorks: false })
    manager = new DaemonManager(keyed(foreign), f.deps, 3_600_000)
    const state = await manager.start()
    expect(state).toMatchObject({ status: 'up', keyless: { mode: 'required' } })
  })
})

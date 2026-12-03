// A daemon some AI client started has no decision key the app could know. The app replaces it only when that
// costs nothing (no job running); otherwise it leaves it alone and says why.
import { describe, expect, it } from 'vitest'
import { daemonBusy, readKeyMode, takeOver } from '../../src/main/takeover'
import type { DaemonInfo } from '../../src/shared/bridge'

const info: DaemonInfo = { baseUrl: 'http://127.0.0.1:4321', token: 'tok-tok-tok-tok-tok-tok' }

interface World {
  runs?: Record<string, string> // run id -> status
  updateJob?: string
  settings?: unknown
  /** The daemon stays alive after SIGTERM. */
  immortal?: boolean
  broken?: boolean
  /** The port closes at once but the process lingers this many polls (it is still shutting down). */
  lingers?: number
}

function world(w: World = {}) {
  let alive = true
  let lingerLeft = w.lingers ?? 0
  const kills: { pid: number; signal: string }[] = []
  const paths: string[] = []
  const fetchFn = (async (url: string, init?: RequestInit) => {
    const path = String(url).replace(info.baseUrl, '')
    paths.push(`${init?.method ?? 'GET'} ${path}`)
    if (!alive || w.broken) throw new Error('connection refused')
    expect((init?.headers as Record<string, string>).Authorization).toBe(`Bearer ${info.token}`)
    const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200 })
    const runs = w.runs ?? {}
    if (path === '/v1/health') return json({ status: 'ok' })
    if (path === '/v1/projects') return json({ projects: [{ id: 'p', run_ids: Object.keys(runs) }] })
    const m = /^\/v1\/runs\/([^/]+)$/.exec(path)
    if (m) return json({ id: m[1], status: runs[m[1]!] })
    if (path === '/v1/print/status')
      return w.updateJob === undefined
        ? new Response('{}', { status: 503 })
        : json({ update_job: { state: w.updateJob } })
    if (path === '/v1/settings')
      return json(w.settings ?? { human_decisions: 'app_only', decision_key: 'required' })
    return new Response('{}', { status: 404 })
  }) as unknown as typeof fetch
  const deps = {
    fetch: fetchFn,
    kill: (pid: number, signal: string) => {
      kills.push({ pid, signal })
      if (!w.immortal) alive = false
    },
    sleep: async () => {},
    exited: async (_pid: number) => {
      if (alive) return false
      if (lingerLeft > 0) {
        lingerLeft -= 1
        return false
      }
      return true
    },
    ownPid: 999
  }
  return { deps, kills, paths }
}

describe('daemonBusy', () => {
  it('is false for an idle daemon', async () => {
    expect(await daemonBusy(info, world({ runs: { r1: 'completed', r2: 'waiting_user' } }).deps.fetch)).toBe(
      false
    )
  })
  it('is true while a run is running', async () => {
    expect(await daemonBusy(info, world({ runs: { r1: 'completed', r2: 'running' } }).deps.fetch)).toBe(true)
  })
  it('is true while the slicer is being installed', async () => {
    expect(await daemonBusy(info, world({ updateJob: 'running' }).deps.fetch)).toBe(true)
  })
  it('is false when there is no print environment (503) and no run', async () => {
    expect(await daemonBusy(info, world({}).deps.fetch)).toBe(false)
  })
  it('is true when it cannot tell (unreachable daemon): never guess "idle"', async () => {
    expect(await daemonBusy(info, world({ broken: true }).deps.fetch)).toBe(true)
  })
})

describe('readKeyMode', () => {
  it('reads the daemon decision_key mode', async () => {
    expect(await readKeyMode(info, world().deps.fetch)).toBe('required')
    expect(await readKeyMode(info, world({ settings: { decision_key: 'optional' } }).deps.fetch)).toBe(
      'optional'
    )
  })
  it('is null for an old daemon that does not report it, or an unreachable one', async () => {
    expect(
      await readKeyMode(info, world({ settings: { human_decisions: 'app_only' } }).deps.fetch)
    ).toBeNull()
    expect(await readKeyMode(info, world({ broken: true }).deps.fetch)).toBeNull()
  })
})

describe('takeOver', () => {
  it('stops an idle foreign daemon with SIGTERM and waits until it is gone', async () => {
    const w = world({ runs: { r1: 'completed' } })
    expect(await takeOver({ info, pid: 4242 }, w.deps)).toBe('stopped')
    expect(w.kills).toEqual([{ pid: 4242, signal: 'SIGTERM' }])
  })

  it('does NOT stop a daemon with a running job', async () => {
    const w = world({ runs: { r1: 'running' } })
    expect(await takeOver({ info, pid: 4242 }, w.deps)).toBe('busy')
    expect(w.kills).toEqual([])
  })

  it('does not stop a daemon it cannot ask about its jobs', async () => {
    const w = world({ broken: true })
    expect(await takeOver({ info, pid: 4242 }, w.deps)).toBe('busy')
    expect(w.kills).toEqual([])
  })

  it('force: stops it even with a running job (the user pressed "Şimdi yeniden başlat")', async () => {
    const w = world({ runs: { r1: 'running' } })
    expect(await takeOver({ info, pid: 4242 }, w.deps, { force: true })).toBe('stopped')
    expect(w.kills).toEqual([{ pid: 4242, signal: 'SIGTERM' }])
  })

  it.each([[null], [0], [1], [-5], [3.5], [999]])('never signals the unusable pid %s', async (pid) => {
    const w = world()
    expect(await takeOver({ info, pid }, w.deps)).toBe('failed')
    expect(w.kills).toEqual([])
  })

  it('waits for the process to leave, not only for its port to close (it still holds the data folder)', async () => {
    const w = world({ lingers: 5 })
    let polls = 0
    const exited = w.deps.exited
    w.deps.exited = async (pid) => {
      polls += 1
      return exited(pid)
    }
    expect(await takeOver({ info, pid: 4242 }, w.deps)).toBe('stopped')
    expect(polls).toBeGreaterThanOrEqual(6)
  })

  it('gives up (no SIGKILL) when the daemon does not exit', async () => {
    const w = world({ immortal: true })
    expect(await takeOver({ info, pid: 4242 }, w.deps)).toBe('failed')
    expect(w.kills).toEqual([{ pid: 4242, signal: 'SIGTERM' }])
  })

  it('treats a kill that throws (process already gone / not ours) as failed', async () => {
    const w = world()
    w.deps.kill = () => {
      throw new Error('EPERM')
    }
    expect(await takeOver({ info, pid: 4242 }, w.deps)).toBe('failed')
  })
})

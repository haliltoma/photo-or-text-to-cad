import type { DaemonInfo } from '../shared/bridge'

/** A daemon the app did not start: its address and the pid its gate file names. */
export interface ForeignDaemon {
  info: DaemonInfo
  pid: number | null
}

export interface TakeoverDeps {
  fetch: typeof fetch
  kill: (pid: number, signal: 'SIGTERM') => void
  sleep: (ms: number) => Promise<void>
  /** Has the process left (gone, or a zombie that holds no lock)? Closing its port is not enough: it may still hold the data dir. */
  exited: (pid: number) => Promise<boolean>
  ownPid: number
}

export type TakeoverResult = 'stopped' | 'busy' | 'failed'

const EXIT_WAIT_MS = 8_000
const EXIT_POLL_MS = 100

async function getJson(info: DaemonInfo, f: typeof fetch, path: string): Promise<unknown | null> {
  const res = await f(`${info.baseUrl}${path}`, { headers: { Authorization: `Bearer ${info.token}` } })
  if (res.status === 503 || res.status === 404) return null // e.g. no print environment
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

/**
 * Is anything running that stopping the daemon would cut off: a line job or the slicer installation?
 * When it cannot find out, the answer is "yes": an unknown state is never treated as idle.
 */
export async function daemonBusy(info: DaemonInfo, f: typeof fetch): Promise<boolean> {
  try {
    const listed = (await getJson(info, f, '/v1/projects')) as { projects?: { run_ids?: string[] }[] } | null
    const ids = (listed?.projects ?? []).flatMap((p) => p.run_ids ?? [])
    const runs = await Promise.all(
      ids.map(
        (id) => getJson(info, f, `/v1/runs/${encodeURIComponent(id)}`) as Promise<{ status?: string } | null>
      )
    )
    if (runs.some((r) => r?.status === 'running')) return true
    const print = (await getJson(info, f, '/v1/print/status')) as { update_job?: { state?: string } } | null
    return print?.update_job?.state === 'running'
  } catch {
    return true
  }
}

/** The daemon's own `decision_key` mode; `null` when it does not say (an older daemon) or is unreachable. */
export async function readKeyMode(
  info: DaemonInfo,
  f: typeof fetch
): Promise<'optional' | 'required' | null> {
  try {
    const mode = ((await getJson(info, f, '/v1/settings')) as { decision_key?: unknown } | null)?.decision_key
    return mode === 'optional' || mode === 'required' ? mode : null
  } catch {
    return null
  }
}

async function gone(info: DaemonInfo, deps: TakeoverDeps): Promise<boolean> {
  try {
    await deps.fetch(`${info.baseUrl}/v1/health`, { headers: { Authorization: `Bearer ${info.token}` } })
    return false
  } catch {
    return true
  }
}

/**
 * Replaces a daemon the app did not start (so it holds no key for it): politely (SIGTERM, which the daemon handles
 * and which leaves its runs on disk) and only when nothing is running, unless `force` (the user's own click).
 * Never SIGKILL: a daemon that does not leave is reported as `failed` and the user keeps working with it.
 */
export async function takeOver(
  foreign: ForeignDaemon,
  deps: TakeoverDeps,
  opts: { force?: boolean } = {}
): Promise<TakeoverResult> {
  const { pid } = foreign
  if (pid === null || !Number.isInteger(pid) || pid <= 1 || pid === deps.ownPid) return 'failed'
  if (!opts.force && (await daemonBusy(foreign.info, deps.fetch))) return 'busy'
  try {
    deps.kill(pid, 'SIGTERM')
  } catch {
    return 'failed'
  }
  for (let waited = 0; waited <= EXIT_WAIT_MS; waited += EXIT_POLL_MS) {
    if ((await gone(foreign.info, deps)) && (await deps.exited(pid))) return 'stopped'
    await deps.sleep(EXIT_POLL_MS)
  }
  return 'failed'
}

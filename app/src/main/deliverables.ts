import { lstat, realpath } from 'node:fs/promises'
import { homedir } from 'node:os'
import { join, sep } from 'node:path'

/**
 * Resolves "which file may the user reveal / save" for the two deliverable bridge functions.
 *
 * The renderer names a file by run id and artifact id only, never by path. The main process then
 *  1. asks the daemon (it holds the token) which project the run belongs to and for the run's `delivery.json`,
 *  2. finds the file entry of that artifact id in it,
 *  3. accepts only a plain file name, and only a regular file directly inside
 *     `<dataDir>/projects/<project>/runs/<run>/deliverables/` (no links, nothing that resolves outside of it).
 * Anything else is refused with a Turkish message. No path from outside this module is ever used.
 */

export interface DaemonAccess {
  baseUrl: string
  token: string
}

export type Resolved = { ok: true; path: string; name: string } | { ok: false; message: string }

/** Ids the daemon hands out (`r_<hex>`, `a_<hex>`, ...). Strict, so an id can never act as a path. */
const ID = /^[A-Za-z0-9_-]{1,80}$/
/** A bare file name: no separator, no leading dot, no spaces tricks. */
const FILE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$/
const MAX_JSON_BYTES = 1024 * 1024

const refuse = (message: string): Resolved => ({ ok: false, message })

/** The data directory the daemon runs on: `CADAI_DATA_DIR`, else the daemon's own platform default. */
export function dataDirFor(env: NodeJS.ProcessEnv, platform: NodeJS.Platform = process.platform): string {
  if (env.CADAI_DATA_DIR) return env.CADAI_DATA_DIR
  if (platform === 'darwin') return join(homedir(), 'Library', 'Application Support', 'cadai-maker')
  if (platform === 'win32') return join(env.APPDATA ?? join(homedir(), 'AppData', 'Roaming'), 'cadai-maker')
  return join(env.XDG_DATA_HOME ?? join(homedir(), '.local', 'share'), 'cadai-maker')
}

async function daemonGet(daemon: DaemonAccess, path: string, doFetch: typeof fetch): Promise<Response> {
  const res = await doFetch(`${daemon.baseUrl}${path}`, {
    headers: { Authorization: `Bearer ${daemon.token}` }
  })
  if (!res.ok) throw new Error(`daemon ${res.status}`)
  return res
}

async function daemonJson(daemon: DaemonAccess, path: string, doFetch: typeof fetch): Promise<unknown> {
  const res = await daemonGet(daemon, path, doFetch)
  const text = await res.text()
  if (text.length > MAX_JSON_BYTES) throw new Error('document too large')
  return JSON.parse(text) as unknown
}

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v)

export async function resolveDeliverable(args: {
  dataDir: string
  daemon: DaemonAccess
  runId: unknown
  artifactId: unknown
  fetch?: typeof fetch
}): Promise<Resolved> {
  const { dataDir, daemon, runId, artifactId } = args
  const doFetch = args.fetch ?? fetch
  if (typeof runId !== 'string' || !ID.test(runId) || typeof artifactId !== 'string' || !ID.test(artifactId))
    return refuse('Geçersiz dosya isteği.')

  let projectId: unknown
  let name: string
  try {
    const run = await daemonJson(daemon, `/v1/runs/${runId}`, doFetch)
    projectId = isRecord(run) ? run.project_id : null
    const list = await daemonJson(daemon, `/v1/runs/${runId}/artifacts?station=deliver&kind=report`, doFetch)
    const reports = isRecord(list) && Array.isArray(list.artifacts) ? list.artifacts : []
    const delivery = reports
      .filter((a) => isRecord(a) && isRecord(a.meta) && a.meta.role === 'delivery')
      .at(-1)
    if (!isRecord(delivery) || typeof delivery.id !== 'string' || !ID.test(delivery.id))
      return refuse('Bu çalıştırmanın teslim raporu bulunamadı.')
    const doc = await daemonJson(daemon, `/v1/runs/${runId}/artifacts/${delivery.id}/content`, doFetch)
    const files = isRecord(doc) && Array.isArray(doc.files) ? doc.files : []
    const entry = files.find((f) => isRecord(f) && f.artifact === artifactId)
    if (!isRecord(entry)) return refuse('Bu dosya teslim listesinde yok.')
    if (typeof entry.name !== 'string' || !FILE_NAME.test(entry.name) || entry.name.includes('..'))
      return refuse('Teslim listesindeki dosya adı güvenli değil.')
    if (entry.path !== `deliverables/${entry.name}`)
      return refuse('Teslim listesindeki dosya yolu beklenen konumda değil.')
    name = entry.name
  } catch {
    return refuse("Daemon'dan teslim bilgisi alınamadı.")
  }
  if (typeof projectId !== 'string' || !ID.test(projectId)) return refuse('Çalıştırmanın projesi okunamadı.')

  const dir = join(dataDir, 'projects', projectId, 'runs', runId, 'deliverables')
  const file = join(dir, name)
  try {
    const dirStat = await lstat(dir)
    if (!dirStat.isDirectory()) return refuse('Teslim klasörü beklenen türde değil.')
    const fileStat = await lstat(file)
    if (!fileStat.isFile()) return refuse('Teslim dosyası düzenli bir dosya değil.')
    // Belt and braces: the real location must still be inside the real deliverables folder.
    const realDir = await realpath(dir)
    const realFile = await realpath(file)
    if (realFile !== join(realDir, name) || !realFile.startsWith(realDir + sep))
      return refuse('Teslim dosyası klasörün dışına çıkıyor.')
  } catch {
    return refuse('Teslim dosyası bulunamadı. Silinmiş ya da taşınmış olabilir.')
  }
  return { ok: true, path: file, name }
}

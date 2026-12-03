import type { DecideRequest, DecideResult } from '../../shared/bridge'
import { isDecisionRoute } from '../../shared/decisionRoutes'
import { ApiError, errorFromResponse, networkError } from './errors'
import type {
  Accepted,
  AllowedFolders,
  Artifact,
  ClientInfo,
  DaemonSettings,
  Health,
  InputBody,
  PrintStatus,
  ProfileList,
  ProfileResolve,
  Project,
  Run,
  RunSummary,
  SetupBody,
  SetupResponse,
  StationId
} from './types'

export interface ClientOptions {
  baseUrl: string
  /** Kept in memory only. Sent as a Bearer header, never in a URL. */
  token: string
  fetch?: typeof fetch
  /**
   * Sends the user's decisions (answers, waive, settings, print setup, dropped files...) through the main process,
   * which adds the decision key the renderer never sees. Without it (tests, a browser) they go out by `fetch`.
   */
  decide?: (request: DecideRequest) => Promise<DecideResult>
}

export interface ArtifactQuery {
  kind?: Artifact['kind']
  station?: StationId
  current?: boolean
}

export interface ApiClient {
  health(signal?: AbortSignal): Promise<Health>
  listProjects(): Promise<Project[]>
  listClients(): Promise<ClientInfo[]>
  createProject(name: string): Promise<Project>
  getProject(projectId: string): Promise<Project>
  createRun(projectId: string): Promise<Run>
  getRun(runId: string): Promise<Run>
  getSummary(runId: string): Promise<RunSummary>
  addInput(runId: string, body: InputBody): Promise<{ input_id: string }>
  advance(runId: string): Promise<Accepted>
  retry(runId: string, station: StationId | null): Promise<Accepted>
  rerun(runId: string, station: StationId): Promise<Accepted>
  answer(runId: string, answers: Record<string, string>): Promise<Accepted>
  /** Records the user's acceptance of blocking, waivable checks. Does not advance: call `advance` next. */
  waive(runId: string, station: StationId, checkIds: string[], reason: string): Promise<Run>
  cancel(runId: string): Promise<Run>
  listArtifacts(runId: string, query?: ArtifactQuery): Promise<Artifact[]>
  artifactContent(runId: string, artifactId: string): Promise<ArrayBuffer>

  // ---- printing (phase 3). Without a print environment the daemon answers 503/404: callers treat that as "not here".
  printStatus(check?: boolean): Promise<PrintStatus>
  /** Starts download + checksum + trial slice + activation on a worker (202). Follow it in `printStatus`. */
  startSlicerUpdate(): Promise<void>
  listProfiles(query: ProfileQuery): Promise<ProfileList>
  resolveProfiles(refs: ResolveQuery): Promise<ProfileResolve>
  getPrintSetup(): Promise<SetupResponse>
  putPrintSetup(body: SetupBody): Promise<SetupResponse>
  getRunOptions(runId: string): Promise<{ print: boolean }>
  putRunOptions(runId: string, print: boolean): Promise<{ print: boolean }>
  getSettings(): Promise<DaemonSettings>
  putSettings(settings: DaemonSettings): Promise<DaemonSettings>
  getAllowedFolders(): Promise<AllowedFolders>
  /** Replaces the user's extra folders; the daemon refuses unsafe ones (400 with its reason). */
  putAllowedFolders(folders: string[]): Promise<AllowedFolders>
}

export interface ProfileQuery {
  kind: 'machine' | 'filament' | 'process'
  q?: string
  vendor?: string
  /** `vendor/name`: only filament/process profiles that fit this machine. */
  machine?: string
  process?: string
  limit?: number
}

export interface ResolveQuery {
  machine?: string
  filament?: string
  process?: string
  bed_type?: string
}

export function createClient(options: ClientOptions): ApiClient {
  const doFetch = options.fetch ?? ((...args: Parameters<typeof fetch>) => fetch(...args))
  const base = options.baseUrl.replace(/\/+$/, '')

  async function raw(path: string, init: RequestInit = {}): Promise<Response> {
    const headers = new Headers(init.headers)
    headers.set('Authorization', `Bearer ${options.token}`)
    if (init.body !== undefined) headers.set('Content-Type', 'application/json')
    let res: Response
    try {
      res = await doFetch(`${base}${path}`, { ...init, headers })
    } catch (cause) {
      if (cause instanceof DOMException && cause.name === 'AbortError') throw cause
      throw networkError(cause)
    }
    if (!res.ok) throw await errorFromResponse(res)
    return res
  }

  async function json<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await raw(path, init)
    try {
      return (await res.json()) as T
    } catch {
      throw new ApiError(res.status, 'unexpected_response', 'Daemon geçersiz JSON döndürdü.')
    }
  }

  /** A user decision through the main process (it adds the decision key). */
  async function viaMain<T>(request: DecideRequest): Promise<T> {
    let result: DecideResult
    try {
      result = await options.decide!(request)
    } catch (cause) {
      throw networkError(cause)
    }
    if (result.status === 0) {
      const err = (JSON.parse(result.body || '{}') as { error?: { message?: unknown } }).error
      throw new ApiError(
        0,
        'network',
        typeof err?.message === 'string' ? err.message : "Daemon'a ulaşılamadı."
      )
    }
    const res = new Response(result.body, { status: result.status })
    if (!res.ok) throw await errorFromResponse(res)
    try {
      return (await res.json()) as T
    } catch {
      throw new ApiError(res.status, 'unexpected_response', 'Daemon geçersiz JSON döndürdü.')
    }
  }
  const send = <T>(method: 'POST' | 'PUT', path: string, body?: unknown): Promise<T> =>
    options.decide && isDecisionRoute(method, path)
      ? viaMain<T>({ method, path, ...(body === undefined ? {} : { body }) })
      : json<T>(path, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) })
  const put = <T>(path: string, body: unknown): Promise<T> => send<T>('PUT', path, body)
  const post = <T>(path: string, body?: unknown): Promise<T> => send<T>('POST', path, body)
  const enc = encodeURIComponent

  return {
    health: (signal) => json<Health>('/v1/health', signal ? { signal } : undefined),
    listProjects: async () => (await json<{ projects: Project[] }>('/v1/projects')).projects,
    listClients: async () => (await json<{ clients: ClientInfo[] }>('/v1/clients')).clients,
    createProject: (name) => post<Project>('/v1/projects', { name }),
    getProject: (id) => json<Project>(`/v1/projects/${enc(id)}`),
    createRun: (projectId) => post<Run>(`/v1/projects/${enc(projectId)}/runs`),
    getRun: (id) => json<Run>(`/v1/runs/${enc(id)}`),
    getSummary: (id) => json<RunSummary>(`/v1/runs/${enc(id)}/summary`),
    addInput: (id, body) => post<{ input_id: string }>(`/v1/runs/${enc(id)}/inputs`, body),
    advance: (id) => post<Accepted>(`/v1/runs/${enc(id)}/advance`),
    retry: (id, station) => post<Accepted>(`/v1/runs/${enc(id)}/retry`, { station }),
    rerun: (id, station) => post<Accepted>(`/v1/runs/${enc(id)}/rerun`, { station }),
    answer: (id, answers) => post<Accepted>(`/v1/runs/${enc(id)}/answers`, { answers }),
    waive: (id, station, check_ids, reason) =>
      post<Run>(`/v1/runs/${enc(id)}/waive`, { station, check_ids, reason }),
    cancel: (id) => post<Run>(`/v1/runs/${enc(id)}/cancel`),
    listArtifacts: async (id, query = {}) => {
      const params = new URLSearchParams()
      if (query.kind) params.set('kind', query.kind)
      if (query.station) params.set('station', query.station)
      if (query.current) params.set('current', 'true')
      const qs = params.toString()
      const path = `/v1/runs/${enc(id)}/artifacts${qs ? `?${qs}` : ''}`
      return (await json<{ artifacts: Artifact[] }>(path)).artifacts
    },
    artifactContent: async (id, aid) =>
      (await raw(`/v1/runs/${enc(id)}/artifacts/${enc(aid)}/content`)).arrayBuffer(),
    printStatus: (check = false) => json<PrintStatus>(`/v1/print/status${check ? '?check=true' : ''}`),
    startSlicerUpdate: async () => {
      await post('/v1/print/slicer/update')
    },
    listProfiles: (q) => {
      const params = new URLSearchParams({ kind: q.kind })
      for (const key of ['q', 'vendor', 'machine', 'process'] as const) {
        const v = q[key]
        if (v) params.set(key, v)
      }
      if (q.limit) params.set('limit', String(q.limit))
      return json<ProfileList>(`/v1/print/profiles?${params}`)
    },
    resolveProfiles: (refs) => {
      const params = new URLSearchParams()
      for (const [k, v] of Object.entries(refs)) if (v) params.set(k, v)
      return json<ProfileResolve>(`/v1/print/profiles/resolve?${params}`)
    },
    getPrintSetup: () => json<SetupResponse>('/v1/print/setup'),
    putPrintSetup: (body) => put<SetupResponse>('/v1/print/setup', body),
    getRunOptions: (id) => json<{ print: boolean }>(`/v1/runs/${enc(id)}/options`),
    putRunOptions: (id, print) => put<{ print: boolean }>(`/v1/runs/${enc(id)}/options`, { print }),
    getSettings: () => json<DaemonSettings>('/v1/settings'),
    putSettings: (settings) => put<DaemonSettings>('/v1/settings', settings),
    getAllowedFolders: () => json<AllowedFolders>('/v1/settings/allowed-folders'),
    putAllowedFolders: (folders) => put<AllowedFolders>('/v1/settings/allowed-folders', { folders })
  }
}

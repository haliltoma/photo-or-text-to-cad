import type { CadaiBridge, DaemonState } from '../../shared/bridge'
import {
  ApiError,
  type AllowedFolders,
  type ApiClient,
  type InputBody,
  type Project,
  type RunEvent,
  type RunStream,
  type StationId,
  createClient,
  streamRunEvents
} from '../api'
import { AGENT_TEXT } from './agentText'
import { NO_AGENT, presenceFrom } from './agentPresence'
import { type AppAction, type AppState, appReducer, initialAppState } from './appState'
import { WORK_KIND_TEXT } from './labels'
import { PrintService } from './printService'
import { blocking as selectBlocking } from './selectors'

export interface ControllerDeps {
  bridge: Pick<CadaiBridge, 'getDaemon' | 'restartDaemon' | 'onDaemonState'> &
    Partial<
      Pick<
        CadaiBridge,
        'revealDeliverable' | 'saveDeliverableAs' | 'decide' | 'takeOverDaemon' | 'pickFolder'
      >
    >
  createClient?: typeof createClient
  streamRunEvents?: typeof streamRunEvents
  /** Health poll period while not yet connected / once connected. */
  healthIntervalMs?: { waiting: number; connected: number }
  /** Where the last viewed project/run is remembered (default: `localStorage`, when it works). */
  storage?: Pick<Storage, 'getItem' | 'setItem'> | null
  /** `false`: the slicer is neither installed nor updated by itself (`?slicer=off`, CADAI_SLICER_AUTO=off). */
  slicerAuto?: boolean
}

/** Outcome of "Hattı başlat": which inputs the daemon took, which it refused (with its own words). */
export interface StartResult {
  started: boolean
  posted: InputBody[]
  rejected: { input: InputBody; message: string }[]
}

/** A `submission_added` event older than this is replayed history (reconnect), not news. */
const FRESH_SUBMISSION_MS = 15_000

const LAST_VIEW_KEY = 'cadai.lastView'

function defaultStorage(): Pick<Storage, 'getItem' | 'setItem'> | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

/** Events that change what the snapshot (`GET /runs/{id}`) holds beyond the event payloads. */
const DETAIL_TRIGGERS = new Set(['run_status', 'station_finished', 'run_invalidated', 'run_created'])
const DETAIL_DEBOUNCE_MS = 30

/**
 * Side effects of the app: talks to the daemon, feeds the pure reducers. The token lives only
 * in the closure of the API client created here; it is never stored, logged or put in a URL.
 */
export class AppController {
  private state: AppState = initialAppState
  private listeners = new Set<() => void>()
  private client: ApiClient | null = null
  private baseUrl = ''
  private token = ''
  private stream: RunStream | null = null
  private streamRunId: string | null = null
  private disposed = false
  private healthTimer: ReturnType<typeof setTimeout> | undefined
  private detailTimer: ReturnType<typeof setTimeout> | undefined
  private detailBusy = false
  private noticeSeq = 0
  private textCache = new Map<string, Promise<string>>()
  private unsubscribeBridge: (() => void) | null = null
  /** Bumped on every daemon (re)start so late responses of an old daemon are ignored. */
  private generation = 0
  /** Runs the daemon had when we last looked: a run missing here was started by someone else. */
  private knownRuns = new Set<string>()
  private knownSeeded = false
  /** Our own project/run creations in flight; a sync that overlaps one cannot tell who made a run. */
  private creating = 0
  private creations = 0

  /** Slicer set-up, default printer and the "yalnızca model" option (its own small store). */
  readonly print: PrintService

  constructor(private readonly deps: ControllerDeps) {
    this.print = new PrintService({
      client: () => this.client,
      generation: () => this.generation,
      inform: (text) => this.inform(text),
      notify: (text) => this.notify(text),
      autoAllowed: deps.slicerAuto !== false,
      ...(deps.storage !== undefined ? { storage: deps.storage } : {})
    })
  }

  // ------------------------------------------------------------ store

  getState = (): AppState => this.state

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  dispatch(action: AppAction): void {
    const next = appReducer(this.state, action)
    if (next === this.state) return
    this.state = next
    for (const l of this.listeners) l()
  }

  // ------------------------------------------------------------ lifecycle

  start(): void {
    this.unsubscribeBridge = this.deps.bridge.onDaemonState((s) => this.onDaemon(s))
    void this.deps.bridge.getDaemon().then((s) => this.onDaemon(s))
  }

  dispose(): void {
    this.disposed = true
    this.unsubscribeBridge?.()
    this.print.stop()
    this.stopStream()
    clearTimeout(this.healthTimer)
    clearTimeout(this.detailTimer)
  }

  async restartDaemon(): Promise<void> {
    this.onDaemon({ status: 'starting' })
    this.onDaemon(await this.deps.bridge.restartDaemon())
  }

  /** The folders the AI may name input files from (Ayarlar). */
  readonly folders = {
    load: async (): Promise<AllowedFolders | null> => {
      try {
        return (await this.client?.getAllowedFolders()) ?? null
      } catch {
        return null // an older daemon has no such endpoint
      }
    },
    save: async (
      folders: string[]
    ): Promise<{ ok: true; data: AllowedFolders } | { ok: false; message: string }> => {
      if (!this.client) return { ok: false, message: 'Arka plan hizmetine bağlı değil.' }
      try {
        return { ok: true, data: await this.client.putAllowedFolders(folders) }
      } catch (err) {
        return { ok: false, message: err instanceof ApiError ? err.display : 'Klasörler kaydedilemedi.' }
      }
    }
  }

  /** "Şimdi yeniden başlat": the main process replaces the daemon an AI client started with one of its own. */
  async takeOverDaemon(): Promise<void> {
    const take = this.deps.bridge.takeOverDaemon
    if (!take) return
    this.onDaemon({ status: 'starting' })
    this.onDaemon(await take())
  }

  private onDaemon(daemon: DaemonState): void {
    if (this.disposed) return
    this.generation += 1
    clearTimeout(this.healthTimer)
    this.print.stop()
    this.stopStream()
    this.knownSeeded = false
    this.dispatch({ type: 'agent', presence: NO_AGENT })
    if (daemon.status === 'up') {
      this.baseUrl = daemon.info.baseUrl
      this.token = daemon.info.token
      const decide = this.deps.bridge.decide
      this.client = (this.deps.createClient ?? createClient)({
        baseUrl: this.baseUrl,
        token: this.token,
        ...(decide ? { decide } : {})
      })
      this.dispatch({
        type: 'connection',
        action: {
          type: 'daemon',
          state: 'up',
          ...(daemon.keyless ? { keyless: daemon.keyless.mode } : {})
        }
      })
      void this.pollHealth(this.generation, true)
    } else {
      this.client = null
      this.dispatch({
        type: 'connection',
        action:
          daemon.status === 'down'
            ? { type: 'daemon', state: 'down', message: daemon.message }
            : { type: 'daemon', state: 'starting' }
      })
    }
  }

  // ------------------------------------------------------------ health

  private async pollHealth(generation: number, first: boolean): Promise<void> {
    const client = this.client
    if (!client || generation !== this.generation || this.disposed) return
    let wasReady = this.state.connection.health === 'ok'
    try {
      const health = await client.health()
      if (generation !== this.generation) return
      this.dispatch({
        type: 'connection',
        action: { type: 'health', result: health.ready ? 'ok' : 'preparing' }
      })
      if (health.ready && (first || !wasReady)) {
        wasReady = true
        await this.onReady(generation)
      } else if (health.ready) {
        await this.syncWorkspace(generation)
      }
    } catch {
      if (generation !== this.generation) return
      this.dispatch({ type: 'connection', action: { type: 'health', result: 'failed' } })
    }
    const { waiting, connected } = this.deps.healthIntervalMs ?? { waiting: 400, connected: 2000 }
    const delay = this.state.connection.health === 'ok' ? connected : waiting
    this.healthTimer = setTimeout(() => void this.pollHealth(generation, false), delay)
  }

  /** The daemon is ready: load projects and (re)attach to the current, the last viewed or the latest run. */
  private async onReady(generation: number): Promise<void> {
    const client = this.client
    if (!client) return
    try {
      const projects = await client.listProjects()
      if (generation !== this.generation) return
      this.dispatch({ type: 'projects', projects })
      this.seedKnownRuns(projects)
      void this.syncClients(generation)
      this.print.start()
      // A daemon that lost our project (fresh data dir) must not leave a dangling selection.
      if (this.state.projectId && !projects.some((p) => p.id === this.state.projectId)) {
        this.dispatch({ type: 'select', projectId: null, runId: null })
      }
      const current = this.state.run
      if (current && this.state.projectId) {
        this.attach(current.runId, current.lastSeq) // reconnect after a daemon restart
        return
      }
      const last = this.readLastView()
      const lastProject = last && projects.find((p) => p.id === last.projectId)
      if (lastProject && last && lastProject.run_ids.includes(last.runId)) {
        this.openRun(lastProject.id, last.runId)
      } else if (lastProject) {
        await this.selectProject(lastProject.id) // its run is gone: the project's latest one
      } else if (projects.length > 0) {
        await this.selectProject(projects[projects.length - 1]!.id)
      }
    } catch (err) {
      this.report(err)
    }
  }

  // ------------------------------------------------------------ workspace (other clients)

  private seedKnownRuns(projects: readonly Project[]): void {
    this.knownRuns = new Set(projects.flatMap((p) => p.run_ids))
    this.knownSeeded = true
  }

  private async syncClients(generation: number): Promise<void> {
    const client = this.client
    if (!client) return
    try {
      const clients = await client.listClients()
      if (generation === this.generation) {
        this.dispatch({ type: 'agent', presence: presenceFrom(clients) })
      }
    } catch {
      if (generation === this.generation) this.dispatch({ type: 'agent', presence: NO_AGENT })
    }
  }

  /**
   * Polled with the health check: refreshes the project list and the MCP badge, and notices
   * runs that another client (an AI client through MCP) created. With nothing open the new run is
   * opened; otherwise the user is only offered it. The daemon has no all-runs event stream, so
   * this is deliberately the small solution (one cheap GET per poll, API.md unchanged).
   */
  private async syncWorkspace(generation: number): Promise<void> {
    const client = this.client
    if (!client) return
    const creationsBefore = this.creations
    void this.syncClients(generation)
    try {
      const projects = await client.listProjects()
      if (generation !== this.generation) return
      this.dispatch({ type: 'projects', projects })
      // A creation of ours that overlapped this poll could show up as "someone else's": skip it.
      if (!this.knownSeeded || this.creating > 0 || this.creations !== creationsBefore) {
        if (!this.knownSeeded) this.seedKnownRuns(projects)
        return
      }
      let fresh: { project: Project; runId: string } | null = null
      for (const project of projects) {
        for (const runId of project.run_ids) {
          if (!this.knownRuns.has(runId)) fresh = { project, runId }
          this.knownRuns.add(runId)
        }
      }
      if (!fresh) return
      if (!this.state.run) {
        this.openRun(fresh.project.id, fresh.runId)
      } else if (this.state.run.runId !== fresh.runId) {
        this.dispatch({
          type: 'agent-run',
          agentRun: { projectId: fresh.project.id, runId: fresh.runId, projectName: fresh.project.name }
        })
      }
    } catch {
      // The health poll reports a dead daemon; a failed list is simply tried again next time.
    }
  }

  /** Opens the run the AI client started (the banner's "aç"). */
  openAgentRun(): void {
    const offer = this.state.agentRun
    if (!offer) return
    this.openRun(offer.projectId, offer.runId)
  }

  dismissAgentRun(): void {
    this.dispatch({ type: 'agent-run', agentRun: null })
  }

  private readLastView(): { projectId: string; runId: string } | null {
    try {
      const raw = (this.deps.storage === undefined ? defaultStorage() : this.deps.storage)?.getItem(
        LAST_VIEW_KEY
      )
      const v: unknown = raw ? JSON.parse(raw) : null
      if (typeof v === 'object' && v !== null) {
        const { projectId, runId } = v as { projectId?: unknown; runId?: unknown }
        if (typeof projectId === 'string' && typeof runId === 'string') return { projectId, runId }
      }
    } catch {
      /* unreadable: behave as if nothing was remembered */
    }
    return null
  }

  private writeLastView(projectId: string, runId: string): void {
    try {
      const storage = this.deps.storage === undefined ? defaultStorage() : this.deps.storage
      storage?.setItem(LAST_VIEW_KEY, JSON.stringify({ projectId, runId }))
    } catch {
      /* private mode or blocked storage: the view is simply not remembered */
    }
  }

  /** Makes a run the current one: stream, selection and the "last viewed" memory. */
  private openRun(projectId: string, runId: string): void {
    this.stopStream()
    this.dispatch({ type: 'select', projectId, runId })
    this.attach(runId, 0)
    this.writeLastView(projectId, runId)
  }

  // ------------------------------------------------------------ run stream

  private stopStream(): void {
    this.stream?.close()
    this.stream = null
    this.streamRunId = null
  }

  private attach(runId: string, afterSeq: number): void {
    const generation = this.generation
    if (!this.client) return
    if (this.stream && this.streamRunId === runId) return
    this.stopStream()
    this.streamRunId = runId
    this.stream = (this.deps.streamRunEvents ?? streamRunEvents)({
      baseUrl: this.baseUrl,
      token: this.token,
      runId,
      afterSeq,
      onEvent: (event) => this.onEvent(generation, event),
      onStatus: (status) => {
        if (generation !== this.generation) return
        const state = status === 'open' ? 'open' : status === 'reconnecting' ? 'reconnecting' : 'none'
        this.dispatch({ type: 'connection', action: { type: 'stream', state } })
        if (status === 'open') this.scheduleDetail()
      },
      onFatal: (err) => this.report(err)
    })
  }

  private onEvent(generation: number, event: RunEvent): void {
    if (generation !== this.generation) return
    this.dispatch({ type: 'run', runId: event.run_id, action: { type: 'event', event } })
    if (event.type === 'submission_added') this.announceSubmission(event)
    if (DETAIL_TRIGGERS.has(event.type)) this.scheduleDetail()
  }

  /** "AI submitted": a short note for a live submission; replayed history stays quiet. */
  private announceSubmission(event: RunEvent): void {
    const run = this.state.run
    if (!run || run.runId !== event.run_id) return
    if (Date.now() - Date.parse(event.at) > FRESH_SUBMISSION_MS) return
    const sent = run.submissions[run.submissions.length - 1]
    const kind = sent?.kind ?? selectBlocking(run)?.work.find((w) => w.id === sent?.workId)?.kind ?? null
    this.noticeSeq += 1
    this.dispatch({
      type: 'notice',
      notice: {
        id: this.noticeSeq,
        kind: 'info',
        text: AGENT_TEXT.submitted(kind ? WORK_KIND_TEXT[kind] : null)
      }
    })
  }

  private scheduleDetail(): void {
    clearTimeout(this.detailTimer)
    this.detailTimer = setTimeout(() => void this.refreshDetail(), DETAIL_DEBOUNCE_MS)
  }

  /** Fetches the full run for gate checks/questions; stale answers (older revision) are dropped by the reducer. */
  private async refreshDetail(): Promise<void> {
    const client = this.client
    const run = this.state.run
    if (!client || !run || this.detailBusy || this.disposed) return
    this.detailBusy = true
    const generation = this.generation
    try {
      // The summary is optional garnish (newer daemons count gate attempts there); its failure never hides the run.
      const [snapshot, summary] = await Promise.all([
        client.getRun(run.runId),
        client.getSummary(run.runId).catch(() => null)
      ])
      if (generation !== this.generation) return
      this.dispatch({ type: 'run-snapshot', run: snapshot })
      if (summary) this.dispatch({ type: 'run', runId: run.runId, action: { type: 'summary', summary } })
      const now = this.state.run
      if (now && now.runId === snapshot.id && snapshot.revision < now.revision) this.scheduleDetail()
    } catch (err) {
      if (!(err instanceof ApiError && err.code === 'network')) this.report(err)
    } finally {
      this.detailBusy = false
    }
  }

  // ------------------------------------------------------------ projects and runs

  async selectProject(projectId: string): Promise<void> {
    await this.creation(async (client) => {
      const project = await client.getProject(projectId)
      let runId = project.run_ids[project.run_ids.length - 1]
      if (!runId) {
        runId = (await client.createRun(projectId)).id
        this.knownRuns.add(runId)
      }
      this.openRun(projectId, runId)
    })
  }

  async createProject(name: string): Promise<void> {
    await this.creation(async (client) => {
      const project = await client.createProject(name.trim())
      this.dispatch({ type: 'project-added', project })
      const run = await client.createRun(project.id)
      this.knownRuns.add(run.id)
      this.openRun(project.id, run.id)
    })
  }

  async newRun(): Promise<void> {
    const projectId = this.state.projectId
    if (!projectId) return
    await this.creation(async (client) => {
      const run = await client.createRun(projectId)
      this.knownRuns.add(run.id)
      this.openRun(projectId, run.id)
    })
  }

  /** `act` for calls that create projects/runs: marks the span so the workspace poll ignores it. */
  private async creation(fn: (client: ApiClient) => Promise<unknown>): Promise<boolean> {
    this.creating += 1
    try {
      return await this.act(fn)
    } finally {
      this.creating -= 1
      this.creations += 1
    }
  }

  // ------------------------------------------------------------ line actions

  /**
   * Adds the inputs, then starts the line. A file the daemon refuses (400: extension, size, forbidden
   * folder) does not start the line: it is reported back with the daemon's message and hint so the
   * user can drop it and start again; inputs already taken are listed in `posted` and must not be re-sent.
   */
  async startRun(inputs: readonly InputBody[]): Promise<StartResult> {
    const runId = this.state.run?.runId
    const result: StartResult = { started: false, posted: [], rejected: [] }
    const client = this.client
    if (!runId || !client) {
      this.report(new Error("Daemon'a bağlı değil."))
      return result
    }
    try {
      for (const input of inputs) {
        try {
          await client.addInput(runId, input)
          result.posted.push(input)
        } catch (err) {
          if (err instanceof ApiError && err.code === 'invalid_request') {
            result.rejected.push({ input, message: err.display })
          } else throw err
        }
      }
      if (result.rejected.length === 0) {
        await client.advance(runId)
        result.started = true
      }
    } catch (err) {
      this.report(err)
    }
    return result
  }

  /** Asks the line to continue (a waiting station looks again at what it was waiting for). */
  advance(): Promise<boolean> {
    return this.runAction((client, runId) => client.advance(runId))
  }

  retry(): Promise<boolean> {
    return this.runAction((client, runId) => client.retry(runId, null))
  }

  rerun(station: StationId): Promise<boolean> {
    return this.runAction((client, runId) => client.rerun(runId, station))
  }

  answer(answers: Record<string, string>): Promise<boolean> {
    return this.runAction((client, runId) => client.answer(runId, answers))
  }

  /** Accepts the blocking checks of a halted station (with the user's reason), then resumes the line. */
  waive(station: StationId, checkIds: string[], reason: string): Promise<boolean> {
    return this.runAction(async (client, runId) => {
      await client.waive(runId, station, checkIds, reason)
      await client.advance(runId)
    })
  }

  cancel(): Promise<boolean> {
    return this.runAction((client, runId) => client.cancel(runId))
  }

  /** Downloads a run artifact (used for the GLB). Throws ApiError. */
  async artifactContent(artifactId: string): Promise<ArrayBuffer> {
    const runId = this.state.run?.runId
    if (!this.client || !runId) throw new Error('no run')
    return this.client.artifactContent(runId, artifactId)
  }

  /** Text of an artifact (JSON documents, reports). Artifacts never change, so a read is kept for the session. */
  artifactText(artifactId: string): Promise<string> {
    const runId = this.state.run?.runId
    const client = this.client
    if (!client || !runId) return Promise.reject(new Error('no run'))
    const key = `${runId}/${artifactId}`
    let hit = this.textCache.get(key)
    if (!hit) {
      hit = client.artifactContent(runId, artifactId).then((buf) => new TextDecoder('utf-8').decode(buf))
      hit.catch(() => this.textCache.delete(key)) // a failed read is retried next time
      this.textCache.set(key, hit)
      if (this.textCache.size > 64) this.textCache.delete(this.textCache.keys().next().value!)
    }
    return hit
  }

  /** Reveals a delivered file in the system file manager. The renderer names it by artifact id only. */
  async revealDeliverable(artifactId: string): Promise<void> {
    await this.deliverableAction('revealDeliverable', artifactId)
  }

  /** "Farklı kaydet…": the main process opens the dialog and copies the file. */
  async saveDeliverableAs(artifactId: string): Promise<void> {
    await this.deliverableAction('saveDeliverableAs', artifactId)
  }

  private async deliverableAction(
    fn: 'revealDeliverable' | 'saveDeliverableAs',
    artifactId: string
  ): Promise<void> {
    const runId = this.state.run?.runId
    const call = this.deps.bridge[fn]
    if (!runId || !call) {
      this.report(new Error('Bu işlem bu ortamda kullanılamıyor.'))
      return
    }
    try {
      const result = await call(runId, artifactId)
      if (!result.ok && !result.cancelled) this.report(new Error(result.message))
      else if (result.ok && fn === 'saveDeliverableAs') {
        this.noticeSeq += 1
        this.dispatch({
          type: 'notice',
          notice: { id: this.noticeSeq, kind: 'info', text: 'Dosya kaydedildi.' }
        })
      }
    } catch (err) {
      this.report(err)
    }
  }

  /** Shows a message the UI itself produced (validation, rejected file). */
  notify(text: string): void {
    this.noticeSeq += 1
    this.dispatch({ type: 'notice', notice: { id: this.noticeSeq, kind: 'error', text } })
  }

  /** A calm, short message (info toast), e.g. the start guide's "step done". */
  inform(text: string): void {
    this.noticeSeq += 1
    this.dispatch({ type: 'notice', notice: { id: this.noticeSeq, kind: 'info', text } })
  }

  dismissNotice(): void {
    this.dispatch({ type: 'notice', notice: null })
  }

  private runAction(fn: (client: ApiClient, runId: string) => Promise<unknown>): Promise<boolean> {
    const runId = this.state.run?.runId
    if (!runId) return Promise.resolve(false)
    return this.act((client) => fn(client, runId))
  }

  /** Runs an API call; failures become a visible notice. Returns whether it succeeded. */
  private async act(fn: (client: ApiClient) => Promise<unknown>): Promise<boolean> {
    const client = this.client
    if (!client) {
      this.report(new Error("Daemon'a bağlı değil."))
      return false
    }
    try {
      await fn(client)
      return true
    } catch (err) {
      this.report(err)
      return false
    }
  }

  private report(err: unknown): void {
    const text = err instanceof ApiError ? err.display : err instanceof Error ? err.message : String(err)
    this.noticeSeq += 1
    this.dispatch({ type: 'notice', notice: { id: this.noticeSeq, kind: 'error', text } })
  }
}

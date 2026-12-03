/**
 * The print side of the app: slicer set-up (automatic), the user's default printer setup, per-run
 * "yalnızca model" option and the one daemon setting. A small store of its own so the main controller
 * stays about runs. Every call tolerates a daemon without print support (503/404): `support` becomes
 * `no` and the rest of the app never notices.
 */
import {
  ApiError,
  type ApiClient,
  type DaemonSettings,
  type PrintStatus,
  type ProfileList,
  type ProfileQuery,
  type ProfileResolve,
  type ResolveQuery,
  type SetupBody,
  type SetupResponse
} from '../api'
import { type SlicerView, classifyFailure, slicerView } from './slicerFlow'

export interface PrintState {
  /** Does this daemon have print support? `unknown` until the first answer. */
  support: 'unknown' | 'yes' | 'no'
  status: PrintStatus | null
  /** The saved default setup (with plate and temperatures), null when none; `loaded` tells "asked". */
  setup: SetupResponse | null
  setupLoaded: boolean
  /** Automatic slicer install and update (user setting; the default is on). */
  autoUpdate: boolean
  humanDecisions: DaemonSettings['human_decisions']
  /** A check for a newer slicer is running right now. */
  checking: boolean
  /** The last "şimdi denetle" found nothing new (shown once as a calm line). */
  upToDate: boolean
}

export const initialPrintState: PrintState = {
  support: 'unknown',
  status: null,
  setup: null,
  setupLoaded: false,
  autoUpdate: true,
  humanDecisions: 'app_only',
  checking: false,
  upToDate: false
}

export interface PrintServiceDeps {
  client: () => ApiClient | null
  generation: () => number
  inform: (text: string) => void
  notify: (text: string) => void
  /** `false` switches the automatic install and update off (CADAI_SLICER_AUTO=off). */
  autoAllowed?: boolean
  storage?: Pick<Storage, 'getItem' | 'setItem'> | null
  pollMs?: number
}

const AUTO_KEY = 'cadai.slicerAuto'
/** A fresh start asks GitHub once per session, quietly. */
const POLL_MS = 700

const unsupported = (err: unknown): boolean =>
  err instanceof ApiError && (err.status === 503 || err.status === 404 || err.code === 'unavailable')

function defaultStorage(): Pick<Storage, 'getItem' | 'setItem'> | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

export class PrintService {
  private state: PrintState = initialPrintState
  private listeners = new Set<() => void>()
  private timer: ReturnType<typeof setTimeout> | undefined
  private gen = -1
  private wasRunning = false
  /** The running job is one this session started by itself (automatic), not a click. */
  private silent = false
  private autoTried = false
  private checkedThisSession = false

  constructor(private readonly deps: PrintServiceDeps) {
    this.state = { ...initialPrintState, autoUpdate: this.readAuto() }
  }

  getState = (): PrintState => this.state
  subscribe = (l: () => void): (() => void) => {
    this.listeners.add(l)
    return () => this.listeners.delete(l)
  }
  private set(patch: Partial<PrintState>): void {
    const next = { ...this.state, ...patch }
    if (
      Object.keys(patch).every((k) =>
        Object.is(this.state[k as keyof PrintState], next[k as keyof PrintState])
      )
    )
      return
    this.state = next
    for (const l of this.listeners) l()
  }

  view(now?: number): SlicerView {
    if (this.state.support === 'no') {
      return { ...slicerView(null), phase: 'unavailable' }
    }
    return slicerView(this.state.status, now)
  }

  // ------------------------------------------------------------ lifecycle

  /** The daemon (re)started and is ready. */
  start(): void {
    this.stop()
    this.gen = this.deps.generation()
    this.autoTried = false
    this.checkedThisSession = false
    this.wasRunning = false
    this.silent = false
    this.state = { ...initialPrintState, autoUpdate: this.readAuto() }
    for (const l of this.listeners) l()
    void this.boot(this.gen)
  }

  stop(): void {
    clearTimeout(this.timer)
    this.timer = undefined
  }

  private live(gen: number): ApiClient | null {
    return gen === this.gen && gen === this.deps.generation() ? this.deps.client() : null
  }

  private async boot(gen: number): Promise<void> {
    const client = this.live(gen)
    if (!client) return
    const status = await this.fetchStatus(gen, false)
    if (!status) return
    void this.loadSettings()
    void this.loadSetup()
    await this.afterStatus(gen, status)
  }

  /** Decide what to do with a fresh status: install if there is no slicer, check for a newer one otherwise. */
  private async afterStatus(gen: number, status: PrintStatus): Promise<void> {
    const client = this.live(gen)
    if (!client) return
    if (status.update_job?.state === 'running') {
      this.poll()
      return
    }
    const auto = this.deps.autoAllowed !== false && this.state.autoUpdate
    if (!status.ready) {
      if (auto && !this.autoTried) {
        this.autoTried = true
        this.silent = false // a first install is never silent: the user watches it
        await this.startJob(gen)
      }
      return
    }
    if (auto && !this.checkedThisSession) {
      this.checkedThisSession = true
      try {
        const checked = await client.printStatus(true)
        if (gen !== this.gen) return
        this.set({ status: checked })
        if (
          checked.update?.update_available &&
          checked.update.latest &&
          checked.update.latest !== checked.slicer.active
        ) {
          this.silent = true
          await this.startJob(gen)
        }
      } catch {
        /* no network is normal: stay silent */
      }
    }
  }

  private async fetchStatus(gen: number, check: boolean): Promise<PrintStatus | null> {
    const client = this.live(gen)
    if (!client) return null
    try {
      const status = await client.printStatus(check)
      if (gen !== this.gen) return null
      this.set({ status, support: 'yes' })
      return status
    } catch (err) {
      if (gen !== this.gen) return null
      if (unsupported(err)) this.set({ support: 'no', status: null })
      // Any other failure (daemon busy, restarting): keep what we know; the next poll or action asks again.
      return null
    }
  }

  private poll(): void {
    clearTimeout(this.timer)
    const gen = this.gen
    this.timer = setTimeout(() => void this.tick(gen), this.deps.pollMs ?? POLL_MS)
  }

  private async tick(gen: number): Promise<void> {
    const status = await this.fetchStatus(gen, false)
    if (!status || gen !== this.gen) return
    const running = status.update_job?.state === 'running'
    if (running) {
      this.wasRunning = true
      this.poll()
      return
    }
    if (this.wasRunning) {
      this.wasRunning = false
      this.finished(status)
    }
  }

  /** A job we watched has ended: say so, calmly, and refresh what depends on the slicer. */
  private finished(status: PrintStatus): void {
    const job = status.update_job
    const silent = this.silent
    this.silent = false
    void this.loadSetup()
    if (job.state === 'done') {
      if (job.result?.changed) {
        this.deps.inform(
          silent
            ? `Dilimleyici arka planda güncellendi (${status.slicer.active ?? ''}).`
            : `Dilimleyici hazır (${status.slicer.active ?? ''}).`
        )
      } else if (!silent) {
        this.set({ upToDate: true })
      }
      return
    }
    if (job.state === 'failed') {
      const failure = classifyFailure(`${job.result?.error ?? ''} ${job.message}`, status.slicer.active)
      // A silent update that failed leaves the working version in place: Ayarlar tells, no toast.
      if (!silent) this.deps.notify(`${failure.title} ${failure.help}`)
    }
  }

  // ------------------------------------------------------------ slicer actions

  private async startJob(gen: number): Promise<boolean> {
    const client = this.live(gen)
    if (!client) return false
    try {
      await client.startSlicerUpdate()
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Already running (another client started it): just watch.
      } else {
        if (unsupported(err)) this.set({ support: 'no' })
        else if (this.silent && err instanceof ApiError && err.code === 'decision_key_required') {
          // The automatic install waits quietly: the banner already says the service has to be restarted.
        } else this.deps.notify(err instanceof ApiError ? err.display : 'Dilimleyici kurulumu başlatılamadı.')
        return false
      }
    }
    this.wasRunning = true
    this.set({ upToDate: false })
    await this.fetchStatus(gen, false)
    this.poll()
    return true
  }

  /** "Yeniden dene" / "Kur" (a click: never silent). */
  async install(): Promise<void> {
    this.silent = false
    this.autoTried = true
    await this.startJob(this.gen)
  }

  /** "Şimdi denetle": asks GitHub; a newer version is installed by the same safe flow. */
  async checkNow(): Promise<void> {
    const gen = this.gen
    this.set({ checking: true, upToDate: false })
    try {
      const status = await this.live(gen)?.printStatus(true)
      if (!status || gen !== this.gen) return
      this.set({ status })
      const wanted = status.update?.update_available && status.update.latest !== status.slicer.active
      if (status.update?.error && !wanted) {
        this.deps.notify('Yeni sürüm denetlenemedi: internete ulaşılamadı.')
      } else if (wanted || !status.ready) {
        this.silent = false
        await this.startJob(gen)
      } else {
        this.set({ upToDate: true })
      }
    } catch (err) {
      this.deps.notify(err instanceof ApiError ? err.display : 'Yeni sürüm denetlenemedi.')
    } finally {
      this.set({ checking: false })
    }
  }

  setAutoUpdate(on: boolean): void {
    try {
      ;(this.deps.storage === undefined ? defaultStorage() : this.deps.storage)?.setItem(
        AUTO_KEY,
        on ? 'on' : 'off'
      )
    } catch {
      /* not remembered */
    }
    this.set({ autoUpdate: on })
  }

  private readAuto(): boolean {
    try {
      return (
        (this.deps.storage === undefined ? defaultStorage() : this.deps.storage)?.getItem(AUTO_KEY) !== 'off'
      )
    } catch {
      return true
    }
  }

  // ------------------------------------------------------------ setup

  async loadSetup(): Promise<void> {
    const client = this.deps.client()
    if (!client) return
    try {
      const res = await client.getPrintSetup()
      this.set({ setup: res.setup ? res : null, setupLoaded: true })
    } catch (err) {
      if (unsupported(err)) this.set({ support: 'no', setupLoaded: true })
      else this.set({ setupLoaded: true })
    }
  }

  /** Saves the user's own choice as the default; the user is the one who confirms. */
  async saveSetup(body: SetupBody): Promise<SetupResponse | null> {
    const client = this.deps.client()
    if (!client) return null
    try {
      const res = await client.putPrintSetup({ ...body, confirmed: true })
      this.set({ setup: res.setup ? res : null, setupLoaded: true })
      return res
    } catch (err) {
      this.deps.notify(err instanceof ApiError ? err.display : 'Kurulum kaydedilemedi.')
      return null
    }
  }

  searchProfiles(query: ProfileQuery): Promise<ProfileList> {
    const client = this.deps.client()
    if (!client) return Promise.reject(new Error("Daemon'a bağlı değil."))
    return client.listProfiles(query)
  }

  resolve(refs: ResolveQuery): Promise<ProfileResolve> {
    const client = this.deps.client()
    if (!client) return Promise.reject(new Error("Daemon'a bağlı değil."))
    return client.resolveProfiles(refs)
  }

  // ------------------------------------------------------------ settings and run options

  private async loadSettings(): Promise<void> {
    const client = this.deps.client()
    if (!client) return
    try {
      const s = await client.getSettings()
      if (s.human_decisions === 'app_only' || s.human_decisions === 'relay')
        this.set({ humanDecisions: s.human_decisions })
    } catch {
      /* an older daemon has no settings endpoint: the default stays */
    }
  }

  async setHumanDecisions(value: DaemonSettings['human_decisions']): Promise<void> {
    const client = this.deps.client()
    if (!client) return
    try {
      const s = await client.putSettings({ human_decisions: value })
      this.set({ humanDecisions: s.human_decisions })
    } catch (err) {
      this.deps.notify(err instanceof ApiError ? err.display : 'Ayar kaydedilemedi.')
    }
  }

  async getRunPrint(runId: string): Promise<boolean | null> {
    const client = this.deps.client()
    if (!client) return null
    try {
      return (await client.getRunOptions(runId)).print
    } catch {
      return null
    }
  }

  async setRunPrint(runId: string, print: boolean): Promise<boolean> {
    const client = this.deps.client()
    if (!client) return false
    try {
      await client.putRunOptions(runId, print)
      return true
    } catch (err) {
      this.deps.notify(err instanceof ApiError ? err.display : 'Seçim kaydedilemedi.')
      return false
    }
  }
}

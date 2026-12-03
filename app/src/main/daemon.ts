import { type ChildProcessByStdio, execFile, spawn } from 'node:child_process'
import type { Readable, Writable } from 'node:stream'
import type { DaemonInfo, DaemonState } from '../shared/bridge'
import type { DaemonCommand } from './config'
import { type ForeignDaemon, type TakeoverDeps, readKeyMode, takeOver } from './takeover'

const STARTUP_TIMEOUT_MS = 30_000
const STOP_GRACE_MS = 3_000
/** The daemon exits with 3 when a healthy one already owns the data dir; that is not a crash. */
const EXIT_ALREADY_RUNNING = 3

type Child = ChildProcessByStdio<Writable, Readable, Readable>

/** What the daemon said about itself. The decision key stays out of `info`, which goes to the renderer. */
export interface Handshake {
  info: DaemonInfo
  /** Only the process that STARTED the daemon gets one; a daemon found already running has none. */
  decisionKey: string | null
  pid: number | null
}

/** Parses the one-line JSON handshake. The line carries the token and the decision key: never log it. */
export function parseHandshakeFull(line: string): Handshake {
  const raw: unknown = JSON.parse(line)
  if (typeof raw !== 'object' || raw === null) throw new Error('handshake is not an object')
  const { port, token, pid, decision_key } = raw as {
    port?: unknown
    token?: unknown
    pid?: unknown
    decision_key?: unknown
  }
  if (typeof port !== 'number' || !Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error('handshake has no valid port')
  }
  if (typeof token !== 'string' || token.length < 16) throw new Error('handshake has no valid token')
  return {
    info: { baseUrl: `http://127.0.0.1:${port}`, token },
    decisionKey: typeof decision_key === 'string' && decision_key.length >= 16 ? decision_key : null,
    pid: typeof pid === 'number' && Number.isInteger(pid) ? pid : null
  }
}

export function parseHandshake(line: string): DaemonInfo {
  return parseHandshakeFull(line).info
}

const defaultTakeoverDeps = (): TakeoverDeps => ({
  fetch: (...args) => fetch(...args),
  kill: (pid, signal) => process.kill(pid, signal),
  sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
  exited: processExited,
  ownPid: process.pid
})

/** The process is gone, or (POSIX) a zombie its parent has not reaped yet: either way it holds no lock any more. */
async function processExited(pid: number): Promise<boolean> {
  try {
    process.kill(pid, 0)
  } catch {
    return true
  }
  if (process.platform === 'win32') return false
  return new Promise((resolve) =>
    execFile('ps', ['-o', 'stat=', '-p', String(pid)], (err, out) =>
      resolve(Boolean(err) || out.trim().startsWith('Z'))
    )
  )
}

/** While a daemon without our key is busy, look again this often to replace it once it is idle. */
const TAKEOVER_RETRY_MS = 5_000

/**
 * Owns one daemon child process: starts it, reads the handshake, reports unexpected death
 * and kills it on stop (stdin EOF first, then SIGTERM, then SIGKILL).
 */
export class DaemonManager {
  private child: Child | null = null
  private current: DaemonState = { status: 'starting' }
  private stopping = false
  private listeners = new Set<(state: DaemonState) => void>()
  private starting: Promise<DaemonState> | null = null
  /** The command line has `--idle-exit`: on app quit the daemon outlives us (see `release`). */
  private handoff = false
  /** The decision key of the daemon WE started. Memory of this process only: no state, log, file or env carries it. */
  private key: string | null = null
  /** The command asked for a keyed daemon (`--decision-key`); a test double without the flag is never taken over. */
  private keyed = false
  /** A running daemon someone else started (no key for us), while we still attach to it. */
  private foreign: ForeignDaemon | null = null
  private retryTimer: ReturnType<typeof setTimeout> | undefined

  constructor(
    private readonly resolveCommand: () => DaemonCommand,
    private readonly takeoverDeps: TakeoverDeps = defaultTakeoverDeps(),
    private readonly retryMs: number = TAKEOVER_RETRY_MS
  ) {}

  /** For the main process only (decision proxy). Never pass it to the renderer, a log, a file or a child's env. */
  decisionKey(): string | null {
    return this.key
  }

  get state(): DaemonState {
    return this.current
  }

  onState(cb: (state: DaemonState) => void): () => void {
    this.listeners.add(cb)
    return () => this.listeners.delete(cb)
  }

  private set(state: DaemonState): void {
    this.current = state
    for (const cb of this.listeners) cb(state)
  }

  /** Starts the daemon once; concurrent callers share the same attempt. */
  start(): Promise<DaemonState> {
    this.starting ??= this.startAndAdopt().finally(() => {
      this.starting = null
    })
    return this.starting
  }

  private async startAndAdopt(): Promise<DaemonState> {
    const state = await this.spawnAndHandshake()
    return state.status === 'up' && this.foreign ? this.adoptForeign(state) : state
  }

  /**
   * We found a daemon some AI client started: it has no decision key for us. Replace it when that cuts nothing off
   * (or when the user insists); otherwise stay attached, say so (`keyless`) and look again later.
   */
  private async adoptForeign(state: DaemonState & { status: 'up' }, force = false): Promise<DaemonState> {
    const foreign = this.foreign
    if (!foreign) return state
    const mode = await readKeyMode(foreign.info, this.takeoverDeps.fetch)
    if (mode === null) {
      this.foreign = null // an older daemon that has no key to give: nothing to take over
      return this.publish(state)
    }
    const result = await takeOver(foreign, this.takeoverDeps, { force })
    if (result === 'stopped') {
      this.foreign = null
      clearTimeout(this.retryTimer)
      this.current = { status: 'starting' }
      return this.spawnAndHandshake()
    }
    if (result === 'busy' && !this.stopping) {
      clearTimeout(this.retryTimer)
      this.retryTimer = setTimeout(() => void this.retryTakeover(), this.retryMs)
      this.retryTimer.unref?.()
    }
    const keyless: DaemonState = { status: 'up', info: foreign.info, keyless: { mode } }
    const cur = this.current
    // Looking again every few seconds must not make the renderer reconnect each time.
    if (cur.status === 'up' && cur.keyless?.mode === mode && cur.info.baseUrl === foreign.info.baseUrl)
      return cur
    return this.publish(keyless)
  }

  private publish(state: DaemonState): DaemonState {
    this.set(state)
    return state
  }

  private async retryTakeover(): Promise<void> {
    if (!this.foreign || this.stopping) return
    const state = this.current
    if (state.status !== 'up') return
    await this.adoptForeign(state)
  }

  /** The user pressed "Şimdi yeniden başlat": replace the foreign daemon now, whatever it is doing. */
  async takeOverNow(): Promise<DaemonState> {
    const state = this.current
    if (!this.foreign || state.status !== 'up') return state
    return this.adoptForeign(state, true)
  }

  async restart(): Promise<DaemonState> {
    await this.stop()
    this.stopping = false
    this.set({ status: 'starting' })
    return this.start()
  }

  private spawnAndHandshake(): Promise<DaemonState> {
    return new Promise<DaemonState>((resolve) => {
      let settled = false
      const settle = (state: DaemonState): void => {
        if (settled) return
        settled = true
        clearTimeout(timer)
        this.set(state)
        resolve(state)
      }
      const timer = setTimeout(() => {
        settle({ status: 'down', message: 'Daemon zamanında hazır olmadı (30 sn).' })
        void this.stop()
      }, STARTUP_TIMEOUT_MS)

      let cmd: DaemonCommand
      try {
        cmd = this.resolveCommand()
      } catch (err) {
        settle({ status: 'down', message: err instanceof Error ? err.message : String(err) })
        return
      }

      const child: Child = spawn(cmd.command, cmd.args, {
        cwd: cmd.cwd,
        stdio: ['pipe', 'pipe', 'pipe'],
        windowsHide: true
      })
      this.child = child
      this.stopping = false
      this.handoff = cmd.args.includes('--idle-exit')
      this.keyed = cmd.args.includes('--decision-key')
      this.key = null
      this.foreign = null
      let handshook = false
      child.stdin.on('error', () => {}) // EPIPE when the daemon is already gone

      let buffer = ''
      child.stdout.setEncoding('utf8')
      child.stdout.on('data', (chunk: string) => {
        if (settled) return // keep draining so the pipe never fills; later output is ignored
        buffer += chunk
        const newline = buffer.indexOf('\n')
        if (newline < 0) return
        try {
          const hs = parseHandshakeFull(buffer.slice(0, newline))
          handshook = true
          this.key = hs.decisionKey
          if (this.keyed && !hs.decisionKey) {
            // Not ours (the child exits 3): settle without publishing, `adoptForeign` decides what the user sees.
            this.foreign = { info: hs.info, pid: hs.pid }
            settled = true
            clearTimeout(timer)
            resolve({ status: 'up', info: hs.info })
          } else {
            settle({ status: 'up', info: hs.info })
          }
        } catch (err) {
          settle({ status: 'down', message: `Daemon el sıkışması geçersiz: ${String(err)}` })
          void this.stop()
        }
      })
      // Daemon logs go to our stderr; the handshake (with the token) is on stdout only.
      child.stderr.setEncoding('utf8')
      child.stderr.on('data', (text: string) => process.stderr.write(`[daemon] ${text}`))

      child.once('error', (err) =>
        settle({ status: 'down', message: `Daemon başlatılamadı: ${err.message}` })
      )
      child.once('exit', () => {
        if (this.child === child) this.child = null
      })
      // 'close', not 'exit': all stdout is read by now, so an exit-3 daemon's handshake line
      // (the daemon that already owns the data dir) has settled the state before we judge it.
      child.once('close', (code, signal) => {
        if (this.stopping) return
        if (code === EXIT_ALREADY_RUNNING && settled && handshook) return
        const down: DaemonState = {
          status: 'down',
          message: `Daemon beklenmedik şekilde kapandı (kod ${code ?? '-'}, sinyal ${signal ?? '-'}).`
        }
        if (settled)
          this.set(down) // died after a successful handshake
        else settle(down)
      })
    })
  }

  /**
   * App quit. A daemon started with `--idle-exit` is handed over: the pipes are closed (its
   * parent-watch then starts the idle clock) and it keeps running while a job, an event stream
   * or another client (MCP) uses it. Any other daemon is stopped. A daemon this app merely
   * attached to (exit code 3) is not ours and is never touched.
   */
  async release(): Promise<void> {
    const child = this.child
    if (!child || !this.handoff || child.exitCode !== null || child.signalCode !== null) {
      return this.stop()
    }
    this.stopping = true
    clearTimeout(this.retryTimer)
    this.child = null
    child.stdin.end()
    child.stdout.destroy()
    child.stderr.destroy()
    child.unref()
  }

  /** Resolves when the process is gone. Safe to call repeatedly. */
  async stop(): Promise<void> {
    clearTimeout(this.retryTimer)
    this.foreign = null
    const child = this.child
    if (!child || child.exitCode !== null || child.signalCode !== null) {
      this.child = null
      return
    }
    this.stopping = true
    const exited = new Promise<void>((resolve) => child.once('exit', () => resolve()))
    child.stdin.end()
    const term = setTimeout(() => child.kill('SIGTERM'), STOP_GRACE_MS)
    const kill = setTimeout(() => child.kill('SIGKILL'), STOP_GRACE_MS * 2)
    await exited
    clearTimeout(term)
    clearTimeout(kill)
    this.child = null
  }
}

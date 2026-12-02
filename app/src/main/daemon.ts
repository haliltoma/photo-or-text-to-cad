import { type ChildProcessByStdio, spawn } from 'node:child_process'
import type { Readable, Writable } from 'node:stream'
import type { DaemonInfo, DaemonState } from '../shared/bridge'
import type { DaemonCommand } from './config'

const STARTUP_TIMEOUT_MS = 30_000
const STOP_GRACE_MS = 3_000
/** The daemon exits with 3 when a healthy one already owns the data dir; that is not a crash. */
const EXIT_ALREADY_RUNNING = 3

type Child = ChildProcessByStdio<Writable, Readable, Readable>

/** Parses the one-line JSON handshake. The line carries the token: never log it. */
export function parseHandshake(line: string): DaemonInfo {
  const raw: unknown = JSON.parse(line)
  if (typeof raw !== 'object' || raw === null) throw new Error('handshake is not an object')
  const { port, token } = raw as { port?: unknown; token?: unknown }
  if (typeof port !== 'number' || !Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error('handshake has no valid port')
  }
  if (typeof token !== 'string' || token.length < 16) throw new Error('handshake has no valid token')
  return { baseUrl: `http://127.0.0.1:${port}`, token }
}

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

  constructor(private readonly resolveCommand: () => DaemonCommand) {}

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
    this.starting ??= this.spawnAndHandshake().finally(() => {
      this.starting = null
    })
    return this.starting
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
      child.stdin.on('error', () => {}) // EPIPE when the daemon is already gone

      let buffer = ''
      child.stdout.setEncoding('utf8')
      child.stdout.on('data', (chunk: string) => {
        if (settled) return // keep draining so the pipe never fills; later output is ignored
        buffer += chunk
        const newline = buffer.indexOf('\n')
        if (newline < 0) return
        try {
          settle({ status: 'up', info: parseHandshake(buffer.slice(0, newline)) })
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
        if (code === EXIT_ALREADY_RUNNING && settled && this.current.status === 'up') return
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
    this.child = null
    child.stdin.end()
    child.stdout.destroy()
    child.stderr.destroy()
    child.unref()
  }

  /** Resolves when the process is gone. Safe to call repeatedly. */
  async stop(): Promise<void> {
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

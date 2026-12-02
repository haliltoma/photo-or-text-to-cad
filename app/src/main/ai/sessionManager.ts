import { randomUUID } from 'node:crypto'
import {
  AI_LIMITS,
  type AiDataEvent,
  type AiEndReason,
  type AiExitEvent,
  type AiSessionInfo,
  type AiStartResult,
  isDim
} from '../../shared/aiSession'
import type { EmbeddedId } from '../../shared/aiClients'

/** The part of a node-pty terminal the manager uses (a fake in tests). */
export interface PtyLike {
  readonly pid: number
  onData(cb: (data: string) => void): void
  onExit(cb: (e: { exitCode: number; signal?: number }) => void): void
  write(data: string): void
  resize(cols: number, rows: number): void
  kill(signal?: string): void
}

export interface LaunchSpec {
  client: EmbeddedId
  clientName: string
  file: string
  args: string[]
  cwd: string
  env: Record<string, string>
  warnings: string[]
}

export interface ManagerDeps {
  spawnPty: (spec: LaunchSpec, cols: number, rows: number) => PtyLike
  /** Signals the whole process group of a session (the AI program and everything it started). */
  killGroup?: (pid: number, signal: NodeJS.Signals) => void
  emitData: (event: AiDataEvent) => void
  emitExit: (event: AiExitEvent) => void
  /** Pauses between the three steps of stopping; tests shorten them. */
  stopSteps?: { hangUpMs: number; terminateMs: number; killMs: number }
  /** Output is sent to the renderer in batches of this many ms. */
  flushMs?: number
  /** Clock in ms (tests use a fake one). */
  now?: () => number
  /** Pause between the text of a line the app types and its Enter (a TUI reads text+Enter in one burst as a paste). */
  enterDelayMs?: number
}

/** The facts the activity check needs, taken from the live session. */
export interface SessionFacts {
  id: string
  running: boolean
  startedAt: number
  lastOutputAt: number
  lastInputAt: number | null
  nudges: number
  lastNudgeAt: number | null
  tail: string
}

/** A line the app types must be one plain line: no line break, no escape character. */
function hasLineBreakOrEscape(text: string): boolean {
  for (const ch of text) {
    if (ch === '\r' || ch === '\n' || ch === '\u001b') return true
  }
  return false
}

/** How much of the end of the output is kept for the idle check (raw, with escape sequences). */
const TAIL_CHARS = 6000

const DEFAULT_STEPS = { hangUpMs: 1500, terminateMs: 1500, killMs: 3000 }

export function killProcessGroup(pid: number, signal: NodeJS.Signals): void {
  try {
    if (process.platform === 'win32') process.kill(pid, signal)
    else process.kill(-pid, signal) // the pty child leads its own session and process group
  } catch {
    /* already gone */
  }
}

interface Live {
  id: string
  spec: LaunchSpec
  pty: PtyLike
  startedAt: number
  cols: number
  rows: number
  state: 'running' | 'ended'
  exitCode: number | null
  signal: number | null
  endReason: AiEndReason | null
  /** Why the session is being closed on purpose; decides the end reason. */
  closing: 'user' | 'app-quit' | null
  lastOutputAt: number
  /** Last keystroke of the user (typed or pasted in the terminal, or sent from the quick-input line). */
  lastInputAt: number | null
  nudges: number
  lastNudgeAt: number | null
  tail: string
  chunks: string[]
  buffered: number
  /** Characters produced since the session began (never decreases; the replay is the tail of it). */
  total: number
  /** Part of the output not sent to the renderer yet. */
  pending: string
  flushTimer: ReturnType<typeof setTimeout> | null
  exited: Promise<void>
  resolveExited: () => void
}

/** One AI session at a time: owns the pty, its output buffer and its shutdown. */
export class AiSessionManager {
  private live: Live | null = null
  private readonly steps: { hangUpMs: number; terminateMs: number; killMs: number }
  private readonly kill: (pid: number, signal: NodeJS.Signals) => void

  constructor(private readonly deps: ManagerDeps) {
    this.steps = deps.stopSteps ?? DEFAULT_STEPS
    this.kill = deps.killGroup ?? killProcessGroup
  }

  private clock(): number {
    return (this.deps.now ?? Date.now)()
  }

  get running(): boolean {
    return this.live?.state === 'running'
  }

  start(spec: LaunchSpec, cols = 100, rows = 30): AiStartResult {
    if (this.running) return { ok: false, code: 'busy', message: 'Bir yapay zekâ oturumu zaten çalışıyor.' }
    let pty: PtyLike
    try {
      pty = this.deps.spawnPty(spec, cols, rows)
    } catch (err) {
      return {
        ok: false,
        code: 'failed',
        message: `Oturum başlatılamadı: ${err instanceof Error ? err.message : String(err)}`
      }
    }
    let resolveExited!: () => void
    const exited = new Promise<void>((r) => (resolveExited = r))
    const live: Live = {
      id: randomUUID(),
      spec,
      pty,
      startedAt: this.clock(),
      cols,
      rows,
      state: 'running',
      exitCode: null,
      signal: null,
      endReason: null,
      closing: null,
      lastOutputAt: this.clock(),
      lastInputAt: null,
      nudges: 0,
      lastNudgeAt: null,
      tail: '',
      chunks: [],
      buffered: 0,
      total: 0,
      pending: '',
      flushTimer: null,
      exited,
      resolveExited
    }
    this.live = live
    pty.onData((data) => this.onData(live, data))
    pty.onExit((e) => this.onExit(live, e))
    return { ok: true, session: this.info()! }
  }

  /** Current or last session, with its recent output. */
  info(): AiSessionInfo | null {
    const s = this.live
    if (!s) return null
    return {
      id: s.id,
      client: s.spec.client,
      clientName: s.spec.clientName,
      state: s.state,
      startedAt: s.startedAt,
      cols: s.cols,
      rows: s.rows,
      exitCode: s.exitCode,
      signal: s.signal,
      endReason: s.endReason,
      replay: s.chunks.join(''),
      replayEnd: s.total,
      warnings: s.spec.warnings
    }
  }

  private ownLive(sessionId: unknown): Live | null {
    const s = this.live
    return s && s.state === 'running' && typeof sessionId === 'string' && sessionId === s.id ? s : null
  }

  write(sessionId: unknown, data: unknown): boolean {
    const s = this.ownLive(sessionId)
    if (!s || typeof data !== 'string' || data.length === 0 || data.length > AI_LIMITS.writeChars)
      return false
    try {
      s.pty.write(data)
      s.lastInputAt = this.clock()
      return true
    } catch {
      return false
    }
  }

  /** What the live session looks like right now (null when there is none, or it ended). */
  facts(): SessionFacts | null {
    const s = this.live
    if (!s || s.state !== 'running') return null
    return {
      id: s.id,
      running: true,
      startedAt: s.startedAt,
      lastOutputAt: s.lastOutputAt,
      lastInputAt: s.lastInputAt,
      nudges: s.nudges,
      lastNudgeAt: s.lastNudgeAt,
      tail: s.tail
    }
  }

  /** Current time of the manager's clock (so ages are computed against the same clock). */
  now(): number {
    return this.clock()
  }

  /**
   * Types one line the APP built (never text from the renderer) into the live session: the text, then Enter as
   * its own write after a short pause. Does not count as the user's typing.
   */
  sendLine(text: string): boolean {
    const s = this.live
    if (!s || s.state !== 'running' || text.length === 0 || hasLineBreakOrEscape(text)) return false
    try {
      s.pty.write(text)
    } catch {
      return false
    }
    s.nudges += 1
    s.lastNudgeAt = this.clock()
    setTimeout(() => {
      if (this.live === s && s.state === 'running') {
        try {
          s.pty.write('\r')
        } catch {
          /* gone */
        }
      }
    }, this.deps.enterDelayMs ?? 150)
    return true
  }

  resize(sessionId: unknown, cols: unknown, rows: unknown): boolean {
    const s = this.ownLive(sessionId)
    if (!s || !isDim(cols, AI_LIMITS.cols) || !isDim(rows, AI_LIMITS.rows)) return false
    try {
      s.pty.resize(cols, rows)
      s.cols = cols
      s.rows = rows
      return true
    } catch {
      return false
    }
  }

  /** Polite hang-up, then terminate, then kill (whole process group). Resolves once the session is over. */
  async stop(sessionId: unknown, reason: 'user' | 'app-quit' = 'user'): Promise<boolean> {
    const s = this.ownLive(sessionId)
    if (!s) return false
    await this.close(s, reason)
    return true
  }

  /** App quit: close whatever is running. Never throws. */
  async dispose(): Promise<void> {
    const s = this.live
    if (s && s.state === 'running') await this.close(s, 'app-quit')
  }

  private async close(s: Live, reason: 'user' | 'app-quit'): Promise<void> {
    if (s.state === 'ended') return
    s.closing ??= reason
    const pid = s.pty.pid
    const signalAll = (signal: NodeJS.Signals): void => {
      this.kill(pid, signal)
      try {
        s.pty.kill(signal)
      } catch {
        /* already gone */
      }
    }
    signalAll('SIGHUP')
    const timers = [
      setTimeout(() => signalAll('SIGTERM'), this.steps.hangUpMs),
      setTimeout(() => signalAll('SIGKILL'), this.steps.hangUpMs + this.steps.terminateMs)
    ]
    let giveUp: ReturnType<typeof setTimeout> | undefined
    const gaveUp = new Promise<void>((r) => {
      giveUp = setTimeout(r, this.steps.hangUpMs + this.steps.terminateMs + this.steps.killMs)
    })
    await Promise.race([s.exited, gaveUp])
    timers.forEach(clearTimeout)
    clearTimeout(giveUp)
  }

  private onData(s: Live, data: string): void {
    s.lastOutputAt = this.clock()
    s.tail = (s.tail + data).slice(-TAIL_CHARS)
    s.total += data.length
    s.chunks.push(data)
    s.buffered += data.length
    while (s.buffered > AI_LIMITS.replayBytes && s.chunks.length > 1) {
      s.buffered -= s.chunks.shift()!.length
    }
    if (s.buffered > AI_LIMITS.replayBytes) {
      // a single huge chunk: keep its tail
      const only = s.chunks[0]!
      s.chunks[0] = only.slice(only.length - AI_LIMITS.replayBytes)
      s.buffered = AI_LIMITS.replayBytes
    }
    s.pending += data
    s.flushTimer ??= setTimeout(() => this.flush(s), this.deps.flushMs ?? 8)
  }

  private flush(s: Live): void {
    if (s.flushTimer) clearTimeout(s.flushTimer)
    s.flushTimer = null
    if (s.pending === '') return
    const data = s.pending
    s.pending = ''
    this.deps.emitData({ sessionId: s.id, data, start: s.total - data.length, end: s.total })
  }

  private onExit(s: Live, e: { exitCode: number; signal?: number }): void {
    this.flush(s)
    s.state = 'ended'
    s.exitCode = e.exitCode
    s.signal = e.signal ? e.signal : null
    s.endReason =
      s.closing === 'user'
        ? 'user'
        : s.closing === 'app-quit'
          ? 'app-quit'
          : e.exitCode === 0 && !e.signal
            ? 'exit'
            : 'crash'
    // Stopped on purpose: whatever the program left behind (helpers it started) goes with it.
    if (s.closing) this.kill(s.pty.pid, 'SIGKILL')
    this.deps.emitExit({
      sessionId: s.id,
      exitCode: s.exitCode,
      signal: s.signal,
      reason: s.endReason
    })
    s.resolveExited()
  }
}

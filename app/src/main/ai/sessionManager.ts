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
import { type ScreenReading, readScreen } from './idle'
import { ScreenReader } from './screen'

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

/** What the visible screen of the live session shows, read after all output so far has been parsed. */
export interface ScreenSnapshot {
  lines: string[]
  reading: ScreenReading
  bracketedPaste: boolean
}

export type SendLineResult =
  | { ok: true }
  | {
      ok: false
      reason: 'no_session' | 'invalid' | 'refused' | 'typed' | 'busy' | 'failed'
      reading: ScreenReading | null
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
  /** The footer said "auto mode on" / "bypass permissions on" at some point in this session (a guess). */
  autoMode: boolean
}

/** A line the app types must be one plain line: no line break, no escape character. */
function hasLineBreakOrEscape(text: string): boolean {
  for (const ch of text) {
    if (ch === '\r' || ch === '\n' || ch === '\u001b') return true
  }
  return false
}

/** Select-all-left in the program's input box (Ctrl+U): takes back a line the app typed but did not send. */
const CLEAR_INPUT = '\u0015'
const PASTE_START = '\u001b[200~'
const PASTE_END = '\u001b[201~'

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
  screen: ScreenReader
  autoMode: boolean
  /** A line of the app is being typed (text, check, Enter): no second one starts meanwhile. */
  sending: boolean
  /** Start and size of the window in which the renderer's writes are counted. */
  writeWindowAt: number
  writtenInWindow: number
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
      screen: new ScreenReader(cols, rows),
      autoMode: false,
      sending: false,
      writeWindowAt: this.clock(),
      writtenInWindow: 0,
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
    // Rate limit: a window of keystrokes/pastes has a budget, so a runaway page cannot flood the terminal.
    const now = this.clock()
    if (now - s.writeWindowAt >= AI_LIMITS.writeWindowMs) {
      s.writeWindowAt = now
      s.writtenInWindow = 0
    }
    if (s.writtenInWindow + data.length > AI_LIMITS.writeBudgetChars) return false
    s.writtenInWindow += data.length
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
      autoMode: s.autoMode
    }
  }

  /** The visible screen of the live session, after the output received so far is parsed; null without a session. */
  async screen(): Promise<ScreenSnapshot | null> {
    const s = this.live
    if (!s || s.state !== 'running') return null
    await s.screen.settled()
    if (this.live !== s || s.state !== 'running') return null
    const lines = s.screen.lines()
    const reading = readScreen(lines)
    if (reading.autoMode) s.autoMode = true
    return { lines, reading, bracketedPaste: s.screen.bracketedPaste }
  }

  /** Current time of the manager's clock (so ages are computed against the same clock). */
  now(): number {
    return this.clock()
  }

  /**
   * Types one line the APP built (never text from the renderer) into the live session, in three steps that stay
   * one decision: (1) read the screen and ask `allow`; (2) type the text, as a bracketed paste when the program
   * asked for that mode (so its content is never read as key presses); (3) after a short pause read the screen
   * AGAIN, and only if `allow` still says yes press Enter. When it does not, Enter is NOT pressed and the typed
   * text is taken back out of the input box. Does not count as the user's typing; a key the user presses between
   * the steps also cancels the line.
   */
  async sendLine(text: string, allow: (reading: ScreenReading) => boolean): Promise<SendLineResult> {
    const s = this.live
    if (!s || s.state !== 'running') return { ok: false, reason: 'no_session', reading: null }
    if (text.length === 0 || hasLineBreakOrEscape(text))
      return { ok: false, reason: 'invalid', reading: null }
    if (s.sending) return { ok: false, reason: 'busy', reading: null }
    s.sending = true
    try {
      const before = await this.screen()
      if (!before) return { ok: false, reason: 'no_session', reading: null }
      if (!allow(before.reading)) return { ok: false, reason: 'refused', reading: before.reading }
      const inputMark = s.lastInputAt
      const typedAs = before.bracketedPaste ? `${PASTE_START}${text}${PASTE_END}` : text
      try {
        s.pty.write(typedAs)
      } catch {
        return { ok: false, reason: 'failed', reading: before.reading }
      }
      s.nudges += 1
      s.lastNudgeAt = this.clock()
      await new Promise<void>((r) => setTimeout(r, this.deps.enterDelayMs ?? 150))
      if (this.live !== s || s.state !== 'running') return { ok: false, reason: 'no_session', reading: null }
      const after = await this.screen()
      const typedByUser = s.lastInputAt !== inputMark
      if (!after || typedByUser || !allow(after.reading)) {
        try {
          s.pty.write(CLEAR_INPUT)
        } catch {
          /* gone */
        }
        return { ok: false, reason: typedByUser ? 'typed' : 'refused', reading: after?.reading ?? null }
      }
      try {
        s.pty.write('\r')
      } catch {
        return { ok: false, reason: 'failed', reading: after.reading }
      }
      return { ok: true }
    } finally {
      s.sending = false
    }
  }

  resize(sessionId: unknown, cols: unknown, rows: unknown): boolean {
    const s = this.ownLive(sessionId)
    if (!s || !isDim(cols, AI_LIMITS.cols) || !isDim(rows, AI_LIMITS.rows)) return false
    try {
      s.pty.resize(cols, rows)
      s.screen.resize(cols, rows)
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
    s.screen.write(data)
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
    s.screen.dispose()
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

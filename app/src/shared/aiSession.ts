import type { EmbeddedId } from './aiClients'
import type { AiResume, AiSettings } from './aiNudge'

/**
 * Types and limits of the in-app AI terminal, shared by the main process (pty owner), the preload
 * bridge and the renderer (xterm view). The renderer never sends a command, an argument or an
 * environment: only a client id, an optional first message and the keystrokes of a live session.
 */

export const AI_LIMITS = {
  /** Longest first message (characters, after cleaning). */
  initialPromptChars: 4000,
  /** Longest single write to the terminal; a larger paste is split into pieces of this size by the renderer. */
  writeChars: 16_384,
  /** Most characters the renderer may write per window (a paste is far below it; a runaway page is not). */
  writeBudgetChars: 400_000,
  writeWindowMs: 10_000,
  cols: { min: 2, max: 500 },
  rows: { min: 1, max: 200 },
  /** Output the main process keeps for a renderer that (re)connects. */
  replayBytes: 128 * 1024,
  /** Longest custom command line. */
  commandChars: 2000,
  /** Most arguments after the program name; more is refused, never cut off (the user must see all of them). */
  commandArgs: 24,
  /** The native confirmation of a custom command may open this often (ms). */
  commandConfirmGapMs: 10_000,
  /** Longest link the terminal may ask to open. */
  linkChars: 2000
} as const

export interface AiClientStatus {
  id: EmbeddedId
  name: string
  /** Can be started right now. */
  available: boolean
  /** Version (found binary) or the saved command line (custom); null when there is none. */
  detail: string | null
  /** Path of the found program, for display. */
  path: string | null
  /** Honest notes, e.g. a flag this version does not know and so is left out. */
  warnings: string[]
  /** Documentation source id (see SOURCES) that explains how to install a missing client. */
  installSourceId: string | null
}

export type AiEndReason = 'user' | 'exit' | 'crash' | 'app-quit'

export interface AiSessionInfo {
  id: string
  client: EmbeddedId
  clientName: string
  state: 'running' | 'ended'
  startedAt: number
  cols: number
  rows: number
  /** Why and how it ended (state 'ended'). */
  exitCode: number | null
  signal: number | null
  endReason: AiEndReason | null
  /** Last output (at most `replayBytes`) and the stream offset it ends at; see `AiDataEvent.end`. */
  replay: string
  replayEnd: number
  warnings: string[]
}

export interface AiStatus {
  clients: AiClientStatus[]
  session: AiSessionInfo | null
  settings: AiSettings
}

/** What the renderer may ask for when it starts a session: a client id, an optional first message, a run to continue. */
export interface AiStartRequest {
  client: EmbeddedId
  initialPrompt?: string
  resume?: AiResume
}

export type AiStartResult =
  | { ok: true; session: AiSessionInfo }
  | { ok: false; code: 'busy' | 'unavailable' | 'invalid' | 'failed'; message: string }

export type AiSaveCommandResult =
  { ok: true; commandLine: string } | { ok: false; cancelled?: boolean; message: string }

/**
 * A piece of terminal output covering stream offsets `start` to `end` (UTF-16 units since the session began).
 * A renderer that already holds the output up to offset N (the replay) keeps `data.slice(N - start)`.
 */
export interface AiDataEvent {
  sessionId: string
  data: string
  start: number
  end: number
}

export interface AiExitEvent {
  sessionId: string
  exitCode: number | null
  signal: number | null
  reason: AiEndReason
}

/** The first message is text for a person: no escape sequences or other control characters. */
export function cleanInitialPrompt(raw: unknown): string | null {
  if (typeof raw !== 'string') return null
  const text = Array.from(raw.replace(/\r\n?/g, '\n'))
    .filter((ch) => {
      const c = ch.codePointAt(0)!
      if (ch === '\n' || ch === '\t') return true
      return !(c < 0x20 || (c >= 0x7f && c <= 0x9f) || c === 0x2028 || c === 0x2029)
    })
    .join('')
    .trim()
  if (text === '' || text.length > AI_LIMITS.initialPromptChars) return null
  return text
}

export const isDim = (n: unknown, range: { min: number; max: number }): n is number =>
  typeof n === 'number' && Number.isInteger(n) && n >= range.min && n <= range.max

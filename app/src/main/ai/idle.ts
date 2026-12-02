import type { AiActivityState } from '../../shared/aiNudge'

/**
 * Is the AI program idle, busy, or is the user typing? Decided from facts the main process sees: when the
 * program last wrote, when the user last pressed a key, and the last lines of the terminal.
 *
 * The screen text is a HEURISTIC: a terminal program redraws its screen with cursor moves, so the raw output
 * is not the screen. Only two things are looked for in the tail, because they are what the real program shows:
 *   - a "busy" mark: the line with "esc to interrupt" that is on screen while it works;
 *   - an input prompt: the `>` / `❯` input box or its "? for shortcuts" hint.
 * Silence alone never counts as idle: without a visible prompt (a permission question, a start-up screen) the
 * program is treated as not ready to receive a line, and the app does not type into it.
 */

/** Removes escape sequences (CSI, OSC, single escapes) and control characters except newline. */
export function stripTerminalControls(raw: string): string {
  return (
    raw
      // OSC: ESC ] ... (BEL | ESC \)
      // eslint-disable-next-line no-control-regex
      .replace(/\u001b\][^\u0007\u001b]*(?:\u0007|\u001b\\)?/g, '')
      // CSI: ESC [ params final
      // eslint-disable-next-line no-control-regex
      .replace(/\u001b\[[0-?]*[ -/]*[@-~]/g, '')
      // other two-character escapes
      // eslint-disable-next-line no-control-regex
      .replace(/\u001b[@-Z\\-_()][0-9A-Za-z]?/g, '')
      .replace(/\r\n?/g, '\n')
      // eslint-disable-next-line no-control-regex
      .replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, '')
  )
}

const BUSY_RE = /(?:esc|ctrl\+c)\s*to\s*interrupt/gi
const PROMPT_RE = /^[\s│|┃╎]*(?:❯|›|>)(?:\s|$)|\?\s*for\s*shortcuts/gim

const lastIndexOfMatch = (text: string, re: RegExp): number => {
  let last = -1
  for (const m of text.matchAll(re)) last = m.index ?? last
  return last
}

/** Where (in the cleaned tail) the last busy mark and the last input prompt are; -1 when absent. */
function marks(raw: string): { busy: number; prompt: number } {
  const text = stripTerminalControls(raw)
  return { busy: lastIndexOfMatch(text, BUSY_RE), prompt: lastIndexOfMatch(text, PROMPT_RE) }
}

/** The last lines of the screen text, blank lines dropped (for tests and diagnostics). */
export function lastLines(raw: string, count = 14): string[] {
  return stripTerminalControls(raw)
    .split('\n')
    .map((l) => l.replace(/\s+$/, ''))
    .filter((l) => l.trim() !== '')
    .slice(-count)
}

/** A busy mark drawn AFTER the last input prompt: the program is working (an old mark before the prompt is stale). */
export function busyVisible(raw: string): boolean {
  const m = marks(raw)
  return m.busy >= 0 && m.busy > m.prompt
}

export function promptVisible(raw: string): boolean {
  return marks(raw).prompt >= 0
}

export interface IdleInput {
  /** ms since the program last wrote; null = never. */
  quietMs: number | null
  /** ms since the user last pressed a key; null = never. */
  typedMsAgo: number | null
  /** Raw tail of the output. */
  tail: string
  idleMs: number
  typingMs: number
}

export function classifyActivity(i: IdleInput): Exclude<AiActivityState, 'none'> {
  if (i.typedMsAgo !== null && i.typedMsAgo < i.typingMs) return 'typing'
  if (i.quietMs === null || i.quietMs < i.idleMs) return 'busy'
  if (busyVisible(i.tail)) return 'busy'
  return promptVisible(i.tail) ? 'idle' : 'busy'
}

import type { AiActivityState, AiDialogKind } from '../../shared/aiNudge'

/**
 * Is the AI program idle, busy, waiting for the user's answer, or is the user typing? Decided from facts the main
 * process sees: when the program last wrote, when the user last pressed a key, and the VISIBLE SCREEN (rows of a
 * terminal emulator, see `screen.ts`).
 *
 * The screen reading is a HEURISTIC with one rule: when unsure, never say "idle". A wrong "not idle" only delays a
 * nudge; a wrong "idle" would type a line and press Enter into a question (a permission, "trust this folder") and
 * could answer it. So:
 *   - `dialog`  a question/menu is on screen: a selection cursor on a numbered option (`❯ 1. Yes`), "Esc to cancel",
 *               "Enter to confirm", "(y/n)", "Do you want to", "Do you trust" ...
 *   - `working` the input box is on screen and a busy mark ("esc to interrupt") is too
 *   - `ready`   the input box is on screen (a rule, a `❯` line, a rule), no question, no busy mark
 *   - `unknown` anything else (start-up screens, an unrecognised screen): never treated as idle
 * Silence alone never makes it idle.
 */

export type ScreenKind = 'dialog' | 'working' | 'ready' | 'unknown'

export interface ScreenReading {
  kind: ScreenKind
  /** For `dialog`: what is asked ("trust this folder" is explained to the user in its own words). */
  dialog: AiDialogKind | null
  /** An input box (rule, `❯` line, rule) is on screen. */
  hasBox: boolean
  /** The footer says the program runs without asking ("auto mode on", "bypass permissions on"). */
  autoMode: boolean
}

const RULE_RE = /^\s*[─━—–-]{8,}\s*$/
const BOX_BORDER = '[\\s│|┃║╎]*'
/** The line of the input box: a prompt mark at the start. */
const PROMPT_LINE_RE = new RegExp(`^${BOX_BORDER}[❯›>](?:\\s|$)`)
/** A selected menu option: `❯ 1. Yes`. */
const MENU_CURSOR_RE = new RegExp(`^${BOX_BORDER}[❯›>]\\s*\\d+\\s*[.)]\\s*\\S`)
const OPTION_LINE_RE = new RegExp(`^${BOX_BORDER}(?:[❯›>]\\s*)?\\d+\\s*[.)]\\s*\\S`)

const STRONG_RES: readonly RegExp[] = [
  MENU_CURSOR_RE,
  /esc(?:ape)?\s*to\s*(?:cancel|exit|go\s*back)/i,
  /enter\s*to\s*(?:confirm|select|continue|submit)/i,
  /press\s*enter\s*to\s*(?:continue|confirm)/i,
  /[([]\s*y\s*\/\s*n\s*[)\]]/i,
  /yes,?\s*and\s*don.?t\s*ask\s*again/i,
  /don.?t\s*ask\s*again/i,
  new RegExp(`^${BOX_BORDER}(?:[❯›>]\\s*)?\\d+\\s*[.)]\\s*(?:yes|no)\\b`, 'i')
]
const WEAK_RES: readonly RegExp[] = [
  /do\s*you\s*want\s*to/i,
  /do\s*you\s*trust/i,
  /would\s*you\s*like\s*to/i,
  /trust\s*(?:this|the)\s*(?:folder|files|workspace|directory)/i,
  /\bpermission\b.*\?/i,
  /\ballow\b.*\?/i,
  /\bapprove\b.*\?/i
]
const TRUST_RE =
  /do\s*you\s*trust|trust\s*(?:this|the)\s*(?:folder|files|workspace|directory)|workspace\s*trust|safety\s*check|is\s*this\s*a\s*project\s*you/i
const BUSY_RE = /(?:esc|ctrl\+c)\s*to\s*interrupt/i
const AUTO_MODE_RE = /auto\s*mode\s*on|bypass\s*permissions\s*on|dangerously-skip-permissions/i

/** How many of the last non-blank rows are searched for a question. */
const SCAN_ROWS = 25
/** The spinner line (with its busy mark) is among this many non-blank rows above the input box. */
const SPINNER_ROWS_ABOVE = 2
/** A box holds at most this many rows between its rules (a long half-typed message wraps). */
const MAX_BOX_ROWS = 12

/** Rows of the last input box: index of its top rule and bottom rule, or null. */
function lastBox(lines: readonly string[]): { top: number; bottom: number } | null {
  for (let i = lines.length - 1; i >= 0; i--) {
    if (!RULE_RE.test(lines[i]!)) continue
    // `i` is a candidate bottom rule: look up for a prompt line, then the top rule.
    for (let p = i - 1; p >= 0 && i - p <= MAX_BOX_ROWS; p--) {
      const row = lines[p]!
      if (RULE_RE.test(row)) break
      if (PROMPT_LINE_RE.test(row)) {
        // the rows above the prompt line belong to the box only up to the top rule
        const top = p - 1
        if (top >= 0 && RULE_RE.test(lines[top]!)) return { top, bottom: i }
        break
      }
    }
  }
  return null
}

export function readScreen(rawLines: readonly string[]): ScreenReading {
  const lines = rawLines.map((l) => l.replace(/\u00a0/g, ' ').replace(/\s+$/, ''))
  const autoMode = lines.some((l) => AUTO_MODE_RE.test(l))
  const box = lastBox(lines)
  const nonBlank: number[] = []
  lines.forEach((l, i) => l.trim() !== '' && nonBlank.push(i))
  const scanFrom = nonBlank.length > SCAN_ROWS ? nonBlank[nonBlank.length - SCAN_ROWS]! : 0

  // Strong marks count anywhere in the recent rows; weak phrases only below the input box (an old reply that
  // quotes "Do you want to ..." above the box is not a question), or anywhere when there is no box.
  const weakFrom = box ? box.bottom + 1 : scanFrom
  const recent = lines.slice(scanFrom)
  const strong = recent.some((l) => STRONG_RES.some((re) => re.test(l)))
  const options = lines.slice(weakFrom).filter((l) => OPTION_LINE_RE.test(l)).length
  const weak = lines.slice(Math.max(weakFrom, scanFrom)).some((l) => WEAK_RES.some((re) => re.test(l)))
  if (strong || weak || options >= 2) {
    const trust = lines.slice(scanFrom).some((l) => TRUST_RE.test(l))
    return { kind: 'dialog', dialog: trust ? 'trust' : 'question', hasBox: box !== null, autoMode }
  }
  if (!box) return { kind: 'unknown', dialog: null, hasBox: false, autoMode }
  // The busy mark lives in the footer under the box, or (older versions) on the spinner line right above it.
  // An older one further up is part of the scrolled history, not the program's state.
  const above = nonBlank.filter((i) => i < box.top).slice(-SPINNER_ROWS_ABOVE)
  const busyFrom = above.length > 0 ? above[0]! : box.top
  const busy = lines.slice(busyFrom).some((l) => BUSY_RE.test(l))
  return { kind: busy ? 'working' : 'ready', dialog: null, hasBox: true, autoMode }
}

export interface IdleInput {
  /** ms since the program last wrote; null = never. */
  quietMs: number | null
  /** ms since the user last pressed a key; null = never. */
  typedMsAgo: number | null
  /** Visible rows of the program's screen. */
  lines: readonly string[]
  idleMs: number
  typingMs: number
}

export function classifyActivity(i: IdleInput): Exclude<AiActivityState, 'none'> {
  if (i.typedMsAgo !== null && i.typedMsAgo < i.typingMs) return 'typing'
  if (i.quietMs === null || i.quietMs < i.idleMs) return 'busy'
  switch (readScreen(i.lines).kind) {
    case 'dialog':
      return 'dialog'
    case 'ready':
      return 'idle'
    default:
      return 'busy'
  }
}

/**
 * "It is your turn" for the AI session inside the app.
 *
 * The AI program runs in a terminal the main process owns. When the line hands the turn to the AI
 * (waiting for the AI, or a stop the AI has to fix) after the USER did something in the app, the AI
 * does not know: nobody told it. The app tells it by typing one fixed English line into the terminal.
 *
 * The line is built here, from a validated id, and only in the main process: the renderer sends a run
 * id and nothing else, so it can never put text of its own into the terminal.
 */

/** Ids made by the daemon (`r_<hex>`, `p_<hex>`) and by the mock (`run<base36>`): letters, digits, `_` and `-`. */
const ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$/

export const isEntityId = (v: unknown): v is string => typeof v === 'string' && ID_RE.test(v)

/** The one-line message that gives the turn back to the AI. Fixed wording; the run id is the only variable. */
export function buildNudgeMessage(runId: string): string {
  if (!isEntityId(runId)) throw new Error('invalid run id')
  return `[cadai app] It is your turn again on run ${runId}: call line status, do the requested work, and continue.`
}

/** Tells the AI which run to continue (instead of starting a new one) and in which project. */
export function buildContinueContext(runId: string, projectId: string): string {
  if (!isEntityId(runId) || !isEntityId(projectId)) throw new Error('invalid id')
  return `[cadai app] Continue run ${runId} in project ${projectId}; do not create a new run.`
}

/** Says that the user has already put inputs (photos, files, text) into the run through the app. */
export function buildInputsContext(count: number): string {
  if (!Number.isInteger(count) || count < 1 || count > 10_000) throw new Error('invalid count')
  return `[cadai app] The user added ${count} ${count === 1 ? 'input' : 'inputs'} in the app: look at them with line view.`
}

/**
 * Attached to a start request when the app already has an open, unfinished run. The main process turns it
 * into the first message; `turn` adds the "your turn" line (used by "Yapay zekâyı başlat" on the waiting screen).
 */
export interface AiResume {
  runId: string
  projectId: string
  /** Inputs the run holds (0 or absent: not mentioned). */
  inputs?: number
  turn?: boolean
}

export function parseResume(raw: unknown): AiResume | null {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return null
  const r = raw as Record<string, unknown>
  if (Object.keys(r).some((k) => !['runId', 'projectId', 'inputs', 'turn'].includes(k))) return null
  if (!isEntityId(r.runId) || !isEntityId(r.projectId)) return null
  if (
    r.inputs !== undefined &&
    !(Number.isInteger(r.inputs) && (r.inputs as number) >= 0 && (r.inputs as number) <= 10_000)
  )
    return null
  if (r.turn !== undefined && typeof r.turn !== 'boolean') return null
  return {
    runId: r.runId,
    projectId: r.projectId,
    ...(r.inputs !== undefined ? { inputs: r.inputs as number } : {}),
    ...(r.turn !== undefined ? { turn: r.turn } : {})
  }
}

/** First message of a session: the context lines, then what the user wrote, then (optionally) the turn line. */
export function composeFirstMessage(userText: string | null, resume: AiResume | null): string | null {
  const parts: string[] = []
  if (resume) {
    parts.push(buildContinueContext(resume.runId, resume.projectId))
    if (resume.inputs && resume.inputs > 0) parts.push(buildInputsContext(resume.inputs))
  }
  if (userText) parts.push(userText)
  if (resume?.turn) parts.push(buildNudgeMessage(resume.runId))
  return parts.length > 0 ? parts.join('\n') : null
}

/** What the renderer may ask: a nudge for a run. `manual` = the user pressed "Devam ettir". */
export interface AiNudgeRequest {
  runId: string
  manual: boolean
}

export type AiNudgeResult =
  | { ok: true }
  | {
      ok: false
      code: 'invalid' | 'disabled' | 'no_session' | 'busy' | 'typing' | 'too_soon' | 'dialog' | 'failed'
    }

export function parseNudgeRequest(raw: unknown): AiNudgeRequest | null {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return null
  const r = raw as Record<string, unknown>
  if (Object.keys(r).some((k) => k !== 'runId' && k !== 'manual')) return null
  if (!isEntityId(r.runId) || typeof r.manual !== 'boolean') return null
  return { runId: r.runId, manual: r.manual }
}

/** The two switches in Ayarlar. Both default to on. */
export interface AiSettings {
  /** Type the "your turn" line by itself when the turn comes to the AI after the user's action. */
  autoResume: boolean
  /** Start the AI with only the app's tools loaded (fewer tokens per tool call). */
  lean: boolean
}

export const DEFAULT_AI_SETTINGS: AiSettings = { autoResume: true, lean: true }

/** Accepts only known boolean fields; anything else makes the whole patch invalid (null). */
export function parseSettingsPatch(raw: unknown): Partial<AiSettings> | null {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return null
  const out: Partial<AiSettings> = {}
  for (const [k, v] of Object.entries(raw)) {
    if ((k !== 'autoResume' && k !== 'lean') || typeof v !== 'boolean') return null
    out[k] = v
  }
  return Object.keys(out).length > 0 ? out : null
}

/** Timing of the idle detection and of the repeated nudges (milliseconds). Main process owns the numbers. */
export interface AiTiming {
  /** No output for this long (and the input prompt visible) = the AI is idle. */
  idleMs: number
  /** A key typed this recently = the user is typing: wait. */
  typingMs: number
  /** After nudge number i, wait gapsMs[i-1] before the next one; at most `1 + gapsMs.length` nudges per handoff. */
  gapsMs: number[]
  /** No output for this long while the line waits for the AI = "does not answer", whatever else is true. */
  staleMs: number
}

export const DEFAULT_TIMING: AiTiming = {
  idleMs: 4000,
  typingMs: 3000,
  gapsMs: [60_000, 180_000],
  staleMs: 120_000
}

/** `dialog`: the program shows a question or menu and waits for the USER's answer; the app never types then. */
export type AiActivityState = 'none' | 'busy' | 'idle' | 'typing' | 'dialog'

/** What the question is about: "trust this folder" is explained in its own words, anything else is "a question". */
export type AiDialogKind = 'trust' | 'question'

/** What the main process can tell about the live session. Ages are computed there (one clock). */
export interface AiActivity {
  running: boolean
  sessionId: string | null
  state: AiActivityState
  /** Milliseconds since the program last wrote anything; null without a session. */
  quietMs: number | null
  /** Milliseconds since the user last pressed a key in the terminal; null when never. */
  typedMsAgo: number | null
  /** Milliseconds since the session began. */
  ageMs: number | null
  /** Nudges the app typed into this session so far. */
  nudges: number
  /** Set while `state` is `dialog`. */
  dialog: AiDialogKind | null
  /** The program's footer said it runs without asking for approval (seen at any time in this session; a guess). */
  autoMode: boolean
  settings: AiSettings
  timing: AiTiming
}

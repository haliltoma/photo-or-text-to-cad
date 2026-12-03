import type { AiActivity, AiTiming } from '../../shared/aiNudge'
import type { Handoff, RunState } from './runState'

/**
 * When does the app type "it is your turn" into the AI's terminal? Pure decisions; the hook that calls them
 * (`useAutoResume`) owns the clock and the memory.
 *
 * A nudge is due when ALL of these hold:
 *  - the line is waiting for the AI, or stopped where the AI has to fix something, and the turn came to the AI
 *    because of something the user did in the app (an answer, a retry, a re-run, an accepted check), not because of
 *    the AI's own call;
 *  - the setting is on and a session is live;
 *  - the AI is idle (silent for a while, input prompt visible) and the user is not typing;
 *  - it is the first nudge for this handoff, or the previous one was sent long enough ago (gaps grow: 60 s, 180 s)
 *    and the handoff is still open. After the last one comes "exhausted": the screen says the AI does not answer.
 */

export interface NudgeMemory {
  /** `<run id>#<handoff seq>`; a new key starts a fresh count. */
  key: string | null
  sent: number
  lastSentAt: number | null
}

export const EMPTY_MEMORY: NudgeMemory = { key: null, sent: 0, lastSentAt: null }

/** The handoff that still applies to the run's current status, or null. */
export function openHandoff(run: RunState | null): Handoff | null {
  if (!run || !run.handoff) return null
  if (run.status !== run.handoff.status) return null
  return run.handoff
}

export const handoffKey = (runId: string, h: Handoff): string => `${runId}#${h.seq}`

/** Memory for this handoff (a different or no handoff gives a fresh one). */
export function memoryFor(memory: NudgeMemory, key: string | null): NudgeMemory {
  return key !== null && memory.key === key ? memory : { key, sent: 0, lastSentAt: null }
}

/** Most nudges per handoff: the first one and one after each gap. */
export const maxNudges = (timing: AiTiming): number => 1 + timing.gapsMs.length

export type NudgePlan = { action: 'none'; why: string } | { action: 'nudge' } | { action: 'exhausted' }

export interface PlanInput {
  now: number
  run: RunState | null
  activity: AiActivity | null
  memory: NudgeMemory
}

export function planNudge({ now, run, activity, memory }: PlanInput): NudgePlan {
  const handoff = openHandoff(run)
  if (!run || !handoff) return { action: 'none', why: 'no-handoff' }
  // Only something the USER did hands the turn over without the AI knowing; the AI's own call, or a stop with no
  // visible cause, leaves it to the AI's own `wait` (and to the honest status on screen).
  if (handoff.cause !== 'user') return { action: 'none', why: 'not-user-caused' }
  if (!activity || !activity.running) return { action: 'none', why: 'no-session' }
  if (!activity.settings.autoResume) return { action: 'none', why: 'setting-off' }
  const mem = memoryFor(memory, handoffKey(run.runId, handoff))
  const { gapsMs } = activity.timing
  const total = 1 + gapsMs.length
  if (mem.sent >= total) {
    const last = gapsMs[gapsMs.length - 1] ?? 0
    return mem.lastSentAt !== null && now - mem.lastSentAt >= last && activity.state === 'idle'
      ? { action: 'exhausted' }
      : { action: 'none', why: 'spent' }
  }
  if (activity.state === 'typing') return { action: 'none', why: 'user-typing' }
  // A question on the terminal waits for the USER: nothing is typed, and the panel says so.
  if (activity.state === 'dialog') return { action: 'none', why: 'dialog' }
  if (activity.state !== 'idle') return { action: 'none', why: 'busy' }
  if (mem.sent === 0) return { action: 'nudge' }
  const gap = gapsMs[mem.sent - 1] ?? 0
  return mem.lastSentAt !== null && now - mem.lastSentAt >= gap
    ? { action: 'nudge' }
    : { action: 'none', why: 'waiting-gap' }
}

/**
 * How the "waiting for the AI" screen describes the AI.
 *  - `no_session`   there is no live session
 *  - `working`      the terminal shows activity (output flowing, or the user typing)
 *  - `resuming`     idle, and the app has sent (or is about to send) the nudge
 *  - `idle`         idle and nothing is being done about it (setting off, or the AI's own call): a button is offered
 *  - `unresponsive` nudges used up, or silent for `staleMs` while the line waits: a clear warning, never quiet
 *  - `asking`       the terminal shows a question (permission, "trust this folder"): the USER has to answer it there
 */
export type AgentHealth = 'no_session' | 'working' | 'resuming' | 'idle' | 'unresponsive' | 'asking'

export interface HealthInput {
  activity: AiActivity | null
  run: RunState | null
  memory: NudgeMemory
  /** How long the line has waited for the AI, ms (0 when unknown). */
  waitedMs: number
  /** Nudges are used up (the planner said `exhausted`). */
  exhausted: boolean
}

export function agentHealth({ activity, run, memory, waitedMs, exhausted }: HealthInput): AgentHealth {
  if (!activity || !activity.running) return 'no_session'
  if (activity.state === 'dialog') return 'asking'
  const quiet = activity.quietMs ?? 0
  const stale = quiet >= activity.timing.staleMs && waitedMs >= activity.timing.staleMs
  if (activity.state === 'typing' || (activity.state === 'busy' && !stale)) return 'working'
  if (exhausted || stale) return 'unresponsive'
  const handoff = openHandoff(run)
  if (!handoff) return 'idle'
  const mem = memoryFor(memory, handoffKey(run!.runId, handoff))
  const automatic = activity.settings.autoResume && handoff.cause === 'user'
  return automatic || mem.sent > 0 ? 'resuming' : 'idle'
}

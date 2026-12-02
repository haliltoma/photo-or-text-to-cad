import type { AttemptRecord, Check, Question, StationId, WorkRequest } from '../api'
import { isDecisionQuestion } from './decisions'
import { freshDetail, type RunState } from './runState'

/** The attempt to show for a station: the latest one (it carries the newest evidence). */
export function latestAttempt(state: RunState, station: StationId): AttemptRecord | null {
  const detail = freshDetail(state)
  const attempts = detail?.stations.find((s) => s.id === station)?.attempts ?? []
  return attempts.length > 0 ? attempts[attempts.length - 1]! : null
}

/** First station that stops the line (failed or waiting for the user / for the AI), from events alone. */
export function haltedStation(state: RunState): StationId | null {
  if (state.status !== 'halted' && state.status !== 'waiting_user' && state.status !== 'waiting_agent')
    return null
  return (
    state.stations.find(
      (s) => s.status === 'failed' || s.status === 'waiting_user' || s.status === 'waiting_agent'
    )?.id ?? null
  )
}

export interface CheckGroups {
  /** Failed checks ("Kalan"), required first. */
  failed: Check[]
  /** Checks that could not be measured. Never counted as passed. */
  notChecked: Check[]
  passed: Check[]
}

export function groupChecks(checks: readonly Check[]): CheckGroups {
  const byRequired = (a: Check, b: Check): number => Number(b.required) - Number(a.required)
  return {
    failed: checks.filter((c) => c.status === 'failed').sort(byRequired),
    notChecked: checks.filter((c) => c.status === 'not_checked').sort(byRequired),
    passed: checks.filter((c) => c.status === 'passed')
  }
}

/** Required checks that did not pass: what blocks the gate (failed or not checked). */
export function blockingChecks(checks: readonly Check[]): Check[] {
  return checks.filter((c) => c.required && c.status !== 'passed')
}

export interface Blocking {
  station: StationId
  attempt: AttemptRecord
  checks: Check[]
  questions: readonly Question[]
  /** What the AI is asked for (status `waiting_agent`). */
  work: readonly WorkRequest[]
  error: string | null
  summary: string | null
}

/** What stops the line, or null when nothing does or the snapshot is not loaded/fresh yet. */
export function blocking(state: RunState): Blocking | null {
  const station = haltedStation(state)
  if (!station) return null
  const attempt = latestAttempt(state, station)
  if (!attempt) return null
  return {
    station,
    attempt,
    checks: attempt.gate ? blockingChecks(attempt.gate.checks) : [],
    questions: attempt.questions,
    work: attempt.work,
    error: attempt.error ?? null,
    summary: attempt.gate?.summary ?? null
  }
}

/** Latest GLB of a station that is still current (events drop superseded artifacts). */
export function currentGlb(state: RunState): { id: string; sha256: string } | null {
  const glbs = state.artifacts.filter((a) => a.kind === 'glb')
  const latest = glbs[glbs.length - 1]
  return latest ? { id: latest.id, sha256: latest.sha256 } : null
}

export function runDurationMs(state: RunState): number {
  return state.stations.reduce((sum, s) => sum + (s.durationMs ?? 0), 0)
}

/** When the line started waiting for the AI (the station's last finish), or null when it is not waiting. */
export function agentWaitingSince(state: RunState): string | null {
  if (state.status !== 'waiting_agent') return null
  return state.stations.find((s) => s.status === 'waiting_agent')?.finishedAt ?? null
}

/** The first open question that is the user's own decision (core `decisions.py`), or null. */
export function pendingDecision(state: RunState): { station: StationId; question: Question } | null {
  if (state.status !== 'waiting_user') return null
  const b = blocking(state)
  const q = b?.questions.find((x) => isDecisionQuestion(x.id))
  return b && q ? { station: b.station, question: q } : null
}

/**
 * After "Seçilenleri uygula" the feedback station stops ON PURPOSE (check `feedback.rerun`): the user only has to
 * run the right station again. Not a fault, so the screens show it calmly. Returns that station, or null.
 */
export function rerunNeeded(state: RunState): StationId | null {
  if (state.status !== 'halted') return null
  const found = blocking(state)?.checks.find((c) => c.id === 'feedback.rerun')
  return found ? (found.fix_station ?? 'printability') : null
}

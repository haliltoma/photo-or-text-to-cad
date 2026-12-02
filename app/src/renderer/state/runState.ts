import type {
  Artifact,
  Route,
  Run,
  RunEvent,
  RunStatus,
  RunSummary,
  StationId,
  StationStatus,
  WorkKind
} from '../api'
import { STATION_IDS } from './labels'

export interface StationView {
  id: StationId
  status: StationStatus
  /** Number of attempts started (never decreases; re-runs add to it). */
  attempts: number
  startedAt: string | null
  finishedAt: string | null
  durationMs: number | null
  error: string | null
  /** Attempts whose gate was evaluated (`gate_passed` is true/false); waiting rounds are not counted. */
  gateAttempts: number
  /** Of those, the ones whose gate failed. */
  failedGates: number
}

/** Work the AI handed in (`submission_added`). The content itself is not shown yet. */
export interface SubmissionView {
  seq: number
  at: string
  station: StationId | null
  /** Id of the `WorkRequest` it answers (daemon text: render as text only). */
  workId: string
  kind: WorkKind | null
  sizeBytes: number | null
  /** The stored submission (readable through the artifact endpoint even after the line was invalidated). */
  artifactId: string | null
  /** Version of this work id (1 = first hand-in). */
  version: number | null
}

export interface Progress {
  station: StationId
  message: string
  fraction: number | null
}

/**
 * The moment the line handed the turn to the AI: it stopped waiting for the AI's work (`waiting_agent`) or at a stop
 * the AI has to fix (`halted`). `cause` says who made it happen: `agent` = the AI's own call (it is inside its
 * `advance`/`wait` and will see the result), `user` = something the user did in the app (an answer, a retry, a
 * re-run, an accepted check), `unknown` = no sign either way (a plain start of the line, a run opened later).
 */
export interface Handoff {
  /** Event number of the status change; one handoff = one key for the "nudge once" rule. */
  seq: number
  at: string
  status: 'waiting_agent' | 'halted'
  cause: 'agent' | 'user' | 'unknown'
}

/** Invalidation reasons that come from the AI's own `advance` (the real core says `agent_work`, the mock `advance`). */
const AGENT_REASONS = new Set(['agent_work', 'advance'])

/**
 * Run state derived from the event log (one direction: events -> state). `detail` is the
 * last full `Run` snapshot fetched from the daemon; it only adds what events do not carry
 * (gate checks, questions) and is ignored while its `revision` is behind the events.
 */
export interface RunState {
  runId: string
  projectId: string | null
  status: RunStatus
  route: Route | null
  /** Highest `revision` seen in event payloads. */
  revision: number
  /** Highest contiguous event `seq` applied. */
  lastSeq: number
  /** Out-of-order events waiting for the gap to fill. */
  pending: Readonly<Record<number, RunEvent>>
  stations: readonly StationView[]
  artifacts: readonly Artifact[]
  /** Work handed in by the AI, oldest first (rebuilt from the event log, so it survives a reconnect). */
  submissions: readonly SubmissionView[]
  progress: Progress | null
  createdAt: string | null
  detail: Run | null
  /** Gate counts the daemon's summary reported (`gate_attempts` / `failed_gates`), when it does. */
  summaryGates: Readonly<Partial<Record<StationId, { gateAttempts: number; failedGates: number }>>> | null
  /** The last time the turn came to the AI; stays set after the AI works (the status says whether it still applies). */
  handoff: Handoff | null
  /** Who caused the status change that is being built up (set by an invalidation or a waiver, used by the next status event). */
  causeHint: 'agent' | 'user' | null
}

export type RunAction =
  { type: 'event'; event: RunEvent } | { type: 'detail'; run: Run } | { type: 'summary'; summary: RunSummary }

export function initialRunState(runId: string): RunState {
  return {
    runId,
    projectId: null,
    status: 'idle',
    route: null,
    revision: 0,
    lastSeq: 0,
    pending: {},
    stations: STATION_IDS.map((id) => ({
      id,
      status: 'pending',
      attempts: 0,
      startedAt: null,
      finishedAt: null,
      durationMs: null,
      error: null,
      gateAttempts: 0,
      failedGates: 0
    })),
    artifacts: [],
    submissions: [],
    progress: null,
    createdAt: null,
    detail: null,
    summaryGates: null,
    handoff: null,
    causeHint: null
  }
}

function patchStations(
  stations: readonly StationView[],
  ids: readonly StationId[],
  patch: (s: StationView) => StationView
): StationView[] {
  return stations.map((s) => (ids.includes(s.id) ? patch(s) : s))
}

const STATION_STATUS_SET: Record<StationStatus, true> = {
  pending: true,
  running: true,
  passed: true,
  passed_waived: true,
  failed: true,
  waiting_user: true,
  waiting_agent: true,
  skipped: true
}

const asStatus = (value: unknown): StationStatus | null =>
  typeof value === 'string' && Object.hasOwn(STATION_STATUS_SET, value) ? (value as StationStatus) : null

const WORK_KINDS: Record<WorkKind, true> = {
  design_brief: true,
  model_source: true,
  visual_verdict: true,
  other: true
}

function submissionFrom(state: RunState, event: RunEvent): SubmissionView {
  const p = event.payload
  const artifactId = typeof p.artifact_id === 'string' ? p.artifact_id : null
  const artifact =
    (p.artifact as Artifact | undefined) ?? state.artifacts.find((a) => a.id === artifactId) ?? null
  const size =
    typeof p.size_bytes === 'number'
      ? p.size_bytes
      : typeof artifact?.size_bytes === 'number'
        ? artifact.size_bytes
        : null
  return {
    seq: event.seq,
    at: event.at,
    station: event.station,
    workId: typeof p.work_id === 'string' ? p.work_id : '',
    kind: typeof p.kind === 'string' && Object.hasOwn(WORK_KINDS, p.kind) ? (p.kind as WorkKind) : null,
    sizeBytes: size,
    artifactId: artifactId ?? artifact?.id ?? null,
    version:
      typeof p.version === 'number'
        ? p.version
        : typeof artifact?.meta?.version === 'number'
          ? artifact.meta.version
          : null
  }
}

function gateOutcome(
  gatePassed: unknown,
  status: StationStatus | null
): { evaluated: boolean; failed: boolean } {
  if (typeof gatePassed === 'boolean') return { evaluated: true, failed: !gatePassed }
  if (gatePassed === undefined && (status === 'passed' || status === 'failed' || status === 'passed_waived'))
    return { evaluated: true, failed: status === 'failed' }
  return { evaluated: false, failed: false }
}

/** Applies one in-order event. */
function applyEvent(state: RunState, event: RunEvent): RunState {
  const payload = event.payload
  const revision =
    typeof payload.revision === 'number' ? Math.max(state.revision, payload.revision) : state.revision
  const base: RunState = { ...state, revision, lastSeq: event.seq }
  const station = event.station

  switch (event.type) {
    case 'run_created':
      return {
        ...base,
        createdAt: event.at,
        projectId: typeof payload.project_id === 'string' ? payload.project_id : base.projectId
      }
    case 'run_status': {
      const status = payload.status as RunStatus | undefined
      if (!status) return base
      if (status === 'waiting_agent' || status === 'halted') {
        const cause = base.causeHint ?? 'unknown'
        return {
          ...base,
          status,
          causeHint: null,
          handoff: { seq: event.seq, at: event.at, status, cause }
        }
      }
      // Any other status ends the build-up of a cause (a question for the user, completion, a new run of the line...).
      return { ...base, status, causeHint: status === 'running' ? base.causeHint : null }
    }
    case 'station_started': {
      if (!station) return base
      return {
        ...base,
        progress: null,
        stations: patchStations(base.stations, [station], (s) => ({
          ...s,
          status: 'running',
          attempts: Math.max(s.attempts, event.attempt ?? s.attempts + 1),
          startedAt: event.at,
          finishedAt: null,
          durationMs: null,
          error: null
        }))
      }
    }
    case 'station_progress': {
      if (!station) return base
      return {
        ...base,
        progress: {
          station,
          message: typeof payload.message === 'string' ? payload.message : '',
          fraction: typeof payload.fraction === 'number' ? payload.fraction : null
        }
      }
    }
    case 'station_finished': {
      if (!station) return base
      const willRetry = payload.will_retry === true
      const gated = gateOutcome(payload.gate_passed, asStatus(payload.status))
      const status: StationStatus = willRetry ? 'pending' : (asStatus(payload.status) ?? 'failed')
      return {
        ...base,
        progress: null,
        stations: patchStations(base.stations, [station], (s) => ({
          ...s,
          status,
          finishedAt: event.at,
          durationMs: s.startedAt ? Math.max(0, Date.parse(event.at) - Date.parse(s.startedAt)) : null,
          error: typeof payload.error === 'string' ? payload.error : null,
          // A gate verdict (true/false) marks a real attempt; waiting for the AI or the user and skips have none.
          // A daemon that sends no `gate_passed` at all is judged by the station status instead.
          gateAttempts: s.gateAttempts + (gated.evaluated ? 1 : 0),
          failedGates: s.failedGates + (gated.failed ? 1 : 0)
        }))
      }
    }
    case 'station_waived': {
      if (!station) return base
      // payload.status is passed_waived once every blocking check is accepted, else still failed.
      const status = asStatus(payload.status)
      return status
        ? {
            ...base,
            causeHint: 'user',
            stations: patchStations(base.stations, [station], (s) => ({ ...s, status }))
          }
        : base
    }
    case 'artifact_added': {
      const artifact = payload.artifact as Artifact | undefined
      if (!artifact || base.artifacts.some((a) => a.id === artifact.id)) return base
      return { ...base, artifacts: [...base.artifacts, artifact] }
    }
    case 'run_invalidated': {
      const reason = typeof payload.reason === 'string' ? payload.reason : null
      const causeHint: 'agent' | 'user' | null =
        reason === null ? null : AGENT_REASONS.has(reason) ? 'agent' : 'user'
      const ids = Array.isArray(payload.stations)
        ? payload.stations.filter(
            (x: unknown): x is StationId => typeof x === 'string' && STATION_IDS.includes(x as StationId)
          )
        : station
          ? [station]
          : []
      return {
        ...base,
        causeHint,
        progress: null,
        // The superseded attempts' artifacts are no longer "current"; the evidence stays on the daemon.
        artifacts: base.artifacts.filter((a) => !ids.includes(a.station)),
        stations: patchStations(base.stations, ids, (s) => ({
          ...s,
          status: 'pending',
          startedAt: null,
          finishedAt: null,
          durationMs: null,
          error: null
        }))
      }
    }
    case 'submission_added':
      return { ...base, submissions: [...base.submissions, submissionFrom(base, event)] }
    default: {
      // Compile-time only: a new `EventType` that is not handled above stops the build here. At run time an
      // event type from a newer daemon is ignored rather than crashing the reducer.
      const unhandled: never = event.type
      void unhandled
      return base
    }
  }
}

export function runReducer(state: RunState, action: RunAction): RunState {
  if (action.type === 'summary') {
    if (action.summary.run_id !== state.runId) return state
    const gates: Partial<Record<StationId, { gateAttempts: number; failedGates: number }>> = {}
    for (const s of action.summary.stations) {
      if (typeof s.gate_attempts === 'number' && typeof s.failed_gates === 'number')
        gates[s.id] = { gateAttempts: s.gate_attempts, failedGates: s.failed_gates }
    }
    return Object.keys(gates).length > 0 ? { ...state, summaryGates: gates } : state
  }
  if (action.type === 'detail') {
    const incoming = action.run
    if (incoming.id !== state.runId) return state
    // Stale snapshot (an older revision than the one we already hold): drop it.
    if (state.detail && incoming.revision < state.detail.revision) return state
    return { ...state, detail: incoming, route: incoming.route ?? state.route }
  }

  const { event } = action
  if (event.run_id !== state.runId) return state
  if (event.seq <= state.lastSeq) return state // duplicate / replayed
  if (event.seq > state.lastSeq + 1) {
    return { ...state, pending: { ...state.pending, [event.seq]: event } } // gap: wait
  }
  let next = applyEvent(state, event)
  // Drain buffered events that are now contiguous.
  for (;;) {
    const queued = next.pending[next.lastSeq + 1]
    if (!queued) break
    const { [queued.seq]: _used, ...rest } = next.pending
    next = applyEvent({ ...next, pending: rest }, queued)
  }
  return next
}

/** The detail snapshot, only when it is as new as the events (otherwise it is stale). */
export function freshDetail(state: RunState): Run | null {
  return state.detail && state.detail.revision >= state.revision ? state.detail : null
}

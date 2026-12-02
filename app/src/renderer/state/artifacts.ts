import type { Artifact } from '../api'
import type { RunState, StationView, SubmissionView } from './runState'
import { freshDetail } from './runState'

/** The newest artifact (events arrive in order) that satisfies `pred`. */
export function latestArtifact(run: RunState, pred: (a: Artifact) => boolean): Artifact | null {
  for (let i = run.artifacts.length - 1; i >= 0; i--) if (pred(run.artifacts[i]!)) return run.artifacts[i]!
  return null
}

const role = (a: Artifact): unknown => (a.meta as Record<string, unknown> | undefined)?.role

/** `brief.json` of the analysis station. */
export const briefArtifact = (run: RunState): Artifact | null =>
  latestArtifact(run, (a) => a.kind === 'design_brief')

/** `geometry.json` of the build station (measured bounding box, volume and features). */
export const geometryArtifact = (run: RunState): Artifact | null =>
  latestArtifact(run, (a) => a.kind === 'report' && a.station === 'build' && role(a) === 'geometry')

/** `delivery.json` of the deliver station. */
export const deliveryArtifact = (run: RunState): Artifact | null =>
  latestArtifact(run, (a) => a.kind === 'report' && a.station === 'deliver' && role(a) === 'delivery')

/** The analysis station is working or waiting and no brief exists yet. */
export const analysisPending = (run: RunState): boolean => {
  const s = run.stations.find((x) => x.id === 'analysis')
  return !!s && (s.status === 'running' || s.status === 'waiting_agent' || s.status === 'waiting_user')
}

/** The AI's newest verdict: the highest version of the `visual_verdict` work id. */
export function latestVerdictSubmission(run: RunState): SubmissionView | null {
  let best: SubmissionView | null = null
  for (const s of run.submissions) {
    if (s.workId !== 'visual_verdict' || !s.artifactId) continue
    if (
      !best ||
      (s.version ?? 0) > (best.version ?? 0) ||
      ((s.version ?? 0) === (best.version ?? 0) && s.seq > best.seq)
    )
      best = s
  }
  return best
}

export interface RenderSheets {
  overview: Artifact | null
  section: Artifact | null
  renderId: string | null
}

const metaOf = (a: Artifact): Record<string, unknown> => (a.meta ?? {}) as Record<string, unknown>

/**
 * The contact sheets the user should look at: the newest attempt's renders (optionally only those of `renderId`,
 * the render the verdict names). `matchesVerdict` is false when a verdict names a render we do not have.
 */
export function renderSheets(
  run: RunState,
  renderId: string | null = null
): RenderSheets & { matchesVerdict: boolean } {
  const all = run.artifacts.filter((a) => a.kind === 'render' && a.station === 'visual_verify')
  const named = renderId ? all.filter((a) => metaOf(a).render_id === renderId) : []
  const pool = named.length > 0 ? named : all
  const attempt = pool.reduce((m, a) => Math.max(m, a.attempt), 0)
  const mine = pool.filter((a) => a.attempt === attempt)
  const sheet = (name: string): Artifact | null => mine.findLast((a) => metaOf(a).sheet === name) ?? null
  const overview = sheet('overview') ?? mine.find((a) => metaOf(a).sheet === undefined) ?? null
  const section = sheet('section')
  const id = overview ?? section
  return {
    overview,
    section,
    renderId: id
      ? typeof metaOf(id).render_id === 'string'
        ? (metaOf(id).render_id as string)
        : null
      : null,
    matchesVerdict: !renderId || named.length > 0
  }
}

export interface AttemptStat {
  /** Attempts whose gate was evaluated. Waiting for the AI or the user is not an attempt. */
  attempts: number
  failed: number
  /** Rounds spent waiting for the AI or the user (not counted as attempts). */
  waits: number
}

/**
 * How many real attempts a station had. Preference: the daemon summary's own counters; else the attempt records
 * (gate evaluated); else what the events told (`gate_passed`).
 */
export function attemptStat(run: RunState, station: StationView): AttemptStat {
  const fromSummary = run.summaryGates?.[station.id]
  const records = freshDetail(run)?.stations.find((s) => s.id === station.id)?.attempts
  let attempts: number
  let failed: number
  if (fromSummary) {
    attempts = fromSummary.gateAttempts
    failed = fromSummary.failedGates
  } else if (records) {
    const evaluated = records.filter((a) => a.gate !== null && a.gate !== undefined)
    attempts = evaluated.length
    failed = evaluated.filter((a) => a.status === 'failed' || a.status === 'passed_waived').length
  } else {
    attempts = station.gateAttempts
    failed = station.failedGates
  }
  const waits = station.status === 'skipped' ? 0 : Math.max(0, station.attempts - attempts)
  return { attempts, failed, waits }
}

const reportOf = (run: RunState, station: Artifact['station'], r: string): Artifact | null =>
  latestArtifact(run, (a) => a.kind === 'report' && a.station === station && role(a) === r)

/** `printability.json` of the printability station. */
export const printabilityArtifact = (run: RunState): Artifact | null =>
  reportOf(run, 'printability', 'printability')
/** `printability_heatmap.json`: finding regions in the oriented model's millimetres. */
export const heatmapArtifact = (run: RunState): Artifact | null =>
  reportOf(run, 'printability', 'printability_heatmap')
/** `slice.json` of the slice station. */
export const sliceArtifact = (run: RunState): Artifact | null => reportOf(run, 'slice', 'slice')
/** `feedback.json` of the feedback station. */
export const feedbackArtifact = (run: RunState): Artifact | null => reportOf(run, 'feedback', 'feedback')

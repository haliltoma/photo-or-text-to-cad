import type { Check, Event, Run, StationId, WorkRequest } from '../src/renderer/api'
import { STATION_IDS } from '../src/renderer/state/labels'

let seq = 0
export const resetSeq = (): void => {
  seq = 0
}

export function ev(
  type: Event['type'],
  opts: {
    seq?: number
    station?: StationId
    attempt?: number
    payload?: Record<string, unknown>
    at?: string
    run?: string
  } = {}
): Event {
  seq = opts.seq ?? seq + 1
  return {
    seq,
    run_id: opts.run ?? 'r1',
    type,
    at: opts.at ?? '2026-01-01T00:00:00.000Z',
    station: opts.station ?? null,
    attempt: opts.attempt ?? null,
    payload: opts.payload ?? {}
  }
}

export const at = (s: number): string => new Date(Date.UTC(2026, 0, 1, 0, 0, s)).toISOString()

export function check(over: Partial<Check> & { id: string }): Check {
  return {
    label: over.id,
    status: 'passed',
    required: true,
    expected: null,
    actual: null,
    tolerance: null,
    unit: null,
    message: null,
    fix_hint: null,
    fix_station: null,
    waivable: false,
    ...over
  }
}

/** A snapshot of a run halted at `station` with the given checks. */
export function haltedRun(station: StationId, checks: Check[], revision = 10): Run {
  return {
    schema_version: 3,
    id: 'r1',
    project_id: 'p1',
    created_at: at(0),
    status: 'halted',
    route: 'parametric',
    revision,
    last_event_seq: 20,
    stations: STATION_IDS.map((id) => ({
      id,
      status:
        id === station
          ? 'failed'
          : STATION_IDS.indexOf(id) < STATION_IDS.indexOf(station)
            ? 'passed'
            : 'pending',
      attempts:
        id === station
          ? [
              {
                attempt: 1,
                started_at: at(1),
                finished_at: at(2),
                status: 'failed',
                gate: { checks, summary: 'gate failed' },
                questions: [],
                work: [],
                skipped_reason: null,
                error: null,
                artifact_ids: [],
                waivers: [],
                current: true
              }
            ]
          : []
    }))
  } as Run
}

/** A snapshot of a run waiting for Claude at `station` (status `waiting_agent`). */
export function agentRun(station: StationId, work: WorkRequest[], revision = 10): Run {
  const run = haltedRun(station, [], revision)
  const stations = run.stations.map((s) =>
    s.id === station
      ? {
          ...s,
          status: 'waiting_agent' as const,
          attempts: [
            {
              ...s.attempts[0]!,
              status: 'waiting_agent' as const,
              gate: null,
              work
            }
          ]
        }
      : s
  )
  return { ...run, status: 'waiting_agent', stations }
}

import { beforeEach, describe, expect, it } from 'vitest'
import { initialRunState, runReducer, freshDetail, type RunState } from '../../src/renderer/state/runState'
import { blocking, currentGlb, groupChecks, haltedStation } from '../../src/renderer/state/selectors'
import { at, check, ev, haltedRun, resetSeq } from '../helpers'

const apply = (state: RunState, ...events: ReturnType<typeof ev>[]): RunState =>
  events.reduce((s, event) => runReducer(s, { type: 'event', event }), state)

beforeEach(resetSeq)

const script = () => [
  ev('run_created', { payload: { project_id: 'p1', revision: 1 }, at: at(0) }),
  ev('station_started', { station: 'intake', attempt: 1, payload: { revision: 2 }, at: at(1) }),
  ev('run_status', { payload: { status: 'running', previous: 'idle', revision: 2 }, at: at(1) }),
  ev('station_progress', { station: 'intake', attempt: 1, payload: { message: 'adım 1', fraction: 0.5 } }),
  ev('station_finished', {
    station: 'intake',
    attempt: 1,
    payload: { status: 'passed', error: null, gate_passed: true, will_retry: false, revision: 3 },
    at: at(3)
  }),
  ev('station_started', { station: 'analysis', attempt: 1, payload: { revision: 4 }, at: at(4) }),
  ev('station_finished', {
    station: 'analysis',
    attempt: 1,
    payload: { status: 'failed', error: null, gate_passed: false, will_retry: false, revision: 5 },
    at: at(9)
  }),
  ev('run_status', { payload: { status: 'halted', previous: 'running', revision: 5 } })
]

describe('runReducer', () => {
  it('derives station status, attempts, durations and revision from events', () => {
    const s = apply(initialRunState('r1'), ...script())
    expect(s.status).toBe('halted')
    expect(s.revision).toBe(5)
    expect(s.lastSeq).toBe(8)
    expect(s.projectId).toBe('p1')
    expect(s.stations[0]).toMatchObject({ status: 'passed', attempts: 1, durationMs: 2000 })
    expect(s.stations[1]).toMatchObject({ status: 'failed', attempts: 1, durationMs: 5000 })
    expect(s.stations[2]).toMatchObject({ status: 'pending', attempts: 0 })
    expect(haltedStation(s)).toBe('analysis')
  })

  it('ignores duplicated events', () => {
    const events = script()
    const once = apply(initialRunState('r1'), ...events)
    const twice = apply(once, ...events)
    expect(twice).toBe(once)
    const doubled = apply(initialRunState('r1'), ...events.flatMap((e) => [e, e]))
    expect(doubled).toEqual(once)
  })

  it('buffers out-of-order events until the gap is filled', () => {
    const events = script()
    const shuffled = [
      events[2]!,
      events[0]!,
      events[4]!,
      events[1]!,
      events[3]!,
      events[7]!,
      events[6]!,
      events[5]!
    ]
    const early = apply(initialRunState('r1'), events[2]!, events[0]!)
    expect(early.lastSeq).toBe(1) // seq 3 waits for seq 2
    expect(Object.keys(early.pending)).toEqual(['3'])
    const s = apply(initialRunState('r1'), ...shuffled)
    expect(s).toEqual(apply(initialRunState('r1'), ...events))
  })

  it('ignores events of another run', () => {
    const s = apply(initialRunState('r1'), ev('run_created', { run: 'other', payload: { project_id: 'x' } }))
    expect(s.lastSeq).toBe(0)
  })

  it('a retry (invalidation + restart) resets the station and counts the attempt', () => {
    let s = apply(initialRunState('r1'), ...script())
    s = apply(
      s,
      ev('run_invalidated', {
        station: 'analysis',
        payload: { stations: STATIONS_FROM_ANALYSIS, reason: 'retry', revision: 6 }
      }),
      ev('run_status', { payload: { status: 'running', previous: 'halted', revision: 6 } }),
      ev('station_started', { station: 'analysis', attempt: 2, payload: { revision: 7 }, at: at(20) })
    )
    expect(s.status).toBe('running')
    expect(s.stations[1]).toMatchObject({ status: 'running', attempts: 2, durationMs: null })
    expect(haltedStation(s)).toBeNull()
  })

  it('will_retry returns the station to pending', () => {
    const s = apply(
      initialRunState('r1'),
      ev('station_started', { station: 'build', attempt: 1, at: at(1) }),
      ev('station_finished', {
        station: 'build',
        attempt: 1,
        payload: { status: 'failed', will_retry: true },
        at: at(2)
      })
    )
    expect(s.stations[3]!.status).toBe('pending')
  })

  it('station_waived marks the station "uyarıyla geçti" only when nothing remains', () => {
    const base = apply(initialRunState('r1'), ...script())
    const partial = apply(
      base,
      ev('station_waived', {
        station: 'analysis',
        payload: { status: 'failed', remaining: ['x'], revision: 6 }
      })
    )
    expect(partial.stations[1]!.status).toBe('failed')
    const done = apply(
      partial,
      ev('station_waived', {
        station: 'analysis',
        payload: { status: 'passed_waived', remaining: [], revision: 7 }
      })
    )
    expect(done.stations[1]!.status).toBe('passed_waived')
  })

  it('tracks current artifacts and drops superseded ones on invalidation', () => {
    const art = (id: string, station: 'build' | 'intake') => ({
      id,
      kind: 'glb' as const,
      path: 'a/b.glb',
      sha256: 'a'.repeat(64),
      size_bytes: 1,
      station,
      attempt: 1,
      meta: {}
    })
    let s = apply(initialRunState('r1'), ev('artifact_added', { payload: { artifact: art('g1', 'build') } }))
    s = apply(s, ev('artifact_added', { payload: { artifact: art('g1', 'build') } }))
    expect(s.artifacts).toHaveLength(1)
    expect(currentGlb(s)?.id).toBe('g1')
    s = apply(
      s,
      ev('run_invalidated', { station: 'build', payload: { stations: ['build', 'numeric_verify'] } })
    )
    expect(currentGlb(s)).toBeNull()
  })

  it('drops stale detail snapshots and treats a snapshot older than the events as not fresh', () => {
    const checks = [check({ id: 'a', status: 'failed', message: 'x' })]
    let s = apply(initialRunState('r1'), ...script()) // revision 5
    s = runReducer(s, { type: 'detail', run: haltedRun('analysis', checks, 4) })
    expect(freshDetail(s)).toBeNull() // behind the events
    expect(blocking(s)).toBeNull()
    s = runReducer(s, { type: 'detail', run: haltedRun('analysis', checks, 5) })
    expect(blocking(s)?.checks.map((c) => c.id)).toEqual(['a'])
    const newer = s
    s = runReducer(s, { type: 'detail', run: haltedRun('analysis', [], 3) }) // older than what we hold
    expect(s).toBe(newer)
  })
})

const STATIONS_FROM_ANALYSIS = [
  'analysis',
  'route',
  'build',
  'numeric_verify',
  'visual_verify',
  'mesh_prep',
  'printability',
  'slice',
  'feedback',
  'deliver'
]

describe('groupChecks', () => {
  it('keeps failed, not_checked and passed apart; not_checked is never passed', () => {
    const g = groupChecks([
      check({ id: 'p' }),
      check({ id: 'u', status: 'not_checked', message: 'm' }),
      check({ id: 'f', status: 'failed', message: 'm', required: false }),
      check({ id: 'f2', status: 'failed', message: 'm' })
    ])
    expect(g.failed.map((c) => c.id)).toEqual(['f2', 'f'])
    expect(g.notChecked.map((c) => c.id)).toEqual(['u'])
    expect(g.passed.map((c) => c.id)).toEqual(['p'])
  })
})

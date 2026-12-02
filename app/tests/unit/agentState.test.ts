import { beforeEach, describe, expect, it } from 'vitest'
import { initialRunState, runReducer, type RunState } from '../../src/renderer/state/runState'
import { agentWaitingSince, blocking, haltedStation } from '../../src/renderer/state/selectors'
import {
  RUN_STATUS_TEXT,
  STATION_STATUS_TEXT,
  WORK_KIND_TEXT,
  workKindText
} from '../../src/renderer/state/labels'
import { agentRun, at, ev, resetSeq } from '../helpers'

const apply = (state: RunState, ...events: ReturnType<typeof ev>[]): RunState =>
  events.reduce((s, event) => runReducer(s, { type: 'event', event }), state)

beforeEach(resetSeq)

const waitingEvents = () => [
  ev('station_started', { station: 'analysis', attempt: 1, payload: { revision: 2 }, at: at(1) }),
  ev('station_finished', {
    station: 'analysis',
    attempt: 1,
    payload: { status: 'waiting_agent', error: null, will_retry: false, revision: 3 },
    at: at(4)
  }),
  ev('run_status', { payload: { status: 'waiting_agent', previous: 'running', revision: 3 } })
]

const WORK = [{ id: 'brief', kind: 'design_brief' as const, instructions: 'Submit the brief as JSON.' }]

describe('waiting_agent in the event-derived state', () => {
  it('turns the station and the run into waiting_agent, and tells when the wait began', () => {
    const s = apply(initialRunState('r1'), ...waitingEvents())
    expect(s.status).toBe('waiting_agent')
    expect(s.stations.find((x) => x.id === 'analysis')!.status).toBe('waiting_agent')
    expect(haltedStation(s)).toBe('analysis')
    expect(agentWaitingSince(s)).toBe(at(4)) // the station's finish time = the wait counter's start
  })

  it('has no wait start while the run is in any other status', () => {
    expect(agentWaitingSince(initialRunState('r1'))).toBeNull()
  })

  it('exposes what Claude is asked for through the snapshot', () => {
    let s = apply(initialRunState('r1'), ...waitingEvents())
    expect(blocking(s)).toBeNull() // snapshot not loaded yet: the dock shows a skeleton
    s = runReducer(s, { type: 'detail', run: agentRun('analysis', WORK, 3) })
    expect(blocking(s)!.work).toEqual(WORK)
    expect(blocking(s)!.station).toBe('analysis')
  })

  it('collects submissions from submission_added (rebuilt on replay), oldest first', () => {
    const s = apply(
      initialRunState('r1'),
      ...waitingEvents(),
      ev('artifact_added', {
        station: 'analysis',
        payload: {
          artifact: {
            id: 'a1',
            kind: 'submission',
            path: 'submissions/s1.txt',
            sha256: '0'.repeat(64),
            size_bytes: 2048,
            station: 'analysis',
            attempt: 1,
            meta: {}
          }
        }
      }),
      ev('submission_added', {
        station: 'analysis',
        at: at(9),
        payload: { work_id: 'brief', kind: 'design_brief', artifact_id: 'a1', revision: 4 }
      }),
      ev('submission_added', {
        station: 'analysis',
        at: at(12),
        payload: { work_id: 'brief', size_bytes: 10, revision: 5 }
      })
    )
    expect(s.submissions).toHaveLength(2)
    expect(s.submissions[0]).toMatchObject({
      station: 'analysis',
      workId: 'brief',
      kind: 'design_brief',
      sizeBytes: 2048, // from the artifact the event points at
      at: at(9)
    })
    expect(s.submissions[1]).toMatchObject({ kind: null, sizeBytes: 10 })
    expect(s.artifacts.some((a) => a.kind === 'submission')).toBe(true)
  })

  it('survives a payload it does not understand and an event type it does not know', () => {
    const s = apply(
      initialRunState('r1'),
      ev('submission_added', {
        station: 'analysis',
        payload: { work_id: 42, kind: 'nonsense', size_bytes: 'x' }
      }),
      { ...ev('run_created'), type: 'from_the_future' } as unknown as ReturnType<typeof ev>
    )
    expect(s.submissions[0]).toMatchObject({ workId: '', kind: null, sizeBytes: null })
    expect(s.lastSeq).toBe(2)
  })
})

describe('labels cover waiting_agent', () => {
  it('has Turkish texts for the station and run status and for every work kind', () => {
    expect(STATION_STATUS_TEXT.waiting_agent).toBe('Yapay zekâ bekleniyor')
    expect(RUN_STATUS_TEXT.waiting_agent).toBe('Yapay zekâ bekleniyor')
    expect(WORK_KIND_TEXT).toEqual({
      design_brief: 'Tasarım özeti',
      model_source: 'Model kaynağı',
      visual_verdict: 'Görsel değerlendirme',
      other: 'Diğer iş'
    })
    expect(workKindText('something_new')).toBe('Diğer iş')
  })
})

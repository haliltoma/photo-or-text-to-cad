import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DEFAULT_TIMING, type AiActivity, type AiActivityState } from '../../src/shared/aiNudge'
import type { RunEvent } from '../../src/renderer/api'
import {
  EMPTY_MEMORY,
  type NudgeMemory,
  agentHealth,
  handoffKey,
  memoryFor,
  openHandoff,
  planNudge
} from '../../src/renderer/state/nudgePlanner'
import { type RunState, initialRunState, runReducer } from '../../src/renderer/state/runState'

const REAL_EVENTS: RunEvent[] = readFileSync(join(__dirname, '../fixtures/user-session-events.jsonl'), 'utf8')
  .split('\n')
  .filter(Boolean)
  .map((l) => JSON.parse(l) as RunEvent)

const RUN_ID = REAL_EVENTS[0]!.run_id

function replay(events: readonly RunEvent[], upTo = Infinity): RunState {
  let state = initialRunState(RUN_ID)
  for (const e of events) if (e.seq <= upTo) state = runReducer(state, { type: 'event', event: e })
  return state
}

let seqCounter = 0
const ev = (type: string, payload: Record<string, unknown>, station: string | null = 'analysis'): RunEvent =>
  ({
    seq: ++seqCounter,
    run_id: 'run_x',
    type,
    at: '2026-12-02T10:00:00.000Z',
    station,
    attempt: null,
    payload
  }) as RunEvent
/** Applies one more event right after the last one the state has seen. */
const step = (
  state: RunState,
  type: string,
  payload: Record<string, unknown>,
  station: string | null = null
): RunState =>
  runReducer(state, {
    type: 'event',
    event: { ...ev(type, payload, station), run_id: state.runId, seq: state.lastSeq + 1 }
  })
const stateFrom = (events: RunEvent[]): RunState => {
  seqCounter = 0
  let s = initialRunState('run_x')
  for (const e of events) s = runReducer(s, { type: 'event', event: { ...e, seq: ++seqCounter } })
  return s
}

describe("who handed the turn to the AI (replaying the real log of the user's session)", () => {
  it('the first stop for the AI came from a plain start of the line: unknown cause', () => {
    const s = replay(REAL_EVENTS, 8)
    expect(s.status).toBe('waiting_agent')
    expect(s.handoff).toMatchObject({ seq: 8, status: 'waiting_agent', cause: 'unknown' })
  })

  it("after the user answered in the app (seq 15 -> 19) the turn is the AI's and the cause is the user", () => {
    const s = replay(REAL_EVENTS, 19)
    expect(s.status).toBe('waiting_agent')
    expect(s.handoff).toMatchObject({ seq: 19, status: 'waiting_agent', cause: 'user' })
    expect(openHandoff(s)).toBe(s.handoff)
  })

  it("the AI's own submission and advance (seq 9 -> 14) ended at a question for the user: no AI handoff from it", () => {
    const s = replay(REAL_EVENTS, 14)
    expect(s.status).toBe('waiting_user')
    expect(openHandoff(s)?.seq).toBeUndefined() // the old handoff (seq 8) does not apply to a waiting_user run
  })

  it('once the run is cancelled the handoff no longer applies', () => {
    const s = replay(REAL_EVENTS)
    expect(s.status).toBe('cancelled')
    expect(openHandoff(s)).toBeNull()
  })

  it("an AI advance that ends at the next waiting stop is the AI's own doing", () => {
    const s = stateFrom([
      ev('run_invalidated', { reason: 'agent_work', stations: ['build'] }),
      ev('run_status', { status: 'running' }, null),
      ev('run_status', { status: 'waiting_agent' }, null)
    ])
    expect(s.handoff?.cause).toBe('agent')
  })

  it("a retry, a re-run and an accepted check after a stop are the user's doing", () => {
    for (const reason of ['retry', 'rerun_from']) {
      const s = stateFrom([
        ev('run_invalidated', { reason, stations: ['build'] }),
        ev('run_status', { status: 'running' }, null),
        ev('run_status', { status: 'halted' }, null)
      ])
      expect(s.handoff).toMatchObject({ status: 'halted', cause: 'user' })
    }
    const waived = stateFrom([
      ev('station_waived', { status: 'failed' }),
      ev('run_status', { status: 'halted' }, null)
    ])
    expect(waived.handoff?.cause).toBe('user')
  })

  it('a cause does not leak into the next stop', () => {
    const s = stateFrom([
      ev('run_invalidated', { reason: 'answer', stations: ['analysis'] }),
      ev('run_status', { status: 'running' }, null),
      ev('run_status', { status: 'waiting_agent' }, null),
      ev('run_status', { status: 'running' }, null),
      ev('run_status', { status: 'halted' }, null)
    ])
    expect(s.handoff).toMatchObject({ status: 'halted', cause: 'unknown' })
  })
})

// ------------------------------------------------------------------------------------------------ the decision

const idle = (over: Partial<AiActivity> = {}, state: AiActivityState = 'idle'): AiActivity => ({
  running: true,
  sessionId: 's1',
  state,
  quietMs: 5000,
  typedMsAgo: null,
  ageMs: 100_000,
  nudges: 0,
  dialog: state === 'dialog' ? 'question' : null,
  autoMode: false,
  settings: { autoResume: true, lean: true },
  timing: DEFAULT_TIMING,
  ...over
})

const userTurn = (): RunState =>
  stateFrom([
    ev('run_invalidated', { reason: 'answer', stations: ['analysis'] }),
    ev('run_status', { status: 'running' }, null),
    ev('run_status', { status: 'waiting_agent' }, null)
  ])

describe('planNudge', () => {
  const run = userTurn()
  const key = handoffKey(run.runId, run.handoff!)
  const mem = (sent: number, lastSentAt: number | null): NudgeMemory => ({ key, sent, lastSentAt })

  it('first time, idle, the user caused it: nudge', () => {
    expect(planNudge({ now: 0, run, activity: idle(), memory: EMPTY_MEMORY })).toEqual({ action: 'nudge' })
  })

  it('never while the AI works (output flowing); it is nudged once it has gone idle with the turn still its own', () => {
    expect(planNudge({ now: 0, run, activity: idle({}, 'busy'), memory: EMPTY_MEMORY })).toMatchObject({
      action: 'none',
      why: 'busy'
    })
    expect(planNudge({ now: 9000, run, activity: idle({}, 'idle'), memory: EMPTY_MEMORY })).toEqual({
      action: 'nudge'
    })
  })

  it('waits while the user is typing, then nudges', () => {
    expect(
      planNudge({ now: 0, run, activity: idle({ typedMsAgo: 500 }, 'typing'), memory: EMPTY_MEMORY })
    ).toMatchObject({
      action: 'none',
      why: 'user-typing'
    })
    expect(planNudge({ now: 4000, run, activity: idle(), memory: EMPTY_MEMORY })).toEqual({ action: 'nudge' })
  })

  it('a question on the terminal: never a nudge, whatever the clock says', () => {
    for (const now of [0, 4000, 600_000]) {
      expect(planNudge({ now, run, activity: idle({}, 'dialog'), memory: EMPTY_MEMORY })).toEqual({
        action: 'none',
        why: 'dialog'
      })
    }
  })

  it("not when the AI's own call caused the stop, nor when the cause is unknown", () => {
    const agent = stateFrom([
      ev('run_invalidated', { reason: 'agent_work', stations: ['build'] }),
      ev('run_status', { status: 'running' }, null),
      ev('run_status', { status: 'waiting_agent' }, null)
    ])
    expect(planNudge({ now: 0, run: agent, activity: idle(), memory: EMPTY_MEMORY })).toMatchObject({
      action: 'none'
    })
    const unknown = stateFrom([ev('run_status', { status: 'waiting_agent' }, null)])
    expect(planNudge({ now: 0, run: unknown, activity: idle(), memory: EMPTY_MEMORY })).toMatchObject({
      action: 'none'
    })
  })

  it('not with the setting off, without a session, or when the run no longer waits', () => {
    const off = idle({ settings: { autoResume: false, lean: true } })
    expect(planNudge({ now: 0, run, activity: off, memory: EMPTY_MEMORY })).toMatchObject({
      why: 'setting-off'
    })
    expect(planNudge({ now: 0, run, activity: null, memory: EMPTY_MEMORY })).toMatchObject({
      why: 'no-session'
    })
    expect(
      planNudge({ now: 0, run, activity: idle({ running: false }, 'none'), memory: EMPTY_MEMORY })
    ).toMatchObject({
      why: 'no-session'
    })
    const moved = step(run, 'run_status', { status: 'running' })
    expect(planNudge({ now: 0, run: moved, activity: idle(), memory: EMPTY_MEMORY })).toMatchObject({
      why: 'no-handoff'
    })
  })

  it('at most one nudge per handoff until the gap (60 s) has passed, then a second, then a third after 180 s', () => {
    expect(planNudge({ now: 59_999, run, activity: idle(), memory: mem(1, 0) })).toMatchObject({
      why: 'waiting-gap'
    })
    expect(planNudge({ now: 60_000, run, activity: idle(), memory: mem(1, 0) })).toEqual({ action: 'nudge' })
    expect(planNudge({ now: 60_000 + 179_999, run, activity: idle(), memory: mem(2, 60_000) })).toMatchObject(
      {
        why: 'waiting-gap'
      }
    )
    expect(planNudge({ now: 60_000 + 180_000, run, activity: idle(), memory: mem(2, 60_000) })).toEqual({
      action: 'nudge'
    })
  })

  it('after the third nudge it never sends a fourth: "exhausted" once the last gap passed with the AI still idle', () => {
    expect(planNudge({ now: 250_000, run, activity: idle(), memory: mem(3, 240_000) })).toMatchObject({
      why: 'spent'
    })
    expect(planNudge({ now: 240_000 + 180_000, run, activity: idle(), memory: mem(3, 240_000) })).toEqual({
      action: 'exhausted'
    })
    // the AI is working after the last nudge: not exhausted, not another nudge
    expect(
      planNudge({ now: 500_000, run, activity: idle({}, 'busy'), memory: mem(3, 240_000) })
    ).toMatchObject({
      action: 'none'
    })
  })

  it('a new handoff starts a fresh count', () => {
    const next = step(
      step(run, 'run_invalidated', { reason: 'answer', stations: ['analysis'] }, 'analysis'),
      'run_status',
      { status: 'running' }
    )
    const again = step(next, 'run_status', { status: 'waiting_agent' })
    const k2 = handoffKey(again.runId, again.handoff!)
    expect(k2).not.toBe(key)
    expect(memoryFor(mem(3, 1), k2)).toEqual({ key: k2, sent: 0, lastSentAt: null })
    expect(planNudge({ now: 0, run: again, activity: idle(), memory: mem(3, 1) })).toEqual({
      action: 'nudge'
    })
  })

  it('timing comes from the main process: shorter gaps and a different number of nudges are honoured', () => {
    const fast = idle({ timing: { ...DEFAULT_TIMING, gapsMs: [1000] } })
    expect(planNudge({ now: 1000, run, activity: fast, memory: mem(1, 0) })).toEqual({ action: 'nudge' })
    expect(planNudge({ now: 1500, run, activity: fast, memory: mem(2, 1000) })).toMatchObject({
      why: 'spent'
    })
    expect(planNudge({ now: 1000 + 1000, run, activity: fast, memory: mem(2, 1000) })).toEqual({
      action: 'exhausted'
    })
  })
})

describe('agentHealth: what the waiting screen may say', () => {
  const run = userTurn()
  const key = handoffKey(run.runId, run.handoff!)
  const base = { run, memory: EMPTY_MEMORY, waitedMs: 5000, exhausted: false }

  it('no session', () => {
    expect(agentHealth({ ...base, activity: null })).toBe('no_session')
    expect(agentHealth({ ...base, activity: idle({ running: false }, 'none') })).toBe('no_session')
  })

  it('output flowing, or the user typing: working', () => {
    expect(agentHealth({ ...base, activity: idle({ quietMs: 300 }, 'busy') })).toBe('working')
    expect(agentHealth({ ...base, activity: idle({ typedMsAgo: 100 }, 'typing') })).toBe('working')
  })

  it('idle with the nudge on its way or sent: "devam ettiriliyor"', () => {
    expect(agentHealth({ ...base, activity: idle() })).toBe('resuming')
    expect(agentHealth({ ...base, activity: idle(), memory: { key, sent: 1, lastSentAt: 0 } })).toBe(
      'resuming'
    )
  })

  it('idle and nobody does anything about it (setting off): idle, with a button; never "resuming"', () => {
    const off = idle({ settings: { autoResume: false, lean: true } })
    expect(agentHealth({ ...base, activity: off })).toBe('idle')
  })

  it('a question on the terminal is "asking", before stale or exhausted', () => {
    const asking = idle({ quietMs: 500_000 }, 'dialog')
    expect(agentHealth({ ...base, activity: asking, waitedMs: 600_000 })).toBe('asking')
    expect(agentHealth({ ...base, activity: asking, exhausted: true })).toBe('asking')
  })

  it('nudges used up: does not answer', () => {
    expect(agentHealth({ ...base, activity: idle(), exhausted: true })).toBe('unresponsive')
  })

  it('more than 2 minutes of waiting with no terminal activity is never quiet, whatever the setting', () => {
    const off = idle({ settings: { autoResume: false, lean: true }, quietMs: 121_000 })
    expect(agentHealth({ ...base, activity: off, waitedMs: 121_000 })).toBe('unresponsive')
    // silent but waited less than 2 minutes: not yet
    expect(agentHealth({ ...base, activity: off, waitedMs: 30_000 })).toBe('idle')
    // the AI works (output within the last seconds): even after 10 minutes of waiting it is "working"
    expect(agentHealth({ ...base, activity: idle({ quietMs: 800 }, 'busy'), waitedMs: 600_000 })).toBe(
      'working'
    )
    // "busy" because no prompt is on screen, silent for over 2 minutes: also reported
    expect(agentHealth({ ...base, activity: idle({ quietMs: 200_000 }, 'busy'), waitedMs: 300_000 })).toBe(
      'unresponsive'
    )
  })
})

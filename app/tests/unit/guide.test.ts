import { describe, expect, it } from 'vitest'
import type { Project } from '../../src/renderer/api'
import { NO_AGENT } from '../../src/renderer/state/agentPresence'
import {
  GUIDE_STORAGE_KEY,
  INITIAL_GUIDE,
  NO_FACTS,
  applyFacts,
  deriveFacts,
  guideForcedOff,
  guideReducer,
  initialModel,
  isAllDone,
  loadGuideState,
  markDone,
  markUndone,
  nextStep,
  parseGuideState,
  progress,
  saveGuideState,
  serializeGuideState,
  shouldAutoOpen,
  stepStatus
} from '../../src/renderer/state/guide'
import { STEP_IDS } from '../../src/renderer/state/guideText'
import { initialRunState } from '../../src/renderer/state/runState'
import { withGuideSetting } from '../../src/main/guideSetting'

const project = (id: string, runs: string[]): Project => ({ id, name: id, run_ids: runs }) as Project
const app = (over: Partial<Parameters<typeof deriveFacts>[0]> = {}) => ({
  agent: NO_AGENT,
  run: null,
  projects: [],
  projectId: null,
  agentRun: null,
  ...over
})
const runWith = (status: string, analysis?: string) => {
  const run = initialRunState('r1')
  return {
    ...run,
    status,
    stations: run.stations.map((s) => (s.id === 'analysis' && analysis ? { ...s, status: analysis } : s))
  } as typeof run
}

describe('facts come from the app state', () => {
  it('nothing yet: no step is true', () => {
    expect(deriveFacts(app())).toEqual(NO_FACTS)
  })
  it('an attached AI client = connected', () => {
    expect(deriveFacts(app({ agent: { connected: true, name: null, lastSeenAt: null } })).connected).toBe(
      true
    )
  })
  it('a project with only its idle first run is not "a run was started"', () => {
    const f = deriveFacts(app({ projects: [project('p', ['r1'])], projectId: 'p', run: runWith('idle') }))
    expect(f.runStarted).toBe(false)
  })
  it('a run past idle, a second run, another project with runs, or an offer from the AI all count', () => {
    expect(
      deriveFacts(app({ projects: [project('p', ['r1'])], projectId: 'p', run: runWith('running') }))
        .runStarted
    ).toBe(true)
    expect(
      deriveFacts(app({ projects: [project('p', ['r1', 'r2'])], projectId: 'p', run: runWith('idle') }))
        .runStarted
    ).toBe(true)
    expect(
      deriveFacts(app({ projects: [project('p', []), project('q', ['x'])], projectId: 'p' })).runStarted
    ).toBe(true)
    expect(deriveFacts(app({ agentRun: { projectId: 'q', runId: 'x', projectName: 'q' } })).runStarted).toBe(
      true
    )
  })
  it('brief approved = the analysis station passed (also with a warning)', () => {
    expect(deriveFacts(app({ run: runWith('running', 'running') })).briefApproved).toBe(false)
    expect(deriveFacts(app({ run: runWith('running', 'waiting_user') })).briefApproved).toBe(false)
    expect(deriveFacts(app({ run: runWith('running', 'passed') })).briefApproved).toBe(true)
    expect(deriveFacts(app({ run: runWith('running', 'passed_waived') })).briefApproved).toBe(true)
  })
  it('delivered = the run is completed', () => {
    expect(deriveFacts(app({ run: runWith('running') })).delivered).toBe(false)
    expect(deriveFacts(app({ run: runWith('completed') })).delivered).toBe(true)
  })
})

describe('steps', () => {
  it('start: step 1 is next, the rest are todo, 0/7', () => {
    expect(nextStep(INITIAL_GUIDE)).toBe('what')
    expect(STEP_IDS.map((id) => stepStatus(INITIAL_GUIDE, id))).toEqual([
      'next',
      'todo',
      'todo',
      'todo',
      'todo',
      'todo',
      'todo'
    ])
    expect(progress(INITIAL_GUIDE)).toEqual({ done: 0, total: 7 })
  })
  it('facts tick the matching auto steps only; the info steps need a hand', () => {
    const s = applyFacts(INITIAL_GUIDE, {
      connected: true,
      runStarted: true,
      briefApproved: false,
      delivered: false,
      printerReady: false
    })
    expect(s.done).toEqual({ connect: 'auto', ask: 'auto' })
    expect(nextStep(s)).toBe('what')
  })
  it('a ticked step stays ticked when the fact goes away', () => {
    const on = applyFacts(INITIAL_GUIDE, { ...NO_FACTS, connected: true })
    expect(applyFacts(on, NO_FACTS).done.connect).toBe('auto')
  })
  it('no change returns the same object (no needless renders)', () => {
    expect(applyFacts(INITIAL_GUIDE, NO_FACTS)).toBe(INITIAL_GUIDE)
  })
  it('by hand: tick, then undo; an undone auto step does not tick itself again', () => {
    let s = markDone(INITIAL_GUIDE, 'what')
    expect(s.done.what).toBe('manual')
    s = markUndone(s, 'what')
    expect(s.done.what).toBeUndefined()
    s = applyFacts(INITIAL_GUIDE, { ...NO_FACTS, connected: true })
    s = markUndone(s, 'connect')
    expect(applyFacts(s, { ...NO_FACTS, connected: true }).done.connect).toBeUndefined()
    expect(markDone(s, 'connect').done.connect).toBe('manual')
  })
})

describe('model', () => {
  it('ticking the last step folds the guide away, never reopens it, and says so', () => {
    let m = { ...initialModel(INITIAL_GUIDE), open: true }
    for (const id of STEP_IDS) m = guideReducer(m, { type: 'mark', step: id })
    expect(isAllDone(m.state)).toBe(true)
    expect(m.open).toBe(false)
    expect(m.feedback?.kind).toBe('all')
    expect(shouldAutoOpen({ state: m.state, projectsLoaded: true, projectCount: 0, forcedOff: false })).toBe(
      false
    )
  })
  it('a step ticked by the app gives calm feedback with its number and name', () => {
    const m = guideReducer(initialModel(INITIAL_GUIDE), {
      type: 'facts',
      facts: { ...NO_FACTS, connected: true }
    })
    expect(m.feedback).toMatchObject({ kind: 'step', step: 'connect' })
    expect(m.feedback?.message).toContain('2. adım tamamlandı')
  })
  it('undo says so; restart clears everything and opens', () => {
    let m = guideReducer(initialModel(INITIAL_GUIDE), { type: 'mark', step: 'what' })
    m = guideReducer(m, { type: 'unmark', step: 'what' })
    expect(m.feedback?.kind).toBe('undone')
    m = guideReducer(guideReducer(m, { type: 'mark', step: 'halt' }), { type: 'restart' })
    expect(m.state.done).toEqual({})
    expect(m.open).toBe(true)
  })
  it('closing remembers it (dismissed) and keeps the progress', () => {
    let m = guideReducer(initialModel(INITIAL_GUIDE), { type: 'mark', step: 'what' })
    m = guideReducer({ ...m, open: true }, { type: 'close' })
    expect(m.open).toBe(false)
    expect(m.state.dismissed).toBe(true)
    expect(m.state.done.what).toBe('manual')
  })
})

describe('first launch rule', () => {
  const base = { state: INITIAL_GUIDE, projectsLoaded: true, projectCount: 0, forcedOff: false }
  it('opens when never dismissed, unfinished and without a project', () => {
    expect(shouldAutoOpen(base)).toBe(true)
  })
  it('does not open with a project, after "Şimdi değil", before projects are known, or when forced off', () => {
    expect(shouldAutoOpen({ ...base, projectCount: 1 })).toBe(false)
    expect(shouldAutoOpen({ ...base, state: { ...INITIAL_GUIDE, dismissed: true } })).toBe(false)
    expect(shouldAutoOpen({ ...base, projectsLoaded: false })).toBe(false)
    expect(shouldAutoOpen({ ...base, forcedOff: true })).toBe(false)
  })
  it('the check runs once per session: a later empty list does not reopen a closed guide', () => {
    let m = guideReducer(initialModel(INITIAL_GUIDE), {
      type: 'launch',
      projectsLoaded: true,
      projectCount: 0,
      forcedOff: false
    })
    expect(m.open).toBe(true)
    m = guideReducer(guideReducer(m, { type: 'close' }), {
      type: 'launch',
      projectsLoaded: true,
      projectCount: 0,
      forcedOff: false
    })
    expect(m.open).toBe(false)
  })
  it('with projects already there, launch leaves it closed', () => {
    const m = guideReducer(initialModel(INITIAL_GUIDE), {
      type: 'launch',
      projectsLoaded: true,
      projectCount: 2,
      forcedOff: false
    })
    expect(m.open).toBe(false)
    expect(m.autoOpenChecked).toBe(true)
  })
  it('"guide off" setting: address flag and main-process helper', () => {
    expect(guideForcedOff('?guide=off')).toBe(true)
    expect(guideForcedOff('')).toBe(false)
    expect(guideForcedOff('?guide=on')).toBe(false)
    expect(withGuideSetting('app://cadai/index.html', { CADAI_GUIDE: 'off' })).toBe(
      'app://cadai/index.html?guide=off'
    )
    expect(withGuideSetting('http://localhost:5173/', { CADAI_GUIDE: ' OFF ' })).toBe(
      'http://localhost:5173/?guide=off'
    )
    expect(withGuideSetting('app://cadai/index.html', {})).toBe('app://cadai/index.html')
  })
})

describe('storage', () => {
  it('round-trips', () => {
    const s = markDone(applyFacts(INITIAL_GUIDE, { ...NO_FACTS, connected: true }), 'what')
    expect(parseGuideState(serializeGuideState({ ...s, dismissed: true }))).toEqual({ ...s, dismissed: true })
  })
  it.each([null, '', '{', 'null', '[]', '"x"', '{"done":5}', '{"done":{"what":"yes"},"suppressed":"x"}'])(
    'unreadable or malformed %j gives the default',
    (raw) => {
      expect(parseGuideState(raw)).toEqual(INITIAL_GUIDE)
    }
  )
  it('unknown steps and values are dropped', () => {
    expect(
      parseGuideState(
        '{"dismissed":true,"done":{"what":"manual","zzz":"auto","ask":"x"},"suppressed":["what","connect"]}'
      )
    ).toEqual({
      dismissed: true,
      done: { what: 'manual' },
      suppressed: ['connect']
    })
  })
  it('storage that throws or is missing never crashes', () => {
    const boom = {
      getItem: () => {
        throw new Error('blocked')
      },
      setItem: () => {
        throw new Error('full')
      }
    }
    expect(loadGuideState(boom)).toEqual(INITIAL_GUIDE)
    expect(loadGuideState(null)).toEqual(INITIAL_GUIDE)
    expect(() => saveGuideState(boom, INITIAL_GUIDE)).not.toThrow()
    expect(() => saveGuideState(null, INITIAL_GUIDE)).not.toThrow()
  })
  it('uses its own key', () => {
    const data = new Map<string, string>()
    saveGuideState({ setItem: (k, v) => void data.set(k, v) }, markDone(INITIAL_GUIDE, 'halt'))
    expect([...data.keys()]).toEqual([GUIDE_STORAGE_KEY])
    expect(loadGuideState({ getItem: (k) => data.get(k) ?? null }).done.halt).toBe('manual')
  })
})

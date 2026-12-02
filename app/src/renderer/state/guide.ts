/**
 * "Başlangıç rehberi" state: which steps are done, when the guide opens by itself, how it is stored.
 *
 * Pure functions only (the hook in useGuide.ts and the components just call them). Steps follow the
 * real state of the app: the facts below come from the app state, not from "next" clicks. Every step
 * can also be ticked by hand and un-ticked again.
 */
import { GUIDE_TEXT, STEP_IDS, type StepId } from './guideText'
import type { AppState } from './appState'

export { STEP_IDS }
export type { StepId }

/** Steps that finish by themselves when the app sees the real thing happen. */
export const AUTO_STEPS: readonly StepId[] = ['connect', 'ask', 'answer', 'printer', 'files']

export interface GuideFacts {
  /** An AI client is attached. */
  connected: boolean
  /** A run was started (by the AI or by hand). */
  runStarted: boolean
  /** The design brief passed (questions answered, summary accepted). */
  briefApproved: boolean
  /** A run reached "Teslime hazır". */
  delivered: boolean
  /** The slicer is ready AND a default printer setup is saved. */
  printerReady: boolean
}

export const NO_FACTS: GuideFacts = {
  connected: false,
  runStarted: false,
  briefApproved: false,
  delivered: false,
  printerReady: false
}

const FACT_OF: Partial<Record<StepId, keyof GuideFacts>> = {
  connect: 'connected',
  ask: 'runStarted',
  answer: 'briefApproved',
  printer: 'printerReady',
  files: 'delivered'
}

export type DoneBy = 'auto' | 'manual'

export interface GuideState {
  /** The user closed the guide at least once: it never opens by itself again. */
  dismissed: boolean
  done: Partial<Record<StepId, DoneBy>>
  /** Auto steps the user un-ticked: they do not tick themselves again until a restart. */
  suppressed: StepId[]
}

export const INITIAL_GUIDE: GuideState = { dismissed: false, done: {}, suppressed: [] }

export type StepStatus = 'done' | 'next' | 'todo'

export const isAllDone = (s: GuideState): boolean => STEP_IDS.every((id) => s.done[id] !== undefined)

export function nextStep(s: GuideState): StepId | null {
  return STEP_IDS.find((id) => s.done[id] === undefined) ?? null
}

export function stepStatus(s: GuideState, id: StepId): StepStatus {
  if (s.done[id] !== undefined) return 'done'
  return nextStep(s) === id ? 'next' : 'todo'
}

export function progress(s: GuideState): { done: number; total: number } {
  return { done: STEP_IDS.filter((id) => s.done[id] !== undefined).length, total: STEP_IDS.length }
}

/** Facts -> steps: ticks the auto steps whose fact is true (once ticked, a step stays ticked). */
export function applyFacts(s: GuideState, facts: GuideFacts): GuideState {
  let done = s.done
  for (const id of AUTO_STEPS) {
    const fact = FACT_OF[id]
    if (fact && facts[fact] && done[id] === undefined && !s.suppressed.includes(id)) {
      done = { ...done, [id]: 'auto' }
    }
  }
  return done === s.done ? s : { ...s, done }
}

export function markDone(s: GuideState, id: StepId): GuideState {
  if (s.done[id] !== undefined && !s.suppressed.includes(id)) return s
  return {
    ...s,
    done: { ...s.done, [id]: s.done[id] ?? 'manual' },
    suppressed: s.suppressed.filter((x) => x !== id)
  }
}

export function markUndone(s: GuideState, id: StepId): GuideState {
  if (s.done[id] === undefined) return s
  const done = { ...s.done }
  delete done[id]
  return {
    ...s,
    done,
    suppressed: AUTO_STEPS.includes(id) && !s.suppressed.includes(id) ? [...s.suppressed, id] : s.suppressed
  }
}

/** Facts of the app that matter to the guide. */
export function deriveFacts(
  app: Pick<AppState, 'agent' | 'run' | 'projects' | 'projectId' | 'agentRun'>,
  printerReady = false
): GuideFacts {
  const { run, projects } = app
  const current = projects.find((p) => p.id === app.projectId)
  const runStarted =
    app.agentRun !== null ||
    projects.some((p) => p.id !== app.projectId && p.run_ids.length > 0) ||
    (current
      ? run
        ? run.status !== 'idle' || current.run_ids.length > 1
        : current.run_ids.length > 0
      : false) ||
    (run !== null && run.status !== 'idle')
  const analysis = run?.stations.find((st) => st.id === 'analysis')?.status
  return {
    connected: app.agent.connected,
    runStarted,
    briefApproved: analysis === 'passed' || analysis === 'passed_waived',
    delivered: run?.status === 'completed',
    printerReady
  }
}

/** First-launch rule: never dismissed, not finished, and no project yet. */
export function shouldAutoOpen(args: {
  state: GuideState
  projectsLoaded: boolean
  projectCount: number
  /** Explicit "guide off" setting (CADAI_GUIDE=off). */
  forcedOff: boolean
}): boolean {
  return (
    !args.forcedOff &&
    args.projectsLoaded &&
    args.projectCount === 0 &&
    !args.state.dismissed &&
    !isAllDone(args.state)
  )
}

// ------------------------------------------------------------------ model (state + what is on screen)

export type Feedback =
  | { kind: 'step'; step: StepId; message: string }
  | { kind: 'undone'; step: StepId; message: string }
  | { kind: 'all'; message: string }
  | { kind: 'restart'; message: string }

export interface GuideModel {
  state: GuideState
  open: boolean
  /** The first-launch check ran (it runs once per session). */
  autoOpenChecked: boolean
  feedback: Feedback | null
  /** Bumps on every message, so an identical message is announced again. */
  feedbackSeq: number
}

export type GuideAction =
  | { type: 'facts'; facts: GuideFacts }
  | { type: 'mark'; step: StepId }
  | { type: 'unmark'; step: StepId }
  | { type: 'open' }
  | { type: 'close' }
  | { type: 'restart' }
  | { type: 'launch'; projectsLoaded: boolean; projectCount: number; forcedOff: boolean }

export const initialModel = (state: GuideState): GuideModel => ({
  state,
  open: false,
  autoOpenChecked: false,
  feedback: null,
  feedbackSeq: 0
})

const stepNumber = (id: StepId): number => STEP_IDS.indexOf(id) + 1

/** Wraps a state change: reports the newly ticked step, and folds the guide away when all are done. */
function withState(m: GuideModel, next: GuideState): GuideModel {
  if (next === m.state) return m
  const before = m.state
  const added = STEP_IDS.filter((id) => before.done[id] === undefined && next.done[id] !== undefined)
  const removed = STEP_IDS.filter((id) => before.done[id] !== undefined && next.done[id] === undefined)
  if (!isAllDone(before) && isAllDone(next)) {
    return {
      ...m,
      state: { ...next, dismissed: true },
      open: false,
      feedback: { kind: 'all', message: `${GUIDE_TEXT.feedback.all} ${GUIDE_TEXT.feedback.allMore}` },
      feedbackSeq: m.feedbackSeq + 1
    }
  }
  const last = added[added.length - 1]
  const gone = removed[removed.length - 1]
  const feedback: Feedback | null = last
    ? {
        kind: 'step',
        step: last,
        message: GUIDE_TEXT.feedback.step(stepNumber(last), GUIDE_TEXT.steps[last].title)
      }
    : gone
      ? { kind: 'undone', step: gone, message: GUIDE_TEXT.feedback.undone(GUIDE_TEXT.steps[gone].title) }
      : m.feedback
  return {
    ...m,
    state: next,
    feedback,
    feedbackSeq: feedback !== m.feedback ? m.feedbackSeq + 1 : m.feedbackSeq
  }
}

export function guideReducer(m: GuideModel, a: GuideAction): GuideModel {
  switch (a.type) {
    case 'facts':
      return withState(m, applyFacts(m.state, a.facts))
    case 'mark':
      return withState(m, markDone(m.state, a.step))
    case 'unmark':
      return withState(m, markUndone(m.state, a.step))
    case 'open':
      return m.open ? m : { ...m, open: true }
    case 'close':
      return !m.open && m.state.dismissed ? m : { ...m, open: false, state: { ...m.state, dismissed: true } }
    case 'restart':
      return {
        ...m,
        state: { dismissed: true, done: {}, suppressed: [] },
        open: true,
        feedback: { kind: 'restart', message: GUIDE_TEXT.restartDone },
        feedbackSeq: m.feedbackSeq + 1
      }
    case 'launch': {
      if (m.autoOpenChecked || !a.projectsLoaded) return m
      const open = shouldAutoOpen({ state: m.state, ...a })
      return { ...m, autoOpenChecked: true, open: m.open || open }
    }
  }
}

// ------------------------------------------------------------------ storage

export const GUIDE_STORAGE_KEY = 'cadai.guide'

/** Reads a stored value; anything unreadable or malformed gives the default (never throws). */
export function parseGuideState(raw: string | null): GuideState {
  if (!raw) return INITIAL_GUIDE
  try {
    const v: unknown = JSON.parse(raw)
    if (typeof v !== 'object' || v === null) return INITIAL_GUIDE
    const o = v as Record<string, unknown>
    const done: GuideState['done'] = {}
    if (typeof o.done === 'object' && o.done !== null) {
      for (const id of STEP_IDS) {
        const by = (o.done as Record<string, unknown>)[id]
        if (by === 'auto' || by === 'manual') done[id] = by
      }
    }
    const suppressed = Array.isArray(o.suppressed)
      ? STEP_IDS.filter((id) => (o.suppressed as unknown[]).includes(id) && AUTO_STEPS.includes(id))
      : []
    return { dismissed: o.dismissed === true, done, suppressed }
  } catch {
    return INITIAL_GUIDE
  }
}

export const serializeGuideState = (s: GuideState): string => JSON.stringify({ v: 1, ...s })

export function loadGuideState(storage: Pick<Storage, 'getItem'> | null): GuideState {
  try {
    return parseGuideState(storage?.getItem(GUIDE_STORAGE_KEY) ?? null)
  } catch {
    return INITIAL_GUIDE
  }
}

export function saveGuideState(storage: Pick<Storage, 'setItem'> | null, s: GuideState): void {
  try {
    storage?.setItem(GUIDE_STORAGE_KEY, serializeGuideState(s))
  } catch {
    /* not persisted: the guide still works for this session */
  }
}

/** `localStorage`, or null when even touching it throws (blocked storage). */
export function safeStorage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

/** Explicit "guide off" setting: the main process adds `?guide=off` to the page address (CADAI_GUIDE=off). */
export function guideForcedOff(search: string): boolean {
  try {
    return new URLSearchParams(search).get('guide') === 'off'
  } catch {
    return false
  }
}

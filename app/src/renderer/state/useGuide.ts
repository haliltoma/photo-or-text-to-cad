import { useEffect, useMemo, useReducer } from 'react'
import type { AppState } from './appState'
import {
  GUIDE_STORAGE_KEY,
  type GuideAction,
  type GuideModel,
  deriveFacts,
  guideReducer,
  initialModel,
  loadGuideState,
  safeStorage,
  saveGuideState
} from './guide'

export interface GuideApi {
  model: GuideModel
  dispatch: (a: GuideAction) => void
}

/** The guide's model: stored choices, real app facts, first-launch rule. */
export function useGuide(
  app: Pick<AppState, 'agent' | 'run' | 'projects' | 'projectId' | 'agentRun' | 'projectsLoaded'>,
  forcedOff: boolean,
  /** The slicer is ready and a default printer is saved. */
  printerReady = false
): GuideApi {
  const [model, dispatch] = useReducer(guideReducer, undefined, () =>
    initialModel(loadGuideState(safeStorage()))
  )
  const facts = useMemo(
    () => deriveFacts(app, printerReady),
    [app.agent.connected, app.run, app.projects, app.projectId, app.agentRun, printerReady]
  )
  const { projectsLoaded } = app
  const projectCount = app.projects.length

  useEffect(() => {
    dispatch({ type: 'facts', facts })
  }, [facts])
  useEffect(() => {
    dispatch({ type: 'launch', projectsLoaded, projectCount, forcedOff })
  }, [projectsLoaded, projectCount, forcedOff])
  useEffect(() => {
    saveGuideState(safeStorage(), model.state)
  }, [model.state])
  return { model, dispatch }
}

export { GUIDE_STORAGE_KEY }

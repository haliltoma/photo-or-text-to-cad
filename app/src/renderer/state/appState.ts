import type { Project, Run } from '../api'
import {
  type ConnectionAction,
  type ConnectionState,
  connectionReducer,
  initialConnection
} from './connection'
import { type AgentPresence, NO_AGENT, samePresence } from './agentPresence'
import { type RunAction, type RunState, initialRunState, runReducer } from './runState'

export interface Notice {
  id: number
  kind: 'error' | 'info'
  text: string
}

/** An AI client (MCP) started a run while the user was looking at another one. */
export interface AgentRun {
  projectId: string
  runId: string
  projectName: string
}

export interface AppState {
  connection: ConnectionState
  projects: readonly Project[]
  projectsLoaded: boolean
  projectId: string | null
  run: RunState | null
  /** The AI client(s) attached to the daemon (MCP). */
  agent: AgentPresence
  /** Offer to open the run the AI client started last (never switched to by force). */
  agentRun: AgentRun | null
  /** Number of events applied across the session (status bar). */
  notice: Notice | null
}

export type AppAction =
  | { type: 'connection'; action: ConnectionAction }
  | { type: 'projects'; projects: readonly Project[] }
  | { type: 'project-added'; project: Project }
  | { type: 'select'; projectId: string | null; runId: string | null }
  | { type: 'agent'; presence: AgentPresence }
  | { type: 'agent-run'; agentRun: AgentRun | null }
  | { type: 'run'; runId: string; action: RunAction }
  | { type: 'run-snapshot'; run: Run }
  | { type: 'notice'; notice: Notice | null }

export const initialAppState: AppState = {
  connection: initialConnection,
  projects: [],
  projectsLoaded: false,
  projectId: null,
  run: null,
  agent: NO_AGENT,
  agentRun: null,
  notice: null
}

export function appReducer(state: AppState, action: AppAction): AppState {
  switch (action.type) {
    case 'connection':
      return { ...state, connection: connectionReducer(state.connection, action.action) }
    case 'projects':
      return sameProjects(state.projects, action.projects) && state.projectsLoaded
        ? state
        : { ...state, projects: action.projects, projectsLoaded: true }
    case 'agent':
      return samePresence(state.agent, action.presence) ? state : { ...state, agent: action.presence }
    case 'agent-run':
      return state.agentRun?.runId === action.agentRun?.runId
        ? state
        : { ...state, agentRun: action.agentRun }
    case 'project-added':
      return state.projects.some((p) => p.id === action.project.id)
        ? state
        : { ...state, projects: [...state.projects, action.project] }
    case 'select':
      return {
        ...state,
        projectId: action.projectId,
        run: action.runId ? initialRunState(action.runId) : null,
        // Opening the run the AI client started answers the offer; so does opening any other one.
        agentRun: state.agentRun?.runId === action.runId ? null : state.agentRun
      }
    case 'run': {
      // Events of a run we have already left must not touch the current one.
      if (!state.run || state.run.runId !== action.runId) return state
      const run = runReducer(state.run, action.action)
      return run === state.run ? state : { ...state, run }
    }
    case 'run-snapshot':
      return state.run && state.run.runId === action.run.id
        ? { ...state, run: runReducer(state.run, { type: 'detail', run: action.run }) }
        : state
    case 'notice':
      return { ...state, notice: action.notice }
  }
}

function sameProjects(a: readonly Project[], b: readonly Project[]): boolean {
  return (
    a.length === b.length &&
    a.every((p, i) => {
      const q = b[i]!
      return p.id === q.id && p.name === q.name && p.run_ids.join() === q.run_ids.join()
    })
  )
}

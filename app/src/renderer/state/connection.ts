export type ConnectionStatus = 'connecting' | 'preparing' | 'connected' | 'lost'

export interface ConnectionState {
  daemon: 'starting' | 'up' | 'down'
  /** Result of the last `/v1/health` poll. */
  health: 'unknown' | 'preparing' | 'ok' | 'failed'
  stream: 'none' | 'open' | 'reconnecting'
  /** Consecutive failed health polls; a daemon we did not start can only be replaced by the user. */
  healthFailures: number
  /** Why the daemon is down (process exit, bad handshake, ...). */
  message: string | null
  /** The daemon runs without a decision key for this app (an AI client started it); its own mode. */
  keyless: 'optional' | 'required' | null
}

export type ConnectionAction =
  | { type: 'daemon'; state: 'starting' | 'up' | 'down'; message?: string; keyless?: 'optional' | 'required' }
  | { type: 'health'; result: ConnectionState['health'] }
  | { type: 'stream'; state: ConnectionState['stream'] }

export const initialConnection: ConnectionState = {
  daemon: 'starting',
  health: 'unknown',
  stream: 'none',
  healthFailures: 0,
  message: null,
  keyless: null
}

export function connectionReducer(state: ConnectionState, action: ConnectionAction): ConnectionState {
  switch (action.type) {
    case 'daemon':
      // A new/dead daemon invalidates everything we knew about the link.
      return {
        daemon: action.state,
        health: 'unknown',
        stream: 'none',
        healthFailures: 0,
        message: action.message ?? null,
        keyless: action.keyless ?? null
      }
    case 'health': {
      const healthFailures = action.result === 'failed' ? state.healthFailures + 1 : 0
      return state.health === action.result && state.healthFailures === healthFailures
        ? state
        : { ...state, health: action.result, healthFailures }
    }
    case 'stream':
      return state.stream === action.state ? state : { ...state, stream: action.state }
  }
}

/** The single status the UI shows (bağlanıyor, hazırlanıyor, bağlı, koptu). */
export function connectionStatus(c: ConnectionState): ConnectionStatus {
  if (c.daemon === 'down') return 'lost'
  if (c.daemon === 'starting' || c.health === 'unknown') return 'connecting'
  if (c.health === 'failed') return 'lost'
  if (c.health === 'preparing') return 'preparing'
  if (c.stream === 'reconnecting') return 'lost'
  return 'connected'
}

/** Failed polls (about a second) after which a daemon that stopped answering counts as dead. */
export const DEAD_AFTER_FAILURES = 3

/** The daemon is gone for good: its process ended, or it has not answered for several polls. */
export function daemonDead(c: ConnectionState): boolean {
  return c.daemon === 'down' || (c.daemon === 'up' && c.healthFailures >= DEAD_AFTER_FAILURES)
}

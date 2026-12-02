export interface DaemonInfo {
  baseUrl: string
  token: string
  pid: number
}

export type DaemonState =
  | { status: 'up'; info: DaemonInfo }
  | { status: 'down'; message: string }

export interface CadaiBridge {
  /** Resolves once the daemon is up (or failed to start). */
  getDaemon(): Promise<DaemonState>
  /** Fires when the daemon exits while the app is still running. Returns an unsubscribe function. */
  onDaemonExit(cb: (message: string) => void): () => void
}

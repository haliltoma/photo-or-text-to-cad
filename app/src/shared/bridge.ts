import type { McpLaunch } from './aiClients'
import type { AiActivity, AiNudgeRequest, AiNudgeResult, AiSettings } from './aiNudge'
import type {
  AiDataEvent,
  AiExitEvent,
  AiSaveCommandResult,
  AiStartRequest,
  AiStartResult,
  AiStatus
} from './aiSession'

export type { McpLaunch }

/** What the main process tells the renderer about the daemon it owns. */
export interface DaemonInfo {
  /** `http://127.0.0.1:<port>`; the token never appears in a URL. */
  baseUrl: string
  token: string
}

/**
 * Set when the daemon that answers is one this app did not start, so the app has no decision key for it
 * (an AI client started it first). `mode` is the daemon's own `decision_key` setting: with `required` the
 * user's decisions are refused until it is restarted by the app.
 */
export interface KeylessDaemon {
  mode: 'optional' | 'required'
}

export type DaemonState =
  | { status: 'starting' }
  | { status: 'up'; info: DaemonInfo; keyless?: KeylessDaemon }
  | { status: 'down'; message: string }

/** A user decision the renderer asks the main process to send (the main process adds the decision key). */
export interface DecideRequest {
  method: 'POST' | 'PUT'
  /** An absolute daemon path such as `/v1/runs/<id>/answers`; only the decision routes are accepted. */
  path: string
  body?: unknown
}

/** The daemon's reply. `status` 0 = it could not be sent; `body` is JSON text with the daemon's `error` shape. */
export interface DecideResult {
  status: number
  body: string
}

/** Outcome of a deliverable action. Messages are Turkish and safe to show. */
export type DeliverableResult = { ok: true } | { ok: false; cancelled?: boolean; message: string }

/** The narrow preload bridge (`window.cadai`). Nothing else crosses the isolation boundary. */
export interface CadaiBridge {
  /** Current daemon state; resolves once the handshake finished or failed. */
  getDaemon(): Promise<DaemonState>
  /** Kills a dead/hung daemon if needed, starts a new one and resolves with the new state. */
  restartDaemon(): Promise<DaemonState>
  /**
   * Sends one of the user's decisions (answer, waive, settings, print setup, dropped input files...) through the
   * main process, which adds the decision key. The key never reaches the renderer.
   */
  decide(request: DecideRequest): Promise<DecideResult>
  /** The user chose "Şimdi yeniden başlat": the app restarts the background service itself and so gets its key. */
  takeOverDaemon(): Promise<DaemonState>
  /** Native "choose a folder" dialog; resolves the absolute path, or `null` when the user cancels. */
  pickFolder(): Promise<string | null>
  /** Fires on every daemon state change after the first `getDaemon`. Returns an unsubscribe function. */
  onDaemonState(cb: (state: DaemonState) => void): () => void
  /** Absolute local path of a dropped/selected file (File.path no longer exists in Electron). */
  pathForFile(file: File): string
  /**
   * Shows a file of this run's `deliverables/` folder in the system file manager. The renderer passes
   * ids only; the main process resolves the file itself (see src/main/deliverables.ts) and refuses anything else.
   */
  revealDeliverable(runId: string, artifactId: string): Promise<DeliverableResult>
  /** "Farklı kaydet…": opens the save dialog in the main process and copies the delivered file there. */
  saveDeliverableAs(runId: string, artifactId: string): Promise<DeliverableResult>
  /** How an AI client starts the MCP server on this machine (read-only; paths come from the main process). */
  getMcpLaunch(): Promise<McpLaunch>
  /** Opens a vendor documentation page in the system browser; the renderer names a source id, never a URL. */
  openSource(sourceId: string): Promise<{ ok: boolean }>
  /** Puts a block of text on the system clipboard; resolves false when it was refused or failed. */
  copyText(text: string): Promise<boolean>

  // ---- the AI terminal inside the app (see src/main/ai/): narrow on purpose, every call is checked in the main process.
  /** Which clients can start, and the current (or last) session with its recent output. */
  aiStatus(): Promise<AiStatus>
  /** Starts a session for a client id; the optional first message is cleaned and length-limited in the main process. */
  aiStart(request: AiStartRequest): Promise<AiStartResult>
  /** What the live session is doing (idle / busy / user typing), with ages computed in the main process. */
  aiActivity(): Promise<AiActivity | null>
  /**
   * Asks the main process to type the fixed "it is your turn" line for a run into the live session. The renderer
   * names a run id only; the text never comes from here. `manual`: the user pressed the button.
   */
  aiNudge(request: AiNudgeRequest): Promise<AiNudgeResult>
  aiGetSettings(): Promise<AiSettings>
  /** Only the two known switches (booleans); returns the settings now in force. */
  aiSetSettings(patch: Partial<AiSettings>): Promise<AiSettings>
  /** Keystrokes/paste for the live session; false when the id is not the live session or the data is refused. */
  aiWrite(sessionId: string, data: string): Promise<boolean>
  aiResize(sessionId: string, cols: number, rows: number): Promise<boolean>
  /** Stops the session (polite hang-up, then terminate, then kill the whole process group). */
  aiStop(sessionId: string): Promise<boolean>
  onAiData(cb: (event: AiDataEvent) => void): () => void
  onAiExit(cb: (event: AiExitEvent) => void): () => void
  /** Shows the proposed custom command in a NATIVE confirmation dialog and saves it only when confirmed. */
  aiSaveCustomCommand(commandLine: string): Promise<AiSaveCommandResult>
  /** Opens an http(s) link from the terminal in the system browser after a NATIVE confirmation. */
  aiOpenLink(url: string): Promise<boolean>
}

export const IPC = {
  getDaemon: 'daemon:get',
  restartDaemon: 'daemon:restart',
  takeOverDaemon: 'daemon:take-over',
  decide: 'daemon:decide',
  pickFolder: 'folder:pick',
  daemonState: 'daemon:state',
  revealDeliverable: 'deliverable:reveal',
  saveDeliverable: 'deliverable:save',
  getMcpLaunch: 'mcp:launch',
  openSource: 'source:open',
  copyText: 'clipboard:write',
  aiStatus: 'ai:status',
  aiActivity: 'ai:activity',
  aiNudge: 'ai:nudge',
  aiGetSettings: 'ai:settings-get',
  aiSetSettings: 'ai:settings-set',
  aiStart: 'ai:start',
  aiWrite: 'ai:write',
  aiResize: 'ai:resize',
  aiStop: 'ai:stop',
  aiData: 'ai:data',
  aiExit: 'ai:exit',
  aiSaveCommand: 'ai:save-command',
  aiOpenLink: 'ai:open-link'
} as const

import { type DaemonState, type DecideResult, IPC } from '../shared/bridge'
import { isDecisionRoute } from '../shared/decisionRoutes'

export { isDecisionRoute }

/** Header the daemon expects on the user's decisions (core/API.md, "decision key"). */
export const DECISION_KEY_HEADER = 'X-Cadai-Decision-Key'

const MAX_BODY_BYTES = 1_000_000

export interface DecisionDeps {
  state: () => DaemonState
  /** The decision key: held in the main process only. `null` when the daemon issued none. */
  key: () => string | null
  fetch: typeof fetch
}

const refused = (message: string): DecideResult => ({
  status: 0,
  body: JSON.stringify({ error: { code: 'network', message } })
})

/**
 * Sends one user decision to the daemon on behalf of the renderer and adds the decision key. The renderer
 * names a method, a path and a body; it never sees the key, and the reply is scrubbed of it.
 */
export async function forwardDecision(deps: DecisionDeps, request: unknown): Promise<DecideResult> {
  if (typeof request !== 'object' || request === null) return refused('Geçersiz karar isteği.')
  const { method, path, body } = request as { method?: unknown; path?: unknown; body?: unknown }
  if (typeof method !== 'string' || typeof path !== 'string' || !isDecisionRoute(method, path)) {
    return refused('Bu istek bir karar isteği değil.')
  }
  let payload: string | undefined
  if (body !== undefined) {
    try {
      payload = JSON.stringify(body)
    } catch {
      return refused('Karar içeriği gönderilemedi.')
    }
    if (payload === undefined || Buffer.byteLength(payload) > MAX_BODY_BYTES) {
      return refused('Karar içeriği çok büyük.')
    }
  }
  const state = deps.state()
  if (state.status !== 'up') return refused('Arka plan hizmeti çalışmıyor.')

  const headers: Record<string, string> = { Authorization: `Bearer ${state.info.token}` }
  if (payload !== undefined) headers['Content-Type'] = 'application/json'
  const key = deps.key()
  if (key) headers[DECISION_KEY_HEADER] = key
  try {
    const res = await deps.fetch(`${state.info.baseUrl}${path}`, {
      method,
      headers,
      ...(payload !== undefined ? { body: payload } : {})
    })
    return { status: res.status, body: scrub(await res.text(), [key, state.info.token]) }
  } catch {
    return refused('Arka plan hizmetine ulaşılamadı.')
  }
}

function scrub(text: string, secrets: (string | null)[]): string {
  let out = text
  for (const s of secrets) if (s) out = out.split(s).join('[gizli]')
  return out
}

export interface DecisionIpcDeps {
  ipcMain: Pick<Electron.IpcMain, 'handle'>
  /** Is this frame URL our own renderer page? */
  isRendererUrl: (url: string) => boolean
  daemon: { state: DaemonState; decisionKey(): string | null; takeOverNow(): Promise<DaemonState> }
  fetch: typeof fetch
}

/** Registers the two channels that act for the user. Both accept only our own renderer page. */
export function registerDecisionIpc(deps: DecisionIpcDeps): void {
  const own = (event: Electron.IpcMainInvokeEvent): boolean =>
    deps.isRendererUrl(event.senderFrame?.url ?? '')
  deps.ipcMain.handle(IPC.decide, (event, request: unknown): Promise<DecideResult> | DecideResult => {
    if (!own(event)) return refused('forbidden')
    return forwardDecision(
      { state: () => deps.daemon.state, key: () => deps.daemon.decisionKey(), fetch: deps.fetch },
      request
    )
  })
  deps.ipcMain.handle(IPC.takeOverDaemon, async (event): Promise<DaemonState> => {
    if (!own(event)) return { status: 'down', message: 'forbidden' }
    return deps.daemon.takeOverNow()
  })
}

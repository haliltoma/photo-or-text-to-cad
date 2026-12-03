import type { BrowserWindow, Dialog, IpcMain, IpcMainInvokeEvent, Shell } from 'electron'
import { IPC } from '../../shared/bridge'
import { DEFAULT_AI_SETTINGS } from '../../shared/aiNudge'
import type { AiSaveCommandResult, AiStatus } from '../../shared/aiSession'
import { describeCommand, parseCommandLine } from './customCommand'
import { safeExternalUrl } from './links'
import type { AiService } from './service'
import type { AiSessionManager } from './sessionManager'

export interface AiIpcDeps {
  ipcMain: Pick<IpcMain, 'handle'>
  dialog: Pick<Dialog, 'showMessageBox'>
  shell: Pick<Shell, 'openExternal'>
  getWindow: () => BrowserWindow | null
  isRendererUrl: (url: string) => boolean
  service: AiService
  manager: AiSessionManager
}

/**
 * Only the app's own main window, only its top-level page: another window, a sub-frame (iframe) or a page
 * from a different origin never reaches the AI terminal. Every handler below starts with this check.
 */
export function senderIsMainWindow(
  event: Pick<IpcMainInvokeEvent, 'sender' | 'senderFrame'>,
  window: Pick<BrowserWindow, 'webContents'> | null,
  isRendererUrl: (url: string) => boolean
): boolean {
  const frame = event.senderFrame
  return (
    window !== null &&
    frame !== null &&
    frame !== undefined &&
    event.sender === window.webContents &&
    frame === event.sender.mainFrame &&
    isRendererUrl(frame.url)
  )
}

const FORBIDDEN_SAVE: AiSaveCommandResult = { ok: false, message: 'forbidden' }
const EMPTY_STATUS: AiStatus = { clients: [], session: null, settings: DEFAULT_AI_SETTINGS }

export function registerAiIpc(deps: AiIpcDeps): void {
  const { ipcMain, service, manager } = deps
  const allowed = (event: IpcMainInvokeEvent): boolean =>
    senderIsMainWindow(event, deps.getWindow(), deps.isRendererUrl)

  ipcMain.handle(IPC.aiStatus, async (event): Promise<AiStatus> => {
    if (!allowed(event)) return EMPTY_STATUS
    return service.status()
  })
  ipcMain.handle(IPC.aiStart, async (event, request: unknown) => {
    if (!allowed(event)) return { ok: false, code: 'invalid', message: 'forbidden' } as const
    return service.start(request)
  })
  ipcMain.handle(IPC.aiActivity, async (event) => (allowed(event) ? service.activity() : null))
  ipcMain.handle(IPC.aiNudge, async (event, request: unknown) =>
    allowed(event) ? service.nudge(request) : ({ ok: false, code: 'invalid' } as const)
  )
  ipcMain.handle(IPC.aiGetSettings, async (event) =>
    allowed(event) ? service.getSettings() : DEFAULT_AI_SETTINGS
  )
  ipcMain.handle(IPC.aiSetSettings, async (event, patch: unknown) =>
    allowed(event) ? service.setSettings(patch) : DEFAULT_AI_SETTINGS
  )
  ipcMain.handle(IPC.aiWrite, (event, sessionId: unknown, data: unknown): boolean =>
    allowed(event) ? manager.write(sessionId, data) : false
  )
  ipcMain.handle(IPC.aiResize, (event, sessionId: unknown, cols: unknown, rows: unknown): boolean =>
    allowed(event) ? manager.resize(sessionId, cols, rows) : false
  )
  ipcMain.handle(IPC.aiStop, async (event, sessionId: unknown): Promise<boolean> =>
    allowed(event) ? manager.stop(sessionId, 'user') : false
  )
  ipcMain.handle(IPC.aiSaveCommand, async (event, commandLine: unknown): Promise<AiSaveCommandResult> =>
    allowed(event) ? service.saveCustomCommand(commandLine) : FORBIDDEN_SAVE
  )
  ipcMain.handle(IPC.aiOpenLink, async (event, rawUrl: unknown): Promise<boolean> => {
    if (!allowed(event)) return false
    const url = safeExternalUrl(rawUrl)
    if (!url) return false
    const window = deps.getWindow()
    const options = {
      type: 'question' as const,
      buttons: ['Vazgeç', 'Tarayıcıda aç'],
      defaultId: 0,
      cancelId: 0,
      noLink: true,
      title: 'Bağlantıyı aç',
      message: `Bu adres sistem tarayıcısında açılacak: ${url.host}`,
      detail: url.href
    }
    const answer = window
      ? await deps.dialog.showMessageBox(window, options)
      : await deps.dialog.showMessageBox(options)
    if (answer.response !== 1) return false
    await deps.shell.openExternal(url.href)
    return true
  })
}

/** The native "Bu komut bu bilgisayarda çalıştırılacak" confirmation for a custom command. */
export async function confirmCustomCommand(
  dialog: Pick<Dialog, 'showMessageBox'>,
  window: BrowserWindow | null,
  commandLine: string
): Promise<boolean> {
  // Whatever reaches the dialog was parsed the way it will be run; a line that does not parse is never shown.
  const parsed = parseCommandLine(commandLine)
  if (!parsed.ok) return false
  const options = {
    type: 'warning' as const,
    buttons: ['Vazgeç', 'Kaydet'],
    defaultId: 0,
    cancelId: 0,
    noLink: true,
    title: 'Özel komutu kaydet',
    message: 'Bu komut bu bilgisayarda çalıştırılacak:',
    detail: `${describeCommand(parsed.file, parsed.args)}\n\nKaydet?`
  }
  const answer = window ? await dialog.showMessageBox(window, options) : await dialog.showMessageBox(options)
  return answer.response === 1
}

import { copyFile } from 'node:fs/promises'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { BrowserWindow, Menu, app, clipboard, dialog, ipcMain, net, protocol, session, shell } from 'electron'
import { type DaemonState, type DeliverableResult, IPC } from '../shared/bridge'
import { resolveAppFile } from './appPath'
import { resolveDaemonCommand } from './config'
import { DaemonManager } from './daemon'
import { registerDecisionIpc } from './decisionProxy'
import { dataDirFor, resolveDeliverable } from './deliverables'
import { buildCsp } from './csp'
import { withGuideSetting, withSlicerSetting } from './guideSetting'
import { clipboardTextOk, openSource } from './externalSources'
import { resolveMcpLaunch } from './mcpLaunch'
import { defaultFinderDeps } from './ai/binaryFinder'
import { confirmCustomCommand, registerAiIpc } from './ai/ipc'
import { spawnPty } from './ai/ptySpawn'
import { AiService } from './ai/service'
import { AiSessionManager } from './ai/sessionManager'
import { timingFromEnv } from './ai/settings'

// The packaged renderer is served from a privileged custom scheme instead of file://:
// file:// pages send "Origin: null", which the daemon can not allow-list safely.
const APP_SCHEME = 'app'
const APP_ORIGIN = `${APP_SCHEME}://cadai`
protocol.registerSchemesAsPrivileged([
  { scheme: APP_SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true } }
])

const devServerUrl = process.env.ELECTRON_RENDERER_URL // set by `electron-vite dev`
const rendererOrigin = devServerUrl ? new URL(devServerUrl).origin : APP_ORIGIN
const rendererRoot = join(__dirname, '../renderer')
const csp = buildCsp({ dev: Boolean(devServerUrl) })

const daemon = new DaemonManager(() =>
  resolveDaemonCommand(app.getAppPath(), process.env, devServerUrl ? rendererOrigin : null)
)
let window: BrowserWindow | null = null
let quitting = false

/** The embedded AI terminal: one pty session owned here, never by the renderer. */
const toWindow = (channel: string, payload: unknown): void => {
  if (window && !window.isDestroyed()) window.webContents.send(channel, payload)
}
const aiManager = new AiSessionManager({
  spawnPty,
  emitData: (e) => toWindow(IPC.aiData, e),
  emitExit: (e) => toWindow(IPC.aiExit, e)
})
const aiService = new AiService({
  env: process.env,
  dataDir: dataDirFor(process.env),
  finder: defaultFinderDeps(process.env),
  manager: aiManager,
  mcpLaunch: () => resolveMcpLaunch(app.getAppPath(), process.env),
  confirmCustom: (line) => confirmCustomCommand(dialog, window, line),
  timing: timingFromEnv(process.env)
})

/** `URL.origin` is "null" for the custom app:// scheme, so compare scheme + host ourselves. */
function isRendererUrl(url: string): boolean {
  try {
    const u = new URL(url)
    return `${u.protocol}//${u.host}` === rendererOrigin
  } catch {
    return false
  }
}

/** IPC is accepted only from our own renderer page. */
function fromRenderer(event: Electron.IpcMainInvokeEvent): boolean {
  return isRendererUrl(event.senderFrame?.url ?? '')
}

function createWindow(): void {
  window = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 1100,
    minHeight: 700,
    title: 'cadai-maker',
    show: false,
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false
    }
  })
  window.once('ready-to-show', () => window?.show())
  const wc = window.webContents
  wc.setWindowOpenHandler(() => ({ action: 'deny' }))
  const blockForeign = (event: Electron.Event, url: string): void => {
    if (!isRendererUrl(url)) event.preventDefault()
  }
  wc.on('will-navigate', blockForeign)
  wc.on('will-redirect', blockForeign)
  wc.on('will-attach-webview', (event) => event.preventDefault())
  void window.loadURL(
    withSlicerSetting(withGuideSetting(devServerUrl ?? `${APP_ORIGIN}/index.html`, process.env), process.env)
  )
}

function registerAppProtocol(): void {
  protocol.handle(APP_SCHEME, (request) => {
    const { pathname } = new URL(request.url)
    // Refuse path traversal, symbolic-link escapes and directories (see appPath.ts).
    const target = resolveAppFile(rendererRoot, pathname)
    if (!target) return new Response('not found', { status: 404 })
    return net.fetch(pathToFileURL(target).toString()).then((upstream) => {
      const headers = new Headers(upstream.headers)
      headers.set('Content-Security-Policy', csp)
      headers.set('X-Content-Type-Options', 'nosniff')
      return new Response(upstream.body, { status: upstream.status, headers })
    })
  })
}

function installSessionHardening(): void {
  const ses = session.defaultSession
  ses.setPermissionRequestHandler((_wc, _permission, callback) => callback(false))
  ses.setPermissionCheckHandler(() => false)
  if (devServerUrl) {
    ses.webRequest.onHeadersReceived((details, callback) => {
      callback({ responseHeaders: { ...details.responseHeaders, 'Content-Security-Policy': [csp] } })
    })
  }
}

/** Finds the delivered file the renderer named by ids (see deliverables.ts); never a path from the renderer. */
async function deliverableFor(event: Electron.IpcMainInvokeEvent, runId: unknown, artifactId: unknown) {
  if (!fromRenderer(event)) return { ok: false, message: 'forbidden' } as const
  const state = daemon.state
  if (state.status !== 'up') return { ok: false, message: 'Daemon çalışmıyor.' } as const
  return resolveDeliverable({
    dataDir: dataDirFor(process.env),
    daemon: { baseUrl: state.info.baseUrl, token: state.info.token },
    runId,
    artifactId
  })
}

function pushState(state: DaemonState): void {
  if (!quitting) window?.webContents.send(IPC.daemonState, state)
}

app.whenReady().then(() => {
  // No default menu: its "Reload" accelerator (Ctrl/Cmd+R) would collide with "Yeniden dene".
  Menu.setApplicationMenu(
    process.platform === 'darwin'
      ? Menu.buildFromTemplate([
          { role: 'appMenu' },
          { role: 'editMenu' },
          { label: 'Pencere', submenu: [{ role: 'minimize' }, { role: 'close' }] }
        ])
      : null
  )
  installSessionHardening()
  registerAppProtocol()
  ipcMain.handle(IPC.getDaemon, async (event): Promise<DaemonState> => {
    if (!fromRenderer(event)) return { status: 'down', message: 'forbidden' }
    return daemon.state.status === 'starting' ? daemon.start() : daemon.state
  })
  ipcMain.handle(IPC.restartDaemon, async (event): Promise<DaemonState> => {
    if (!fromRenderer(event)) return { status: 'down', message: 'forbidden' }
    return daemon.restart()
  })
  // The user's decisions go through the main process so the decision key stays here (see decisionProxy.ts).
  registerDecisionIpc({ ipcMain, isRendererUrl, daemon, fetch: (...a) => fetch(...a) })
  ipcMain.handle(IPC.pickFolder, async (event): Promise<string | null> => {
    if (!fromRenderer(event)) return null
    const options: Electron.OpenDialogOptions = {
      title: 'Yapay zekânın dosya alabileceği klasörü seç',
      properties: ['openDirectory']
    }
    const choice = window
      ? await dialog.showOpenDialog(window, options)
      : await dialog.showOpenDialog(options)
    return choice.canceled ? null : (choice.filePaths[0] ?? null)
  })
  ipcMain.handle(
    IPC.revealDeliverable,
    async (event, runId: unknown, artifactId: unknown): Promise<DeliverableResult> => {
      const found = await deliverableFor(event, runId, artifactId)
      if (!found.ok) return found
      shell.showItemInFolder(found.path)
      return { ok: true }
    }
  )
  ipcMain.handle(
    IPC.saveDeliverable,
    async (event, runId: unknown, artifactId: unknown): Promise<DeliverableResult> => {
      const found = await deliverableFor(event, runId, artifactId)
      if (!found.ok) return found
      const options = { title: 'Farklı kaydet', defaultPath: join(app.getPath('downloads'), found.name) }
      const choice = window
        ? await dialog.showSaveDialog(window, options)
        : await dialog.showSaveDialog(options)
      if (choice.canceled || !choice.filePath) return { ok: false, cancelled: true, message: 'Vazgeçildi.' }
      try {
        await copyFile(found.path, choice.filePath)
      } catch (err) {
        return {
          ok: false,
          message: `Dosya kaydedilemedi: ${err instanceof Error ? err.message : String(err)}`
        }
      }
      return { ok: true }
    }
  )
  ipcMain.handle(IPC.getMcpLaunch, (event) => {
    if (!fromRenderer(event)) throw new Error('forbidden')
    return resolveMcpLaunch(app.getAppPath(), process.env)
  })
  ipcMain.handle(IPC.openSource, async (event, sourceId: unknown) => {
    if (!fromRenderer(event)) return { ok: false }
    const result = await openSource(sourceId, (url) => shell.openExternal(url))
    return { ok: result.ok }
  })
  ipcMain.handle(IPC.copyText, (event, text: unknown): boolean => {
    if (!fromRenderer(event) || !clipboardTextOk(text)) return false
    clipboard.writeText(text)
    return true
  })
  registerAiIpc({
    ipcMain,
    dialog,
    shell,
    getWindow: () => window,
    isRendererUrl,
    service: aiService,
    manager: aiManager
  })
  daemon.onState(pushState)
  void daemon.start()
  createWindow()
})

// A daemon without `--idle-exit` is stopped before we quit; one with it is handed over.
app.on('before-quit', (event) => {
  if (quitting) return
  event.preventDefault()
  quitting = true
  // The AI session goes first (it talks to the daemon), then the daemon is stopped or handed over.
  void aiManager
    .dispose()
    .catch(() => {})
    .then(() => daemon.release())
    .finally(() => app.quit())
})

app.on('window-all-closed', () => app.quit())

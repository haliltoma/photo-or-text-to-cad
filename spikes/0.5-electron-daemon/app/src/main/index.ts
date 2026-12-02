import { existsSync } from 'node:fs'
import { join, normalize, sep } from 'node:path'
import { pathToFileURL } from 'node:url'
import { BrowserWindow, app, ipcMain, net, protocol } from 'electron'
import type { DaemonState } from '../shared'
import { type DaemonHandle, startDaemon } from './daemon'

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
const daemonDir = join(app.getAppPath(), '..', 'daemon')

let daemon: DaemonHandle | null = null
let window: BrowserWindow | null = null
let daemonDown: string | null = null
let quitting = false

function notifyDaemonExit(message: string): void {
  daemonDown = message
  if (!quitting) window?.webContents.send('daemon:exit', message)
}

async function getDaemonState(): Promise<DaemonState> {
  if (!daemon) return { status: 'down', message: 'daemon not started' }
  try {
    const info = await daemon.info
    return daemonDown ? { status: 'down', message: daemonDown } : { status: 'up', info }
  } catch (err) {
    return { status: 'down', message: err instanceof Error ? err.message : String(err) }
  }
}

function createWindow(): void {
  window = new BrowserWindow({
    width: 1280,
    height: 800,
    title: 'cadai spike',
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  })
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.webContents.on('will-navigate', (event, url) => {
    if (new URL(url).origin !== rendererOrigin) event.preventDefault()
  })
  if (devServerUrl) void window.loadURL(devServerUrl)
  else void window.loadURL(`${APP_ORIGIN}/index.html`)
}

function registerAppProtocol(): void {
  protocol.handle(APP_SCHEME, (request) => {
    const { pathname } = new URL(request.url)
    const target = normalize(join(rendererRoot, decodeURIComponent(pathname)))
    // Refuse path traversal out of the renderer bundle.
    if (!target.startsWith(rendererRoot + sep) || !existsSync(target)) return new Response('not found', { status: 404 })
    return net.fetch(pathToFileURL(target).toString())
  })
}

app.whenReady().then(() => {
  registerAppProtocol()
  daemon = startDaemon(daemonDir, rendererOrigin, notifyDaemonExit)
  ipcMain.handle('daemon:get', getDaemonState)
  createWindow()
})

// Quit only after the daemon is gone, so no orphan keeps running.
app.on('before-quit', (event) => {
  if (quitting || !daemon) return
  event.preventDefault()
  quitting = true
  void daemon.stop().finally(() => app.quit())
})

app.on('window-all-closed', () => app.quit())

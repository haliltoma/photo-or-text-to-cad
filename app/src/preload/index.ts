import { contextBridge, ipcRenderer, webUtils } from 'electron'
import type { AiDataEvent, AiExitEvent } from '../shared/aiSession'
import { type CadaiBridge, type DaemonState, IPC } from '../shared/bridge'

// Only these narrow functions cross the isolation boundary; no ipcRenderer, no Node.
const bridge: CadaiBridge = {
  getDaemon: () => ipcRenderer.invoke(IPC.getDaemon),
  restartDaemon: () => ipcRenderer.invoke(IPC.restartDaemon),
  takeOverDaemon: () => ipcRenderer.invoke(IPC.takeOverDaemon),
  pickFolder: () => ipcRenderer.invoke(IPC.pickFolder),
  decide: (request) => ipcRenderer.invoke(IPC.decide, request),
  onDaemonState: (cb) => {
    const handler = (_event: unknown, state: DaemonState): void => cb(state)
    ipcRenderer.on(IPC.daemonState, handler)
    return () => ipcRenderer.removeListener(IPC.daemonState, handler)
  },
  pathForFile: (file) => webUtils.getPathForFile(file),
  revealDeliverable: (runId, artifactId) => ipcRenderer.invoke(IPC.revealDeliverable, runId, artifactId),
  saveDeliverableAs: (runId, artifactId) => ipcRenderer.invoke(IPC.saveDeliverable, runId, artifactId),
  getMcpLaunch: () => ipcRenderer.invoke(IPC.getMcpLaunch),
  openSource: (sourceId) => ipcRenderer.invoke(IPC.openSource, sourceId),
  copyText: (text) => ipcRenderer.invoke(IPC.copyText, text),
  aiStatus: () => ipcRenderer.invoke(IPC.aiStatus),
  aiStart: (request) => ipcRenderer.invoke(IPC.aiStart, request),
  aiActivity: () => ipcRenderer.invoke(IPC.aiActivity),
  aiNudge: (request) => ipcRenderer.invoke(IPC.aiNudge, request),
  aiGetSettings: () => ipcRenderer.invoke(IPC.aiGetSettings),
  aiSetSettings: (patch) => ipcRenderer.invoke(IPC.aiSetSettings, patch),
  aiWrite: (sessionId, data) => ipcRenderer.invoke(IPC.aiWrite, sessionId, data),
  aiResize: (sessionId, cols, rows) => ipcRenderer.invoke(IPC.aiResize, sessionId, cols, rows),
  aiStop: (sessionId) => ipcRenderer.invoke(IPC.aiStop, sessionId),
  // The callback is wrapped: the raw ipcRenderer event (with its sender) never reaches the page.
  onAiData: (cb) => {
    const handler = (_event: unknown, e: AiDataEvent): void => cb(e)
    ipcRenderer.on(IPC.aiData, handler)
    return () => ipcRenderer.removeListener(IPC.aiData, handler)
  },
  onAiExit: (cb) => {
    const handler = (_event: unknown, e: AiExitEvent): void => cb(e)
    ipcRenderer.on(IPC.aiExit, handler)
    return () => ipcRenderer.removeListener(IPC.aiExit, handler)
  },
  aiSaveCustomCommand: (commandLine) => ipcRenderer.invoke(IPC.aiSaveCommand, commandLine),
  aiOpenLink: (url) => ipcRenderer.invoke(IPC.aiOpenLink, url)
}

contextBridge.exposeInMainWorld('cadai', bridge)

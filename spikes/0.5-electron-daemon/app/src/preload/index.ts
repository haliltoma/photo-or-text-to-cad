import { contextBridge, ipcRenderer } from 'electron'
import type { CadaiBridge } from '../shared'

// Only these two narrow functions cross the isolation boundary; no ipcRenderer, no Node.
const bridge: CadaiBridge = {
  getDaemon: () => ipcRenderer.invoke('daemon:get'),
  onDaemonExit: (cb) => {
    const handler = (_event: unknown, message: string): void => cb(message)
    ipcRenderer.on('daemon:exit', handler)
    return () => ipcRenderer.removeListener('daemon:exit', handler)
  }
}

contextBridge.exposeInMainWorld('cadai', bridge)

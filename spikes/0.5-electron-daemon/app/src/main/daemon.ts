import { type ChildProcessByStdio, spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import type { Readable, Writable } from 'node:stream'
import type { DaemonInfo } from '../shared'

const STARTUP_TIMEOUT_MS = 30_000
const STOP_GRACE_MS = 3_000

type Child = ChildProcessByStdio<Writable, Readable, Readable>

export interface DaemonHandle {
  info: Promise<DaemonInfo>
  /** Resolves when the process has exited (graceful via stdin EOF, then SIGTERM, then SIGKILL). */
  stop(): Promise<void>
}

function pythonPath(daemonDir: string): string {
  const override = process.env.CADAI_DAEMON_PYTHON
  if (override) return override
  const venv = join(daemonDir, '.venv')
  return process.platform === 'win32' ? join(venv, 'Scripts', 'python.exe') : join(venv, 'bin', 'python')
}

export function startDaemon(
  daemonDir: string,
  allowedOrigin: string,
  onExit: (message: string) => void
): DaemonHandle {
  const python = pythonPath(daemonDir)
  if (!existsSync(python)) {
    return {
      info: Promise.reject(new Error(`Python not found: ${python} (run "uv sync" in daemon/)`)),
      stop: async () => {}
    }
  }

  const child: Child = spawn(python, ['-m', 'cadai_daemon', '--watch-stdin', '--allow-origin', allowedOrigin], {
    cwd: daemonDir,
    stdio: ['pipe', 'pipe', 'pipe'],
    windowsHide: true
  })

  let stopping = false
  const exited = new Promise<void>((resolve) => child.once('exit', () => resolve()))

  const info = new Promise<DaemonInfo>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('daemon did not report its port in time')), STARTUP_TIMEOUT_MS)
    let buffer = ''
    child.stdout.setEncoding('utf8')
    child.stdout.on('data', (chunk: string) => {
      buffer += chunk
      const newline = buffer.indexOf('\n')
      if (newline < 0) return
      child.stdout.removeAllListeners('data')
      child.stdout.resume() // keep draining so the pipe never fills
      clearTimeout(timer)
      try {
        const line = JSON.parse(buffer.slice(0, newline)) as { host: string; port: number; token: string; pid: number }
        resolve({ baseUrl: `http://${line.host}:${line.port}`, token: line.token, pid: line.pid })
      } catch (err) {
        reject(new Error(`bad daemon handshake: ${String(err)}`))
      }
    })
    child.once('error', (err) => {
      clearTimeout(timer)
      reject(err)
    })
    child.once('exit', (code, signal) => {
      clearTimeout(timer)
      reject(new Error(`daemon exited before handshake (code ${code}, signal ${signal})`))
    })
  })
  info.catch(() => {}) // the caller handles it; avoid an unhandled-rejection warning

  child.stderr.setEncoding('utf8')
  child.stderr.on('data', (text: string) => process.stderr.write(`[daemon] ${text}`))
  child.stdin.on('error', () => {}) // EPIPE if the daemon is already gone

  child.once('exit', (code, signal) => {
    if (!stopping) onExit(`Daemon beklenmedik şekilde kapandı (kod ${code ?? '-'}, sinyal ${signal ?? '-'})`)
  })

  return {
    info,
    async stop() {
      if (child.exitCode !== null || child.signalCode !== null) return
      stopping = true
      child.stdin.end()
      const term = setTimeout(() => child.kill('SIGTERM'), STOP_GRACE_MS)
      const kill = setTimeout(() => child.kill('SIGKILL'), STOP_GRACE_MS * 2)
      await exited
      clearTimeout(term)
      clearTimeout(kill)
    }
  }
}

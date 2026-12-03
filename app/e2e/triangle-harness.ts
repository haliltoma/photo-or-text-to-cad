// Harness for the triangle suite: REAL daemon + REAL MCP server (driven by tests/mcp-driver/driver.py)
// + the Electron app, all on one temporary data directory per test.
import { type ElectronApplication, type Page, _electron as electron, expect } from '@playwright/test'
import { type ChildProcessWithoutNullStreams, execFileSync, spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { appDir } from './fixtures'

const coreDir = join(appDir, '..', 'core')
export const corePython = join(coreDir, '.venv', 'bin', 'python')
const driverPath = join(appDir, 'tests', 'mcp-driver', 'driver.py')

export interface Reply {
  is_error: boolean
  text: string
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: any
}

export interface Gate {
  port: number
  token: string
  pid: number
}

/** The MCP server as Claude would use it: a stdio session driven line by line. */
export class McpSession {
  private seq = 0
  private waiting = new Map<number, (m: Record<string, unknown>) => void>()
  private closed: Promise<void>
  readonly proc: ChildProcessWithoutNullStreams

  private constructor(proc: ChildProcessWithoutNullStreams, ready: () => void) {
    this.proc = proc
    const lines = createInterface({ input: proc.stdout })
    lines.on('line', (line) => {
      const msg = JSON.parse(line) as Record<string, unknown>
      if (msg.ready) return ready()
      this.waiting.get(msg.id as number)?.(msg)
    })
    proc.stderr.on('data', (d: Buffer) => process.stderr.write(`[mcp-driver] ${d}`))
    this.closed = new Promise((res) => proc.once('exit', () => res()))
  }

  static async start(dataDir: string, mcpArgs: string[]): Promise<McpSession> {
    const args = [driverPath, '--data-dir', dataDir, ...mcpArgs.map((a) => `--mcp-arg=${a}`)]
    const proc = spawn(corePython, args, { stdio: ['pipe', 'pipe', 'pipe'] })
    let ready!: () => void
    const isReady = new Promise<void>((res) => (ready = res))
    const session = new McpSession(proc, ready)
    await Promise.race([
      isReady,
      session.closed.then(() => {
        throw new Error('mcp driver exited before it was ready')
      })
    ])
    return session
  }

  private send(request: Record<string, unknown>): Promise<Record<string, unknown>> {
    const id = ++this.seq
    return new Promise((resolve) => {
      this.waiting.set(id, resolve)
      this.proc.stdin.write(`${JSON.stringify({ id, ...request })}\n`)
    })
  }

  async call(tool: string, args: Record<string, unknown>): Promise<Reply> {
    const m = await this.send({ op: 'call', tool, args })
    if (!m.ok) throw new Error(`mcp driver: ${String(m.error)}`)
    return { is_error: Boolean(m.is_error), text: String(m.text), data: m.data }
  }

  /** Same as `call` but fails the test on a tool error. */
  async ok(tool: string, args: Record<string, unknown>): Promise<Reply> {
    const r = await this.call(tool, args)
    expect(r.is_error, r.text).toBe(false)
    return r
  }

  async tools(): Promise<string[]> {
    return (await this.send({ op: 'tools' })).tools as string[]
  }

  /** Ends the session the polite way (the SDK closes the MCP server's stdin). */
  async close(): Promise<void> {
    if (this.proc.exitCode === null) await this.send({ op: 'close' }).catch(() => {})
    await Promise.race([this.closed, new Promise((r) => setTimeout(r, 8000))])
    if (this.proc.exitCode === null) this.proc.kill('SIGKILL')
  }
}

/** Daemon flags every party uses: whoever starts the daemon, it behaves the same. */
export function daemonFlags(extra: string[] = []): string[] {
  return ['--demo-stations', '--demo-delay', '0.3', '--idle-exit', '3', '--client-ttl', '3', ...extra]
}

/** Flags for the REAL stations: no `--demo-stations`, so the line runs the real analysis, build, verification and delivery. */
export function realFlags(extra: string[] = []): string[] {
  return ['--idle-exit', '3', '--client-ttl', '3', ...extra]
}

export class Triangle {
  readonly dataDir = mkdtempSync(join(tmpdir(), 'cadai-tri-data-'))
  readonly userData = mkdtempSync(join(tmpdir(), 'cadai-tri-user-'))
  private sessions: McpSession[] = []
  private apps: ElectronApplication[] = []

  /** Starts an MCP session; its daemon (if it has to start one) gets `flags`. */
  async mcp(flags: string[] = daemonFlags(), mcpArgs: string[] = []): Promise<McpSession> {
    const s = await McpSession.start(this.dataDir, [
      '--heartbeat=0.5',
      ...flags.map((a) => `--daemon-arg=${a}`),
      ...mcpArgs
    ])
    this.sessions.push(s)
    return s
  }

  /** Launches the app on this data dir and waits for "connected". */
  async app(
    flags: string[] = daemonFlags(),
    opts: { dataDir?: string; env?: Record<string, string> } = {}
  ): Promise<Page> {
    const app = await electron.launch({
      args: [appDir, `--user-data-dir=${this.userData}`],
      cwd: appDir,
      env: {
        ...process.env,
        CADAI_GUIDE: 'off', // the start guide would cover the empty state these tests check
        CADAI_SLICER_AUTO: 'off', // a data folder without a slicer must not start a 100 MB download in every test
        CADAI_DATA_DIR: opts.dataDir ?? this.dataDir,
        CADAI_DAEMON_ARGS: JSON.stringify(flags),
        ...opts.env
      }
    })
    this.apps.push(app)
    const page = await app.firstWindow()
    await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'connected', {
      timeout: 60_000
    })
    return page
  }

  /** The most recently launched Electron app (for main-process stand-ins such as the save dialog). */
  get lastApp(): ElectronApplication {
    const app = this.apps.at(-1)
    if (!app) throw new Error('no app launched')
    return app
  }

  /** Quits the most recently launched app the normal way (the daemon may outlive it). */
  async quitApp(): Promise<void> {
    const app = this.apps.pop()
    await app?.close().catch(() => {})
  }

  gate(): Gate {
    return JSON.parse(readFileSync(join(this.dataDir, 'daemon.json'), 'utf8')) as Gate
  }

  hasGate(): boolean {
    return existsSync(join(this.dataDir, 'daemon.json'))
  }

  /** Daemon processes (not MCP servers) started on this data dir. */
  daemonPids(): number[] {
    return processes(this.dataDir)
      .filter((p) => p.cmd.includes('cadai_core.daemon'))
      .map((p) => p.pid)
  }

  async api<T = unknown>(path: string): Promise<T> {
    const g = this.gate()
    const res = await fetch(`http://127.0.0.1:${g.port}${path}`, {
      headers: { Authorization: `Bearer ${g.token}` }
    })
    return (await res.json()) as T
  }

  /** Closes everything, kills whatever is left on this data dir and removes the directories. */
  async dispose(): Promise<void> {
    for (const app of this.apps) await app.close().catch(() => {})
    for (const s of this.sessions) await s.close().catch(() => {})
    for (let i = 0; i < 3; i++) {
      for (const p of processes(this.dataDir)) {
        try {
          process.kill(p.pid, 'SIGKILL')
        } catch {
          /* already gone */
        }
      }
    }
    rmSync(this.dataDir, { recursive: true, force: true })
    rmSync(this.userData, { recursive: true, force: true })
  }
}

/** Every process whose command line names `dir` (daemons and MCP servers started on it). */
export function processes(dir: string): { pid: number; cmd: string }[] {
  const out = execFileSync('ps', ['-axo', 'pid=,command='], { encoding: 'utf8' })
  return out
    .split('\n')
    .map((l) => /^\s*(\d+)\s+(.*)$/.exec(l))
    .filter((m): m is RegExpExecArray => m !== null && m[2]!.includes(dir) && m[2]!.includes('cadai_core'))
    .map((m) => ({ pid: Number(m[1]), cmd: m[2]! }))
}

export const pidAlive = (pid: number): boolean => {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

/** Alive and not a zombie: a daemon that exited but whose parent (the MCP driver) has not reaped it still answers `kill -0`. */
export const pidRunning = (pid: number): boolean => {
  try {
    return (
      !execFileSync('ps', ['-o', 'stat=', '-p', String(pid)], { encoding: 'utf8' })
        .trim()
        .startsWith('Z') && pidAlive(pid)
    )
  } catch {
    return false // ps exits 1 for an unknown pid
  }
}

export async function until(cond: () => boolean | Promise<boolean>, ms = 15_000, what = 'condition') {
  const end = Date.now() + ms
  while (!(await cond())) {
    if (Date.now() > end) throw new Error(`timeout waiting for ${what}`)
    await new Promise((r) => setTimeout(r, 100))
  }
}

export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

export const shortId = (runId: string) => `r-${runId.slice(0, 8)}`

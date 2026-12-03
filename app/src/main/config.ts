import { existsSync } from 'node:fs'
import { join } from 'node:path'

/** How long a daemon nobody uses stays up after the app that started it has gone (core/API.md). */
export const IDLE_EXIT_SECONDS = 600

export interface DaemonCommand {
  command: string
  args: string[]
  cwd: string
}

/** The core checkout: `CADAI_CORE_DIR`, else `<app>/../core`. Shared by the daemon and the MCP launch hint. */
export function resolveCoreDir(appPath: string, env: NodeJS.ProcessEnv): string {
  return env.CADAI_CORE_DIR ?? join(appPath, '..', 'core')
}

/**
 * Resolves how to start the daemon. Everything is overridable by environment so tests can
 * substitute a mock and a packaged build can point at its bundled interpreter:
 *
 * - `CADAI_DAEMON_CMD`   JSON array `[command, ...args]`; replaces the whole command line.
 * - `CADAI_CORE_DIR`     the core checkout (default: `<app>/../core`).
 * - `CADAI_DAEMON_PYTHON` interpreter (default: `<core>/.venv/bin/python`). Never `uv run`:
 *   it would add a wrapper process that outlives the daemon on a SIGKILL of the app.
 * - `CADAI_DAEMON_ARGS`  JSON array of extra flags appended to the default command line.
 * - `CADAI_DATA_DIR`     passed as `--data-dir` when set.
 *
 * The default command line carries `--idle-exit` (see `IDLE_EXIT_SECONDS`): when the app quits,
 * the daemon it started is not killed but left to exit by itself once nobody uses it, so a
 * an AI client (MCP) session that shares it is not cut off.
 */
export function resolveDaemonCommand(
  appPath: string,
  env: NodeJS.ProcessEnv,
  devOrigin: string | null
): DaemonCommand {
  const override = env.CADAI_DAEMON_CMD
  if (override) {
    const parsed: unknown = JSON.parse(override)
    if (!Array.isArray(parsed) || parsed.length === 0 || !parsed.every((p) => typeof p === 'string')) {
      throw new Error('CADAI_DAEMON_CMD must be a non-empty JSON array of strings')
    }
    const [command, ...args] = parsed as string[]
    return { command: command!, args, cwd: appPath }
  }

  const coreDir = resolveCoreDir(appPath, env)
  const venv = join(coreDir, '.venv')
  const python =
    env.CADAI_DAEMON_PYTHON ??
    (process.platform === 'win32' ? join(venv, 'Scripts', 'python.exe') : join(venv, 'bin', 'python'))
  if (!existsSync(python)) {
    throw new Error(`Python bulunamadı: ${python} (core/ içinde "uv sync" çalıştırın)`)
  }

  // `--decision-key required`: the user's decisions need the key only this app gets (stdout handshake).
  const args = [
    '-m',
    'cadai_core.daemon',
    '--parent-watch',
    '--idle-exit',
    String(IDLE_EXIT_SECONDS),
    '--decision-key',
    'required'
  ]
  if (env.CADAI_DATA_DIR) args.push('--data-dir', env.CADAI_DATA_DIR)
  if (devOrigin) args.push('--dev-origin', devOrigin)
  if (env.CADAI_DAEMON_ARGS) {
    const extra: unknown = JSON.parse(env.CADAI_DAEMON_ARGS)
    if (!Array.isArray(extra) || !extra.every((p) => typeof p === 'string')) {
      throw new Error('CADAI_DAEMON_ARGS must be a JSON array of strings')
    }
    args.push(...(extra as string[]))
  }
  return { command: python, args, cwd: coreDir }
}

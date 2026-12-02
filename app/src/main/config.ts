import { existsSync } from 'node:fs'
import { join } from 'node:path'

/** How long a daemon nobody uses stays up after the app that started it has gone (core/API.md). */
export const IDLE_EXIT_SECONDS = 600

export interface DaemonCommand {
  command: string
  args: string[]
  cwd: string
}

/** The frozen core that ships inside a packaged app (`<resources>/core/cadai-core[.exe]`, see packaging/core). */
export interface BundledCore {
  /** `<resources>/core`. */
  dir: string
  /** The one binary: `daemon` and `mcp` are its sub-commands. */
  binary: string
}

/** The embedded core of a packaged app; `null` while developing (`app.isPackaged` false). */
export function resolveBundledCore(
  isPackaged: boolean,
  resourcesPath: string,
  platform: NodeJS.Platform = process.platform
): BundledCore | null {
  if (!isPackaged) return null
  const dir = join(resourcesPath, 'core')
  return { dir, binary: join(dir, platform === 'win32' ? 'cadai-core.exe' : 'cadai-core') }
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
 * A packaged app (`bundled` given) starts its embedded binary (`cadai-core daemon ...`) and ignores
 * `CADAI_CORE_DIR` / `CADAI_DAEMON_PYTHON`: there is no checkout or interpreter to point at.
 * `CADAI_DAEMON_CMD` still wins (tests).
 *
 * The default command line carries `--idle-exit` (see `IDLE_EXIT_SECONDS`): when the app quits,
 * the daemon it started is not killed but left to exit by itself once nobody uses it, so a
 * an AI client (MCP) session that shares it is not cut off.
 */
export function resolveDaemonCommand(
  appPath: string,
  env: NodeJS.ProcessEnv,
  devOrigin: string | null,
  bundled: BundledCore | null = null,
  exists: (path: string) => boolean = existsSync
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

  if (bundled) {
    if (!exists(bundled.binary)) {
      throw new Error(`Gömülü çekirdek bulunamadı: ${bundled.binary} (uygulamayı yeniden kurun)`)
    }
    return {
      command: bundled.binary,
      args: daemonArgs(env, devOrigin, ['daemon']),
      cwd: bundled.dir
    }
  }

  const coreDir = resolveCoreDir(appPath, env)
  const venv = join(coreDir, '.venv')
  const python =
    env.CADAI_DAEMON_PYTHON ??
    (process.platform === 'win32' ? join(venv, 'Scripts', 'python.exe') : join(venv, 'bin', 'python'))
  if (!exists(python)) {
    throw new Error(`Python bulunamadı: ${python} (core/ içinde "uv sync" çalıştırın)`)
  }

  return { command: python, args: daemonArgs(env, devOrigin, ['-m', 'cadai_core.daemon']), cwd: coreDir }
}

/** `prefix` (how to reach the daemon's main) plus the flags every start carries. */
function daemonArgs(env: NodeJS.ProcessEnv, devOrigin: string | null, prefix: string[]): string[] {
  const args = [...prefix, '--parent-watch', '--idle-exit', String(IDLE_EXIT_SECONDS)]
  if (env.CADAI_DATA_DIR) args.push('--data-dir', env.CADAI_DATA_DIR)
  if (devOrigin) args.push('--dev-origin', devOrigin)
  if (env.CADAI_DAEMON_ARGS) {
    const extra: unknown = JSON.parse(env.CADAI_DAEMON_ARGS)
    if (!Array.isArray(extra) || !extra.every((p) => typeof p === 'string')) {
      throw new Error('CADAI_DAEMON_ARGS must be a JSON array of strings')
    }
    args.push(...(extra as string[]))
  }
  return args
}

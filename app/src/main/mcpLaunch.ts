import { existsSync } from 'node:fs'
import { type McpLaunch } from '../shared/aiClients'
import { resolveCoreDir } from './config'

/**
 * How an AI client should start the MCP server on this machine (shown on the "Yapay zekâ bağlantıları"
 * screen, never executed). It mirrors the daemon's own resolution so the client and the app end up on
 * the same core: same `CADAI_CORE_DIR`, and the app's `CADAI_DATA_DIR` handed on as `--data-dir`
 * (without it the client would talk to a different daemon and the app would never see it).
 */
export function resolveMcpLaunch(
  appPath: string,
  env: NodeJS.ProcessEnv,
  platform: NodeJS.Platform = process.platform,
  exists: (path: string) => boolean = existsSync
): McpLaunch {
  const coreDir = resolveCoreDir(appPath, env)
  const dataDir = env.CADAI_DATA_DIR ? env.CADAI_DATA_DIR : null
  const args = ['run', '--directory', coreDir, 'python', '-m', 'cadai_core.mcp']
  if (dataDir) args.push('--data-dir', dataDir)
  return {
    coreDir,
    command: 'uv',
    args,
    coreFound: exists(coreDir),
    dataDir,
    platform: platform === 'win32' ? 'win32' : 'posix'
  }
}

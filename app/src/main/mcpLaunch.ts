import { existsSync } from 'node:fs'
import { type McpLaunch } from '../shared/aiClients'
import { type BundledCore, resolveCoreDir } from './config'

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
  exists: (path: string) => boolean = existsSync,
  bundled: BundledCore | null = null
): McpLaunch {
  const dataDir0 = env.CADAI_DATA_DIR ? env.CADAI_DATA_DIR : null
  if (bundled) {
    // Packaged app: the embedded binary is the MCP server (`cadai-core mcp`); no uv, no checkout.
    return {
      coreDir: bundled.dir,
      command: bundled.binary,
      args: ['mcp', ...(dataDir0 ? ['--data-dir', dataDir0] : [])],
      coreFound: exists(bundled.binary),
      dataDir: dataDir0,
      platform: platform === 'win32' ? 'win32' : 'posix'
    }
  }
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

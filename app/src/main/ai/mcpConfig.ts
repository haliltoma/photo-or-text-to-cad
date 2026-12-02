import { chmod, mkdir, rename, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { type McpLaunch, SERVER_NAME } from '../../shared/aiClients'

export interface AiPaths {
  /** `<data dir>/ai` */
  aiDir: string
  /** The folder the AI program runs in: owned by the app, empty, neither the home folder nor a repository. */
  workspace: string
  mcpConfig: string
  customCommand: string
  settings: string
}

export function aiPaths(dataDir: string): AiPaths {
  const aiDir = join(dataDir, 'ai')
  return {
    aiDir,
    workspace: join(aiDir, 'workspace'),
    mcpConfig: join(aiDir, 'cadai-mcp.json'),
    customCommand: join(aiDir, 'custom-command.json'),
    settings: join(aiDir, 'settings.json')
  }
}

/**
 * Content of the MCP configuration for ONE session of the embedded AI program. The server command comes from
 * the same resolution as the "Yapay zekâ bağlantıları" screen (`resolveMcpLaunch`): same core checkout and,
 * when the app runs on a chosen data directory, the same `--data-dir`, so the program lands on the app's daemon.
 * `uvPath` replaces the bare `uv` when it was found: a program started from the Dock may not have it on PATH.
 */
export function mcpConfigContent(launch: McpLaunch, uvPath: string | null): string {
  const command = launch.command === 'uv' && uvPath ? uvPath : launch.command
  return (
    JSON.stringify({ mcpServers: { [SERVER_NAME]: { command, args: [...launch.args] } } }, null, 2) + '\n'
  )
}

/** Makes the `ai/` folders and writes the configuration file (mode 0600, replaced atomically). */
export async function writeMcpConfig(
  paths: AiPaths,
  launch: McpLaunch,
  uvPath: string | null
): Promise<string> {
  await mkdir(paths.workspace, { recursive: true, mode: 0o700 })
  const tmp = `${paths.mcpConfig}.${process.pid}.tmp`
  await writeFile(tmp, mcpConfigContent(launch, uvPath), { mode: 0o600 })
  await chmod(tmp, 0o600) // a pre-existing umask or file must not widen it
  await rename(tmp, paths.mcpConfig)
  return paths.mcpConfig
}

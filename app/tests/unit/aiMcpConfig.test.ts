import { mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { aiPaths, defaultWorkspace, mcpConfigContent, writeMcpConfig } from '../../src/main/ai/mcpConfig'
import { resolveMcpLaunch } from '../../src/main/mcpLaunch'

const dirs: string[] = []
afterEach(() => dirs.splice(0).forEach((d) => rmSync(d, { recursive: true, force: true })))
const tmp = (): string => {
  const d = mkdtempSync(join(tmpdir(), 'cadai-mcpcfg-'))
  dirs.push(d)
  return d
}
const APP = '/work/app'

describe('MCP configuration of an in-app session', () => {
  it('has the cadai server with the same command and arguments as the connections screen', () => {
    const launch = resolveMcpLaunch(APP, { CADAI_DATA_DIR: '/data/dir with space' }, 'darwin', () => true)
    const cfg = JSON.parse(mcpConfigContent(launch, null)) as {
      mcpServers: Record<string, { command: string; args: string[] }>
    }
    expect(Object.keys(cfg.mcpServers)).toEqual(['cadai'])
    expect(cfg.mcpServers.cadai).toEqual({ command: 'uv', args: launch.args })
    expect(cfg.mcpServers.cadai!.args.slice(-2)).toEqual(['--data-dir', '/data/dir with space'])
  })

  it('without CADAI_DATA_DIR there is no --data-dir: the daemon default, same as the connections screen', () => {
    const launch = resolveMcpLaunch(APP, {}, 'darwin', () => true)
    expect(mcpConfigContent(launch, null)).not.toContain('--data-dir')
  })

  it('uses the absolute uv when it was found (a Dock-started app may not have it on PATH)', () => {
    const launch = resolveMcpLaunch(APP, {}, 'darwin', () => true)
    const cfg = JSON.parse(mcpConfigContent(launch, '/opt/homebrew/bin/uv')) as {
      mcpServers: { cadai: { command: string } }
    }
    expect(cfg.mcpServers.cadai.command).toBe('/opt/homebrew/bin/uv')
  })

  it('writes ai/cadai-mcp.json with mode 0600 and makes the empty workspace folder', async () => {
    const data = tmp()
    const paths = aiPaths(data, join(tmp(), 'ai-workspace'))
    const launch = resolveMcpLaunch(APP, { CADAI_DATA_DIR: data }, 'darwin', () => true)
    const file = await writeMcpConfig(paths, launch, null)
    expect(file).toBe(join(data, 'ai', 'cadai-mcp.json'))
    if (process.platform !== 'win32') {
      expect(statSync(file).mode & 0o777).toBe(0o600)
      expect(statSync(paths.workspace).mode & 0o777).toBe(0o700)
    }
    expect(statSync(paths.workspace).isDirectory()).toBe(true)
    expect(JSON.parse(readFileSync(file, 'utf8')).mcpServers.cadai.args).toEqual(launch.args)
    // rewriting keeps the mode
    await writeMcpConfig(paths, launch, null)
    if (process.platform !== 'win32') expect(statSync(file).mode & 0o777).toBe(0o600)
  })

  it('holds no secret: no token, no environment', () => {
    const launch = resolveMcpLaunch(APP, {}, 'darwin', () => true)
    const text = mcpConfigContent(launch, null)
    expect(text).not.toMatch(/token|env|Bearer/i)
  })
})

describe('the working folder of the AI program', () => {
  it('is in the platform cache folder, never under the data folder', () => {
    expect(defaultWorkspace({}, 'darwin', '/Users/u')).toBe(
      '/Users/u/Library/Caches/cadai-maker/ai-workspace'
    )
    expect(defaultWorkspace({ XDG_CACHE_HOME: '/x/cache' }, 'linux', '/home/u')).toBe(
      '/x/cache/cadai-maker/ai-workspace'
    )
    expect(defaultWorkspace({}, 'linux', '/home/u')).toBe('/home/u/.cache/cadai-maker/ai-workspace')
    expect(defaultWorkspace({ LOCALAPPDATA: 'C:\\L' }, 'win32', 'C:\\Users\\u')).toContain('cadai-maker')
  })

  it('a chosen absolute path (CADAI_AI_WORKSPACE) wins; a relative one is ignored', () => {
    expect(defaultWorkspace({ CADAI_AI_WORKSPACE: '/tmp/w' }, 'darwin', '/Users/u')).toBe('/tmp/w')
    expect(defaultWorkspace({ CADAI_AI_WORKSPACE: 'rel/w' }, 'darwin', '/Users/u')).toBe(
      '/Users/u/Library/Caches/cadai-maker/ai-workspace'
    )
  })
})

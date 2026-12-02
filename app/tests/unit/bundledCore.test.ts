import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { IDLE_EXIT_SECONDS, resolveBundledCore, resolveDaemonCommand } from '../../src/main/config'
import { resolveMcpLaunch } from '../../src/main/mcpLaunch'
import { mcpConfigContent } from '../../src/main/ai/mcpConfig'

const APP = '/Applications/cadai-maker.app/Contents/Resources/app.asar'
const RES = '/Applications/cadai-maker.app/Contents/Resources'
const BIN = join(RES, 'core', 'cadai-core')

describe('resolveBundledCore', () => {
  it('is null while developing', () => {
    expect(resolveBundledCore(false, RES)).toBeNull()
  })

  it('points at <resources>/core/cadai-core, with .exe on Windows', () => {
    expect(resolveBundledCore(true, RES, 'darwin')).toEqual({ dir: join(RES, 'core'), binary: BIN })
    expect(resolveBundledCore(true, 'C:\\app\\resources', 'win32')?.binary).toMatch(/cadai-core\.exe$/)
  })
})

describe('resolveDaemonCommand, packaged', () => {
  const bundled = resolveBundledCore(true, RES, 'darwin')
  const yes = (): boolean => true

  it('starts the embedded binary with the daemon sub-command and the same flags as development', () => {
    const c = resolveDaemonCommand(APP, {}, null, bundled, yes)
    expect(c.command).toBe(BIN)
    expect(c.args).toEqual(['daemon', '--parent-watch', '--idle-exit', String(IDLE_EXIT_SECONDS)])
    expect(c.cwd).toBe(join(RES, 'core'))
  })

  it('hands on the data dir and extra flags; ignores CADAI_CORE_DIR and CADAI_DAEMON_PYTHON', () => {
    const env = {
      CADAI_DATA_DIR: '/tmp/d',
      CADAI_DAEMON_ARGS: '["--no-update-check"]',
      CADAI_CORE_DIR: '/elsewhere',
      CADAI_DAEMON_PYTHON: '/usr/bin/python3'
    }
    const c = resolveDaemonCommand(APP, env, null, bundled, yes)
    expect(c.command).toBe(BIN)
    expect(c.args).toEqual([
      'daemon',
      '--parent-watch',
      '--idle-exit',
      String(IDLE_EXIT_SECONDS),
      '--data-dir',
      '/tmp/d',
      '--no-update-check'
    ])
  })

  it('CADAI_DAEMON_CMD still replaces everything (tests)', () => {
    const c = resolveDaemonCommand(APP, { CADAI_DAEMON_CMD: '["node","mock.mjs"]' }, null, bundled, yes)
    expect([c.command, ...c.args]).toEqual(['node', 'mock.mjs'])
  })

  it('a missing embedded binary is an error that says what to do', () => {
    expect(() => resolveDaemonCommand(APP, {}, null, bundled, () => false)).toThrow(
      /Gömülü çekirdek bulunamadı/
    )
  })

  it('development is unchanged: no bundle means the checkout python', () => {
    const c = resolveDaemonCommand('/w/app', { CADAI_DAEMON_PYTHON: '/w/py' }, null, null, yes)
    expect(c.command).toBe('/w/py')
    expect(c.args.slice(0, 2)).toEqual(['-m', 'cadai_core.daemon'])
  })
})

describe('resolveMcpLaunch, packaged', () => {
  const bundled = resolveBundledCore(true, RES, 'darwin')

  it('shows the embedded binary, not uv', () => {
    const l = resolveMcpLaunch(APP, {}, 'darwin', () => true, bundled)
    expect(l).toEqual({
      coreDir: join(RES, 'core'),
      command: BIN,
      args: ['mcp'],
      coreFound: true,
      dataDir: null,
      platform: 'posix'
    })
  })

  it('carries --data-dir and reports a missing binary', () => {
    const l = resolveMcpLaunch(APP, { CADAI_DATA_DIR: '/x y' }, 'win32', () => false, bundled)
    expect(l.args).toEqual(['mcp', '--data-dir', '/x y'])
    expect(l.coreFound).toBe(false)
    expect(l.platform).toBe('win32')
  })

  it('the in-app AI panel MCP file points at the embedded binary and does not swap it for uv', () => {
    const launch = resolveMcpLaunch(APP, {}, 'darwin', () => true, bundled)
    const cfg = JSON.parse(mcpConfigContent(launch, '/opt/homebrew/bin/uv')) as {
      mcpServers: { cadai: { command: string; args: string[] } }
    }
    expect(cfg.mcpServers.cadai).toEqual({ command: BIN, args: ['mcp'] })
  })
})

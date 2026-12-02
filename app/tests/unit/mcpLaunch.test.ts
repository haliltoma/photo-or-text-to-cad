import { join } from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import { resolveCoreDir } from '../../src/main/config'
import { MAX_CLIPBOARD_CHARS, clipboardTextOk, openSource } from '../../src/main/externalSources'
import { resolveMcpLaunch } from '../../src/main/mcpLaunch'
import { SOURCES } from '../../src/shared/aiClients'

const APP = '/work/cadai-maker/app'

describe('resolveMcpLaunch', () => {
  it('development default: uv run --directory <app>/../core python -m cadai_core.mcp, no data dir', () => {
    const l = resolveMcpLaunch(APP, {}, 'darwin', () => true)
    expect(l).toEqual({
      coreDir: join(APP, '..', 'core'),
      command: 'uv',
      args: ['run', '--directory', join(APP, '..', 'core'), 'python', '-m', 'cadai_core.mcp'],
      coreFound: true,
      dataDir: null,
      platform: 'posix'
    })
  })

  it('CADAI_DATA_DIR is handed on as --data-dir so the client and the app share one core', () => {
    const l = resolveMcpLaunch(APP, { CADAI_DATA_DIR: '/var/my data' }, 'linux', () => true)
    expect(l.dataDir).toBe('/var/my data')
    expect(l.args.slice(-2)).toEqual(['--data-dir', '/var/my data'])
  })

  it('an empty CADAI_DATA_DIR counts as unset', () => {
    expect(resolveMcpLaunch(APP, { CADAI_DATA_DIR: '' }, 'linux', () => true).dataDir).toBeNull()
  })

  it('CADAI_CORE_DIR overrides the checkout, same as the daemon resolution', () => {
    const env = { CADAI_CORE_DIR: '/opt/core' }
    expect(resolveCoreDir(APP, env)).toBe('/opt/core')
    expect(resolveMcpLaunch(APP, env, 'linux', () => true).args[2]).toBe('/opt/core')
  })

  it('reports a missing core directory and the Windows quoting style', () => {
    const exists = vi.fn(() => false)
    const l = resolveMcpLaunch(APP, {}, 'win32', exists)
    expect(l.coreFound).toBe(false)
    expect(l.platform).toBe('win32')
    expect(exists).toHaveBeenCalledWith(l.coreDir)
  })
})

describe('openSource', () => {
  it('opens only ids from the fixed table, through the given opener', async () => {
    const open = vi.fn(async () => {})
    expect(await openSource('claude-code', open)).toEqual({ ok: true })
    expect(open).toHaveBeenCalledWith(SOURCES['claude-code']!.url)
  })

  it('refuses unknown ids, URLs and prototype keys', async () => {
    const open = vi.fn(async () => {})
    for (const bad of ['https://evil.example/', 'nope', '__proto__', 'toString', 7, null, undefined, {}]) {
      expect((await openSource(bad, open)).ok).toBe(false)
    }
    expect(open).not.toHaveBeenCalled()
  })

  it('a failing browser is a clean failure, not an exception', async () => {
    expect(
      await openSource('codex', async () => {
        throw new Error('no browser')
      })
    ).toMatchObject({ ok: false })
  })

  it('every source is https', () => {
    for (const s of Object.values(SOURCES)) expect(s.url.startsWith('https://')).toBe(true)
  })
})

describe('clipboardTextOk', () => {
  it('accepts a reasonable string and refuses the rest', () => {
    expect(clipboardTextOk('claude mcp add x')).toBe(true)
    expect(clipboardTextOk('')).toBe(false)
    expect(clipboardTextOk('x'.repeat(MAX_CLIPBOARD_CHARS + 1))).toBe(false)
    expect(clipboardTextOk(42)).toBe(false)
    expect(clipboardTextOk(undefined)).toBe(false)
  })
})

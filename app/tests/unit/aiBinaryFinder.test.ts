import { describe, expect, it, vi } from 'vitest'
import { type FinderDeps, childPath, expandDir, findBinary } from '../../src/main/ai/binaryFinder'

function deps(over: Partial<FinderDeps> & { files?: string[] }): FinderDeps {
  const files = new Set(over.files ?? [])
  return {
    env: { PATH: '/usr/bin:/bin' },
    platform: 'darwin',
    home: '/Users/me',
    isExecutable: (p) => files.has(p),
    loginShellLookup: async () => null,
    ...over
  }
}
const REQ = {
  names: ['tool'],
  knownDirs: ['~/.local/bin', '/opt/homebrew/bin', '/usr/local/bin']
}

describe('findBinary', () => {
  it('uses PATH first', async () => {
    const lookup = vi.fn(async () => null)
    const d = deps({ files: ['/usr/bin/tool'], loginShellLookup: lookup })
    expect(await findBinary(REQ, d)).toBe('/usr/bin/tool')
    expect(lookup).not.toHaveBeenCalled()
  })

  it('a path the user chose wins, when it is executable', async () => {
    const d = deps({ files: ['/usr/bin/tool', '/opt/mine/tool'] })
    expect(await findBinary({ ...REQ, preferred: '/opt/mine/tool' }, d)).toBe('/opt/mine/tool')
    expect(await findBinary({ ...REQ, preferred: '/nope/tool' }, d)).toBe('/usr/bin/tool')
  })

  it('a GUI-started app (minimal PATH) asks the login shell', async () => {
    const lookup = vi.fn(async (shell: string, name: string) =>
      name === 'tool' ? '/Users/me/bin/tool' : null
    )
    const d = deps({
      env: { PATH: '/usr/bin:/bin', SHELL: '/bin/zsh' },
      files: ['/Users/me/bin/tool'],
      loginShellLookup: lookup
    })
    expect(await findBinary(REQ, d)).toBe('/Users/me/bin/tool')
    expect(lookup).toHaveBeenCalledWith('/bin/zsh', 'tool')
  })

  it('ignores a login-shell answer that is not an executable file', async () => {
    const d = deps({ loginShellLookup: async () => '/ghost/tool' })
    expect(await findBinary(REQ, d)).toBeNull()
  })

  it('falls back to the well-known install places (home expanded)', async () => {
    const d = deps({ files: ['/Users/me/.local/bin/tool'] })
    expect(await findBinary(REQ, d)).toBe('/Users/me/.local/bin/tool')
    const d2 = deps({ files: ['/opt/homebrew/bin/tool'] })
    expect(await findBinary(REQ, d2)).toBe('/opt/homebrew/bin/tool')
  })

  it('reports nothing when it is nowhere', async () => {
    expect(await findBinary(REQ, deps({}))).toBeNull()
  })

  it('ignores relative PATH entries', async () => {
    const d = deps({ env: { PATH: 'bin:.' }, files: ['bin/tool', './tool'] })
    expect(await findBinary(REQ, d)).toBeNull()
  })

  it('Windows: tries .exe and the %VAR% install places, never the login shell', async () => {
    const lookup = vi.fn(async () => null)
    const d: FinderDeps = {
      env: { PATH: 'C:\\Windows', APPDATA: '/AppData' },
      platform: 'win32',
      home: '/home',
      isExecutable: (p) => p.endsWith('tool.exe'),
      loginShellLookup: lookup
    }
    expect(await findBinary({ names: ['tool'], knownDirs: ['%APPDATA%/npm'] }, d)).toBe(
      '/AppData/npm/tool.exe'
    )
    expect(lookup).not.toHaveBeenCalled()
  })
})

describe('expandDir / childPath', () => {
  it('expands ~ and %VAR%', () => {
    expect(expandDir('~/.local/bin', { env: {}, home: '/h' })).toBe('/h/.local/bin')
    expect(expandDir('%X%/y', { env: { X: '/z' }, home: '/h' })).toBe('/z/y')
  })
  it('keeps the user PATH first and appends the missing directories once', () => {
    const p = childPath('/usr/bin:/bin', ['/opt/homebrew/bin', '/usr/bin'], ['~/.local/bin'], {
      env: {},
      home: '/h'
    })
    expect(p).toBe('/usr/bin:/bin:/opt/homebrew/bin:/h/.local/bin')
  })
})

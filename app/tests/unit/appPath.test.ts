import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { resolveAppFile } from '../../src/main/appPath'

let base: string
let root: string
let secret: string

beforeAll(() => {
  base = realpathSync(mkdtempSync(join(tmpdir(), 'cadai-appath-')))
  root = join(base, 'renderer')
  mkdirSync(join(root, 'assets'), { recursive: true })
  mkdirSync(join(base, 'outside'))
  secret = join(base, 'outside', 'secret.txt')
  writeFileSync(join(root, 'index.html'), '<html></html>')
  writeFileSync(join(root, 'assets', 'app.js'), '1')
  writeFileSync(join(base, 'renderer-evil.txt'), 'sibling with the same prefix')
  writeFileSync(secret, 'top secret')
  symlinkSync(secret, join(root, 'leak.txt')) // file link leaving the bundle
  symlinkSync(join(base, 'outside'), join(root, 'outdir')) // directory link leaving the bundle
  symlinkSync(join(root, 'assets', 'app.js'), join(root, 'alias.js')) // link that stays inside: fine
})
afterAll(() => rmSync(base, { recursive: true, force: true }))

describe('app:// path resolution', () => {
  it('serves files inside the bundle', () => {
    expect(resolveAppFile(root, '/index.html')).toBe(join(root, 'index.html'))
    expect(resolveAppFile(root, '/assets/app.js')).toBe(join(root, 'assets', 'app.js'))
    expect(resolveAppFile(root, '/assets/../index.html')).toBe(join(root, 'index.html')) // stays inside
    expect(resolveAppFile(root, '/alias.js')).toBe(join(root, 'assets', 'app.js'))
  })

  it('refuses ".." in every spelling', () => {
    for (const p of [
      '/../outside/secret.txt',
      '/assets/../../outside/secret.txt',
      '/%2e%2e/outside/secret.txt',
      '/%2E%2E/outside/secret.txt',
      '/assets/%2e%2e/%2e%2e/outside/secret.txt',
      '/..%2foutside%2fsecret.txt',
      '/%2e%2e%2foutside%2fsecret.txt',
      '/assets/..%2f..%2foutside%2fsecret.txt',
      '/../renderer-evil.txt'
    ]) {
      expect(resolveAppFile(root, p), p).toBeNull()
    }
  })

  it('refuses backslashes, NUL bytes and malformed escapes', () => {
    for (const p of [
      '/..\\outside\\secret.txt',
      '/%5c..%5coutside%5csecret.txt',
      '/index.html%00.png',
      '/%zz',
      '/%'
    ]) {
      expect(resolveAppFile(root, p), p).toBeNull()
    }
  })

  it('treats an absolute path as relative to the bundle, never as a path on disk', () => {
    expect(resolveAppFile(root, secret)).toBeNull() // looked up as <root>/<abs path>: does not exist
    expect(resolveAppFile(root, '//etc/passwd')).toBeNull()
    expect(resolveAppFile(root, `/${secret}`)).toBeNull()
    expect(resolveAppFile(root, `/%2e%2e${secret}`)).toBeNull()
  })

  it('refuses symbolic links that leave the bundle (file and directory), but not ones that stay in', () => {
    expect(resolveAppFile(root, '/leak.txt')).toBeNull()
    expect(resolveAppFile(root, '/outdir/secret.txt')).toBeNull()
  })

  it('refuses directories, the bare root and missing files', () => {
    for (const p of ['/', '', '/assets', '/assets/', '/nope.html', '/outdir']) {
      expect(resolveAppFile(root, p), p).toBeNull()
    }
  })
})

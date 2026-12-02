import { chmodSync, existsSync, statSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { ensureSpawnHelperExecutable } from '../../src/main/ai/ptyHelper'

const helper = (): string | null => {
  const root = dirname(createRequire(__filename).resolve('node-pty/package.json'))
  const file = join(root, 'prebuilds', `${process.platform}-${process.arch}`, 'spawn-helper')
  return existsSync(file) ? file : null
}

describe.skipIf(process.platform === 'win32')('ensureSpawnHelperExecutable', () => {
  it("repairs node-pty's spawn-helper, which ships without the execute bit ('posix_spawnp failed')", () => {
    const file = helper()
    if (!file) return // a platform without a prebuilt helper (Linux builds from source)
    chmodSync(file, 0o644)
    expect(statSync(file).mode & 0o111).toBe(0)
    ensureSpawnHelperExecutable()
    expect(statSync(file).mode & 0o755).toBe(0o755)
  })

  it('does nothing on Windows (ConPTY has no helper)', () => {
    expect(() => ensureSpawnHelperExecutable('win32')).not.toThrow()
  })
})

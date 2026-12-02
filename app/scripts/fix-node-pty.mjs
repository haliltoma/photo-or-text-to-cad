// node-pty ships its prebuilt `spawn-helper` without the execute bit (npm tarball mode 0644), and pnpm 11
// does not run the package's own scripts for it. Without the bit every pty.spawn() fails with
// "posix_spawnp failed". The app also repairs this at runtime (src/main/ai/ptyHelper.ts); this script
// makes a fresh checkout work before the first launch. POSIX only.
import { chmodSync, existsSync, readdirSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'

if (process.platform !== 'win32') {
  try {
    const require = createRequire(import.meta.url)
    const root = dirname(require.resolve('node-pty/package.json'))
    const prebuilds = join(root, 'prebuilds')
    if (existsSync(prebuilds)) {
      for (const dir of readdirSync(prebuilds)) {
        const helper = join(prebuilds, dir, 'spawn-helper')
        if (existsSync(helper)) chmodSync(helper, 0o755)
      }
    }
  } catch (err) {
    console.warn(`fix-node-pty: skipped (${err instanceof Error ? err.message : String(err)})`)
  }
}

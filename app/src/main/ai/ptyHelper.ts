import { chmodSync, existsSync, readdirSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'

/**
 * node-pty's prebuilt `spawn-helper` ships without the execute bit, and without it every spawn fails with
 * "posix_spawnp failed". `scripts/fix-node-pty.mjs` fixes a fresh install; this repairs it at runtime for
 * every other way the file got there (and for a packaged app where the helper lives in app.asar.unpacked).
 * Best effort: a read-only location is not an error here, the spawn will then say so.
 */
export function ensureSpawnHelperExecutable(platform: NodeJS.Platform = process.platform): void {
  if (platform === 'win32') return
  try {
    const req = createRequire(__filename)
    const root = dirname(req.resolve('node-pty/package.json')).replace('app.asar', 'app.asar.unpacked')
    const prebuilds = join(root, 'prebuilds')
    const dirs = existsSync(prebuilds) ? readdirSync(prebuilds).map((d) => join(prebuilds, d)) : []
    for (const dir of [...dirs, join(root, 'build', 'Release')]) {
      const helper = join(dir, 'spawn-helper')
      if (existsSync(helper)) chmodSync(helper, 0o755)
    }
  } catch {
    /* see above */
  }
}

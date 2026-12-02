// `pnpm package [-- <electron-builder args>]`: build the bundle and make the installers for THIS machine.
// RELEASE_LABEL (artifact names) defaults to the version in package.json; CI sets it from the git tag.
import { spawnSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const appDir = join(dirname(fileURLToPath(import.meta.url)), '..')
const pkg = JSON.parse(readFileSync(join(appDir, 'package.json'), 'utf8'))
const env = { ...process.env, RELEASE_LABEL: process.env.RELEASE_LABEL || pkg.version }
const exe = process.platform === 'win32' ? 'cadai-core.exe' : 'cadai-core'
const core = join(appDir, '..', 'packaging', 'core', 'dist', 'cadai-core', exe)
if (!existsSync(core)) {
  console.error(`The frozen core is missing: ${core}\nBuild it first: packaging/core/build.sh`)
  process.exit(1)
}
const pnpm = process.platform === 'win32' ? 'pnpm.cmd' : 'pnpm'
const run = (cmd, args) => {
  const r = spawnSync(cmd, args, { cwd: appDir, env, stdio: 'inherit', shell: process.platform === 'win32' })
  if (r.status !== 0) process.exit(r.status ?? 1)
}
run(pnpm, ['build'])
run(pnpm, ['exec', 'electron-builder', ...process.argv.slice(2)])

// electron-builder afterPack hook: runs on the unpacked app before the installers are made.
//  1. node-pty's `spawn-helper` must be executable (the npm tarball ships it 0644) and the frozen core too.
//  2. macOS: ad-hoc sign the whole bundle. Apple Silicon refuses to run an unsigned binary; without a Developer ID
//     certificate "-" is the only identity there is. Gatekeeper still shows "developer cannot be verified" (README).
const { chmodSync, existsSync, readdirSync, statSync } = require('node:fs')
const { join } = require('node:path')
const { execFileSync } = require('node:child_process')

function walk(dir, visit) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    const st = statSync(p, { throwIfNoEntry: false })
    if (!st) continue
    if (st.isDirectory()) walk(p, visit)
    else visit(p)
  }
}

exports.default = async function afterPack(context) {
  const { appOutDir, electronPlatformName, packager } = context
  const resources =
    electronPlatformName === 'darwin'
      ? join(appOutDir, `${packager.appInfo.productFilename}.app`, 'Contents', 'Resources')
      : join(appOutDir, 'resources')

  const pty = join(resources, 'app.asar.unpacked', 'node_modules', 'node-pty')
  if (electronPlatformName !== 'win32' && existsSync(pty)) {
    walk(pty, (p) => {
      if (p.endsWith('spawn-helper')) chmodSync(p, 0o755)
    })
  }
  const core = join(resources, 'core', electronPlatformName === 'win32' ? 'cadai-core.exe' : 'cadai-core')
  if (!existsSync(core)) throw new Error(`after-pack: the embedded core is missing: ${core}`)
  if (electronPlatformName !== 'win32') chmodSync(core, 0o755)

  if (electronPlatformName === 'darwin') {
    const app = join(appOutDir, `${packager.appInfo.productFilename}.app`)
    execFileSync('codesign', ['--force', '--deep', '--sign', '-', app], { stdio: 'inherit' })
    execFileSync('codesign', ['--verify', '--deep', '--strict', app], { stdio: 'inherit' })
  }
}

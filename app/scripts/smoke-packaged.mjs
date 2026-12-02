// Smoke test of a PACKAGED app (the real thing users get). No mocks, no AI session is started.
//   node scripts/smoke-packaged.mjs <app-executable> [--expect-sandbox auto|yes|no]
// App executable: macOS  release/mac-arm64/cadai-maker.app/Contents/MacOS/cadai-maker
//                 Linux  release/linux-unpacked/cadai-maker   (CI: SMOKE_ELECTRON_ARGS=--no-sandbox, under xvfb)
//                 Windows release\win-unpacked\cadai-maker.exe
// What it proves: the app opens with a separate data dir, its embedded daemon becomes healthy, the real line
// builds a model (packaging/smoke/smoke_core.py attached to the app's own daemon, through the embedded MCP
// binary), the window shows the project, the Settings launch command is the embedded binary, and quitting
// leaves no process of this data dir behind. Prints one JSON line with the timings.
import { _electron as electron } from '@playwright/test'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const exe = process.argv[2] ? resolve(process.argv[2]) : ''
if (!exe) {
  console.error('usage: node scripts/smoke-packaged.mjs <app-executable> [--expect-sandbox auto|yes|no]')
  process.exit(2)
}
if (!existsSync(exe)) {
  console.error(
    `not found: ${exe}; the folder holds: ${existsSync(dirname(exe)) ? readdirSync(dirname(exe)).join(', ') : '(missing)'}`
  )
  process.exit(2)
}
const sandboxIdx = process.argv.indexOf('--expect-sandbox')
const expectSandbox = sandboxIdx > 0 ? process.argv[sandboxIdx + 1] : 'auto'
const python = process.env.SMOKE_PYTHON || (process.platform === 'win32' ? 'python' : 'python3')
const extraArgs = (process.env.SMOKE_ELECTRON_ARGS || '').split(' ').filter(Boolean)

const dataDir = mkdtempSync(join(tmpdir(), 'cadai-pkg-data-'))
const userData = mkdtempSync(join(tmpdir(), 'cadai-pkg-user-'))
const say = (m) => console.log(`[app-smoke] ${m}`)
const failures = []
const check = (ok, what) => {
  say(`${ok ? 'ok  ' : 'FAIL'} ${what}`)
  if (!ok) failures.push(what)
}

const own = () => {
  // Processes whose command line carries this run's data dir (daemon, MCP server).
  if (process.platform === 'win32') return null
  const r = spawnSync('ps', ['-axo', 'pid=,command='], { encoding: 'utf8' })
  return r.stdout.split('\n').filter((l) => l.includes(dataDir) && !l.includes('smoke-packaged'))
}

const timings = {}
let app
try {
  const t0 = Date.now()
  app = await electron.launch({
    executablePath: exe,
    args: [`--user-data-dir=${userData}`, ...extraArgs],
    env: {
      ...process.env,
      CADAI_DATA_DIR: dataDir,
      CADAI_GUIDE: 'off',
      CADAI_SLICER_AUTO: 'off', // never download 100 MB in a smoke test
      CADAI_DAEMON_ARGS: JSON.stringify(['--idle-exit', '3', '--client-ttl', '3', '--no-update-check'])
    }
  })
  const page = await app.firstWindow()
  timings.window_s = (Date.now() - t0) / 1000
  await page.getByTestId('connection').waitFor({ timeout: 180_000 })
  await page.waitForFunction(
    () => document.querySelector('[data-testid="connection"]')?.getAttribute('data-status') === 'connected',
    null,
    { timeout: 180_000 }
  )
  timings.connected_s = (Date.now() - t0) / 1000
  check(
    true,
    `window open in ${timings.window_s.toFixed(1)}s, embedded daemon connected after ${timings.connected_s.toFixed(1)}s`
  )

  const resources = await app.evaluate(() => process.resourcesPath)
  const core = join(resources, 'core', process.platform === 'win32' ? 'cadai-core.exe' : 'cadai-core')

  const launch = await page.evaluate(() => window.cadai.getMcpLaunch())
  check(
    launch.command === core && launch.args[0] === 'mcp' && launch.coreFound,
    `Settings MCP command is the embedded binary (${launch.command} ${launch.args.join(' ')})`
  )

  // The real line through the app's own daemon, driven by the embedded MCP binary's gate discovery.
  const t1 = Date.now()
  const r = spawnSync(
    python,
    [
      '-I',
      join(here, '..', '..', 'packaging', 'smoke', 'smoke_core.py'),
      core,
      '--attach',
      dataDir,
      '--expect-sandbox',
      expectSandbox
    ],
    { encoding: 'utf8', timeout: 600_000 }
  )
  process.stdout.write(r.stdout ?? '')
  process.stderr.write(r.stderr ?? '')
  timings.line_s = (Date.now() - t1) / 1000
  check(r.status === 0, `core smoke (MCP + real line) against the app's daemon: exit ${r.status}`)

  await page.getByTestId('project-button').filter({ hasText: 'smoke' }).waitFor({ timeout: 30_000 })
  check(true, 'the window shows the project the line created')
  const build = page.getByTestId('station-build')
  const status = await build.getAttribute('data-status', { timeout: 30_000 })
  check(['passed', 'halted', 'failed'].includes(status ?? ''), `station build in the window: ${status}`)
  if (expectSandbox === 'yes') check(status === 'passed', 'the window shows the build station passed')
} catch (err) {
  check(false, `exception: ${err instanceof Error ? err.stack : String(err)}`)
} finally {
  if (app) await app.close().catch(() => {})
  const t2 = Date.now()
  let left = own()
  while (left && left.length && Date.now() - t2 < 40_000) {
    await new Promise((res) => setTimeout(res, 1000))
    left = own()
  }
  timings.exit_wait_s = (Date.now() - t2) / 1000
  if (left)
    check(
      left.length === 0,
      `no process of this data dir remains after quit (${timings.exit_wait_s.toFixed(1)}s)${left.length ? ': ' + left.join(' | ') : ''}`
    )
  rmSync(dataDir, { recursive: true, force: true })
  rmSync(userData, { recursive: true, force: true })
}
console.log(JSON.stringify({ app_smoke: failures.length === 0 ? 'ok' : 'failed', ...timings, failures }))
process.exit(failures.length ? 1 : 0)

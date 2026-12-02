// Same flows against the REAL daemon (`core/.venv/bin/python -m cadai_core.daemon --demo-stations`).
// Opt-in: `CADAI_E2E_REAL=1 pnpm exec playwright test e2e/real-daemon.spec.ts`. Skipped otherwise.
import { type ElectronApplication, _electron as electron, expect, test } from '@playwright/test'
import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { appDir, startRun, station } from './fixtures'

test.skip(process.env.CADAI_E2E_REAL !== '1', 'set CADAI_E2E_REAL=1 to run against the real daemon')
test.skip(!existsSync(join(appDir, '..', 'core', '.venv', 'bin', 'python')), 'core/.venv missing')

let app: ElectronApplication
let dirs: string[] = []
test.afterEach(async () => {
  await app?.close().catch(() => {})
  for (const d of dirs) rmSync(d, { recursive: true, force: true })
  dirs = []
})

async function open(extraArgs: string[]) {
  const data = mkdtempSync(join(tmpdir(), 'cadai-real-data-'))
  const user = mkdtempSync(join(tmpdir(), 'cadai-real-user-'))
  dirs.push(data, user)
  app = await electron.launch({
    args: [appDir, `--user-data-dir=${user}`],
    cwd: appDir,
    env: {
      ...process.env,
      CADAI_GUIDE: 'off', // the start guide would cover the empty state these tests check
      CADAI_SLICER_AUTO: 'off', // no 100 MB download in a test
      CADAI_DATA_DIR: data,
      CADAI_DAEMON_ARGS: JSON.stringify([
        '--demo-stations',
        '--demo-delay',
        '0.3',
        '--idle-exit',
        '1',
        ...extraArgs
      ])
    }
  })
  const page = await app.firstWindow()
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'connected', {
    timeout: 60_000
  })
  return page
}

test('real daemon: gate stop shows the numbers, retry completes', async () => {
  const page = await open(['--demo-fail-at', 'numeric_verify'])
  await startRun(page)
  await expect(station(page, 'numeric_verify')).toHaveAttribute('data-status', 'failed')
  const m = page.getByTestId('measure')
  await expect(m).toContainText('Beklenen40,00 mm')
  await expect(m).toContainText('Ölçülen38,50 mm')
  await expect(m).toContainText('Tolerans±0,10 mm')
  await expect(page.getByTestId('halt-fix')).toContainText('increase the width')
  await page.getByTestId('retry').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
})

test('real daemon: question flow', async () => {
  const page = await open(['--demo-ask-at', 'analysis'])
  await startRun(page)
  await expect(page.getByTestId('dock-wait')).toBeVisible()
  await page.getByTestId('question-input').fill('2,5')
  await page.getByTestId('question-submit').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
})

test('real daemon: waive a waivable check, the line continues', async () => {
  const page = await open(['--demo-waive-at', 'numeric_verify'])
  await startRun(page)
  await expect(page.getByTestId('dock-halt')).toBeVisible()
  await expect(page.getByTestId('accept')).toBeEnabled()
  await page.getByTestId('accept').click()
  await page.getByTestId('waive-reason').fill('deneme gerekçesi')
  await page.getByTestId('waive-confirm').click()
  await expect(station(page, 'numeric_verify')).toHaveAttribute('data-status', 'passed_waived')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
})

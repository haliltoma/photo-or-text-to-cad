import { type ElectronApplication, type Page, _electron as electron, expect, test } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'

const appDir = resolve(__dirname, '..')
const evidenceDir = resolve(appDir, '../evidence')

let app: ElectronApplication
let page: Page

test.beforeEach(async () => {
  app = await electron.launch({ args: [appDir], cwd: appDir })
  page = await app.firstWindow()
  page.on('console', (m) => m.type() === 'error' && console.log('[renderer error]', m.text()))
  await expect(page.getByTestId('start-button')).toBeEnabled() // daemon handshake done
})

test.afterEach(async () => {
  await app.close().catch(() => {})
})

/** Counts canvas pixels that differ from the scene background (0x1e2430). */
async function modelPixels(): Promise<number> {
  return page.evaluate(() => {
    const src = document.querySelector<HTMLCanvasElement>('[data-testid=viewer] canvas')!
    const copy = document.createElement('canvas')
    copy.width = src.width
    copy.height = src.height
    const ctx = copy.getContext('2d')!
    ctx.drawImage(src, 0, 0)
    const { data } = ctx.getImageData(0, 0, copy.width, copy.height)
    let n = 0
    for (let i = 0; i < data.length; i += 4) {
      if (Math.abs(data[i]! - 0x1e) + Math.abs(data[i + 1]! - 0x24) + Math.abs(data[i + 2]! - 0x30) > 24) n++
    }
    return n
  })
}

const isAlive = (pid: number): boolean => {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

test('line stops at the failing station, retry completes it, viewer renders the GLB', async () => {
  mkdirSync(evidenceDir, { recursive: true })
  expect(await modelPixels(), 'viewer is empty before a model exists').toBe(0)

  await page.getByTestId('fail-select').selectOption('6')
  await page.getByTestId('start-button').click()

  await expect(page.getByTestId('station-6')).toHaveAttribute('data-status', 'failed')
  await expect(page.getByTestId('run-status')).toHaveText('failed')
  for (let i = 1; i <= 5; i++) await expect(page.getByTestId(`station-${i}`)).toHaveAttribute('data-status', 'passed')
  for (let i = 7; i <= 11; i++) await expect(page.getByTestId(`station-${i}`)).toHaveAttribute('data-status', 'pending')
  await expect(page.getByTestId('failure-reason')).toContainText('Görsel doğrulama')

  // The model is produced at station 4, so it is already visible while station 6 is failed.
  await expect(page.getByTestId('viewer')).toHaveAttribute('data-model-loaded', 'true')
  const before = await modelPixels()
  expect(before).toBeGreaterThan(2000)

  // Zoom in with the wheel: the part must cover more pixels.
  const box = (await page.getByTestId('viewer').boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await page.mouse.wheel(0, -400)
  await expect.poll(modelPixels).toBeGreaterThan(before * 1.1)

  await page.screenshot({ path: resolve(evidenceDir, 'line-failed-at-station-6.png') })

  await page.getByTestId('retry-button').click()
  await expect(page.getByTestId('run-status')).toHaveText('completed')
  for (let i = 1; i <= 11; i++) await expect(page.getByTestId(`station-${i}`)).toHaveAttribute('data-status', 'passed')
  await expect(page.getByTestId('retry-button')).toHaveCount(0)
  await page.screenshot({ path: resolve(evidenceDir, 'line-completed.png') })
})

test('renderer is isolated from Node', async () => {
  const exposed = await page.evaluate(() => ({
    require: typeof (window as unknown as { require?: unknown }).require,
    process: typeof (window as unknown as { process?: unknown }).process,
    bridge: Object.keys(window.cadai).sort()
  }))
  expect(exposed).toEqual({ require: 'undefined', process: 'undefined', bridge: ['getDaemon', 'onDaemonExit'] })
})

test('UI shows an error when the daemon is killed from outside', async () => {
  const { status, info } = (await page.evaluate(() => window.cadai.getDaemon())) as { status: string; info: { pid: number } }
  expect(status).toBe('up')
  await expect(page.getByTestId('daemon-error')).toHaveCount(0)
  process.kill(info.pid, 'SIGKILL')
  await expect(page.getByTestId('daemon-error')).toContainText('beklenmedik')
  await expect(page.getByTestId('start-button')).toBeDisabled()
  await page.screenshot({ path: resolve(evidenceDir, 'daemon-killed.png') })
})

test('daemon dies when the app quits', async () => {
  const { info } = (await page.evaluate(() => window.cadai.getDaemon())) as { info: { pid: number } }
  expect(isAlive(info.pid)).toBe(true)
  await app.close()
  await expect.poll(() => isAlive(info.pid), { timeout: 10_000 }).toBe(false)
})

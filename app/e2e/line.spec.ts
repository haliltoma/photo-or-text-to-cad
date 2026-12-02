import { expect, test } from '@playwright/test'
import { STATIONS, type Launched, isAlive, launch, startRun, station, waitDead } from './fixtures'

let h: Launched
test.afterEach(async () => {
  await h?.close()
})

test('(a) run starts, line advances, stops at the gate with the right numbers, retry completes', async () => {
  h = await launch({ failAt: 'numeric_verify', stationMs: 250 })
  const { page } = h
  await startRun(page)

  await expect(station(page, 'intake')).toHaveAttribute('data-status', 'running')
  await expect(page.getByTestId('dock-run')).toBeVisible()
  await expect(station(page, 'intake')).toHaveAttribute('data-status', 'passed')

  await expect(station(page, 'numeric_verify')).toHaveAttribute('data-status', 'failed')
  for (const id of STATIONS.slice(0, 4))
    await expect(station(page, id)).toHaveAttribute('data-status', 'passed')
  for (const id of STATIONS.slice(5))
    await expect(station(page, id)).toHaveAttribute('data-status', 'pending')
  await expect(page.getByTestId('run-pill')).toContainText('Hat durdu')

  const halt = page.getByTestId('dock-halt')
  await expect(halt).toBeVisible()
  await expect(halt.getByRole('heading')).toHaveText('Hat durdu: Delik 2 konumu (X) tutmadı')
  const m = page.getByTestId('measure')
  await expect(m).toContainText('Beklenen45,00 mm')
  await expect(m).toContainText('Ölçülen42,40 mm')
  await expect(m).toContainText('Tolerans±0,10 mm')
  await expect(page.getByTestId('halt-fix')).toContainText('hole_pitch')
  await expect(page.getByTestId('rerun')).toContainText('4. istasyondan yeniden çalıştır (Üretim)')
  await expect(station(page, 'numeric_verify')).toHaveAccessibleName(/İstasyon 5 Sayısal doğrulama Kaldı/)
  // The report follows the stop (SPEC §4): remaining / not checked / passed in separate groups.
  await expect(page.getByTestId('tab-report')).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('group-failed')).toContainText('Delik 2 konumu (X)')
  await expect(page.getByTestId('group-not-checked')).toContainText('Duvar kalınlığı')
  await expect(page.getByTestId('group-passed')).toContainText('Hacim')
  await expect(page.getByTestId('live-region')).toContainText('Hat durdu')

  await page.getByTestId('retry').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  for (const id of STATIONS) await expect(station(page, id)).toHaveAttribute('data-status', 'passed')
  await expect(station(page, 'numeric_verify')).toContainText('2 deneme')
  await expect(page.getByTestId('dock-done')).toContainText('Teslime hazır')
  await expect(page.getByTestId('viewer')).toHaveAttribute('data-model-state', 'loaded')
})

test('(a2) accepting a waivable warning: reason required, station becomes "Uyarıyla geçti", line continues', async () => {
  h = await launch({ failAt: 'numeric_verify' })
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('dock-halt')).toBeVisible()
  await expect(page.getByTestId('accept')).toBeEnabled()
  await page.getByTestId('accept').click()
  const confirm = page.getByTestId('waive-confirm')
  await expect(confirm).toBeDisabled()
  await page.getByTestId('waive-reason').fill('ab')
  await expect(confirm).toBeDisabled()
  await page.getByTestId('waive-reason').fill('delik ayar vidasıyla düzeltilecek')
  await confirm.click()
  await expect(station(page, 'numeric_verify')).toHaveAttribute('data-status', 'passed_waived')
  await expect(station(page, 'numeric_verify')).toContainText('Uyarıyla geçti')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await expect(page.getByTestId('dock-done')).toContainText('1 tanesi uyarıyla')
  await station(page, 'numeric_verify').click()
  await expect(page.getByTestId('group-waived')).toContainText('delik ayar vidasıyla düzeltilecek')
})

test('(a3) a non-waivable check keeps the accept button disabled and says why', async () => {
  h = await launch({ failAt: 'numeric_verify', waivable: false })
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('dock-halt')).toBeVisible()
  await expect(page.getByTestId('accept')).toBeDisabled()
  await expect(page.getByTestId('accept-why')).toContainText('kabul edilemez')
  await expect(page.getByTestId('retry')).toBeEnabled()
})

test('(b) question flow: answer with a decimal comma, the line continues', async () => {
  h = await launch({ askAt: 'analysis' })
  const { page } = h
  await startRun(page)
  await expect(station(page, 'analysis')).toHaveAttribute('data-status', 'waiting_user')
  await expect(page.getByTestId('dock-wait')).toBeVisible()
  await expect(page.getByTestId('question-text')).toHaveText('Duvar kalınlığı kaç mm?')
  await expect(page.getByTestId('tab-input')).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('question-input')).toBeFocused()

  await page.getByTestId('question-input').fill('abc')
  await page.getByTestId('question-submit').click()
  await expect(page.getByTestId('question-input')).toHaveAttribute('aria-invalid', 'true')

  await page.getByTestId('question-input').fill('3,5')
  await page.getByTestId('question-submit').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  expect((await h.stats()).runs[0]!.answers).toEqual({ wall_mm: '3.5' })
})

test('(c) daemon dies: error state, restart brings the link back', async () => {
  h = await launch({ stationMs: 400 })
  const { page } = h
  await startRun(page)
  await expect(station(page, 'intake')).toHaveAttribute('data-status', 'running')
  const { pid } = await h.stats()
  await h.control('/die')
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'lost')
  const banner = page.getByTestId('conn-banner')
  await expect(banner).toHaveAttribute('data-kind', 'down')
  await expect(banner).toContainText('beklenmedik şekilde kapandı')
  expect(await waitDead(pid)).toBe(true)
  await expect(page.getByTestId('live-region')).toContainText('bağlantısı koptu')

  await page.getByTestId('restart-daemon').click()
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'connected')
  await expect(page.getByTestId('conn-banner')).toHaveCount(0)
  const fresh = await h.stats()
  expect(fresh.pid).not.toBe(pid)
  await expect(page.getByTestId('new-project')).toBeVisible() // the mock keeps no data; the UI recovers cleanly
})

test('(d) SSE drops: the UI reconnects with Last-Event-ID and misses no event', async () => {
  h = await launch({ stationMs: 240 })
  const { page } = h
  await startRun(page)
  await expect(station(page, 'analysis')).toHaveAttribute('data-status', 'running')
  await h.control('/hold-sse?ms=1500') // events pile up while the client is cut off
  await h.control('/drop-sse')
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'lost')
  await expect(page.getByTestId('conn-banner')).toHaveAttribute('data-kind', 'lost')
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'connected')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  for (const id of STATIONS) await expect(station(page, id)).toHaveAttribute('data-status', 'passed')

  const stats = await h.stats()
  const run = stats.runs[0]!
  await expect(page.getByTestId('run-meta')).toContainText(`olay ${run.lastSeq}`) // every event applied exactly once
  const reconnects = stats.sseConnects.filter((c) => c.lastEventId !== null)
  expect(reconnects.length).toBeGreaterThan(0)
  expect(Number(reconnects[0]!.lastEventId)).toBeGreaterThan(0)
})

test('(e) the whole (a) flow works with the keyboard alone', async () => {
  h = await launch({ failAt: 'numeric_verify' })
  const { page } = h
  const tabTo = async (testId: string): Promise<void> => {
    for (let i = 0; i < 60; i++) {
      if (await page.evaluate((id) => document.activeElement?.getAttribute('data-testid') === id, testId))
        return
      await page.keyboard.press('Tab')
    }
    throw new Error(`never reached ${testId} with Tab`)
  }
  await tabTo('project-name')
  await page.keyboard.type('Klavye')
  await page.keyboard.press('Enter')
  // The project and its first run are created asynchronously; Tab only once the input form exists.
  await expect(page.getByTestId('brief-text')).toBeVisible()
  await tabTo('brief-text')
  await page.keyboard.type('L braket, 4 delikli')
  await page.keyboard.press('Control+Enter')

  await expect(page.getByTestId('dock-halt')).toBeVisible()
  // Region navigation: F6 walks line -> viewport -> dock -> side panel.
  await page.locator('[data-region="line"]').focus()
  await page.keyboard.press('F6')
  await expect(page.getByTestId('viewer')).toBeFocused()
  await page.keyboard.press('F6')
  await expect(page.getByTestId('dock')).toBeFocused()
  await page.keyboard.press('F6')
  await expect(page.locator('[data-region="side"]')).toBeFocused()
  // Station list by arrows, report by Enter.
  await station(page, 'numeric_verify').focus()
  await page.keyboard.press('ArrowUp')
  await expect(station(page, 'build')).toBeFocused()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Control+2')
  await expect(page.getByTestId('tab-report')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Control+1')
  await expect(page.getByTestId('tab-input')).toHaveAttribute('aria-selected', 'true')
  // Ctrl+R retries (and never reloads the page).
  await page.keyboard.press('Control+r')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await page.keyboard.press('?')
  await expect(page.getByTestId('shortcuts')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('shortcuts')).toBeHidden()
})

test('daemon child is killed when the app quits (no orphan)', async () => {
  h = await launch()
  const { pid } = await h.stats()
  expect(isAlive(pid)).toBe(true)
  await h.close()
  expect(await waitDead(pid)).toBe(true)
})

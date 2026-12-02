import { type Page, expect, test } from '@playwright/test'
import { mkdirSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import {
  type Launched,
  evidenceDir,
  expectNoViolations,
  launch,
  layoutOverflow,
  setTheme,
  startRun
} from './fixtures'

let h: Launched
test.afterEach(async () => {
  await h?.close()
})

const shot = (page: Page, name: string, theme: 'Açık' | 'Koyu') =>
  page.screenshot({ path: join(evidenceDir, `${name}-${theme === 'Koyu' ? 'koyu' : 'acik'}.png`) })

async function both(page: Page, name: string): Promise<void> {
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(400) // theme observer, canvas repaint, transitions
    await shot(page, name, theme)
  }
  await setTheme(page, 'Açık')
}

const settings = async (page: Page): Promise<void> => {
  await page.getByTestId('tab-settings').click()
  await expect(page.getByTestId('print-settings')).toBeVisible()
}

test('slicer: no slicer -> installs by itself, calm progress, then ready; the app stays usable meanwhile', async () => {
  mkdirSync(evidenceDir, { recursive: true })
  h = await launch({ print: 1, slicer: 'missing', downloadMs: 4000 })
  const { page } = h
  // The install starts without any click and shows up in the status bar.
  const chip = page.getByTestId('slicer-chip')
  await expect(chip).toContainText('Dilimleyici hazırlanıyor')
  await settings(page)
  const progress = page.getByTestId('slicer-progress')
  await expect(progress).toBeVisible()
  await expect(page.getByTestId('slicer-stage-text')).toContainText(/İndiriliyor %\d+/)
  await expect(progress).toContainText('Bu sırada uygulamayı kullanmaya devam edebilirsin')
  await both(page, '31-dilimleyici-kuruluyor')
  await expectNoViolations(page, 'slicer progress')
  // Meanwhile the user can already start work: model production does not need the slicer.
  await startRun(page)
  await expect(page.getByTestId('station-intake')).toBeVisible()
  await expect(chip).toContainText('Dilimleyici hazır (2.5.3)', { timeout: 20_000 })
  await expect(page.getByTestId('slicer-active')).toHaveText('2.5.3')
  await expect(page.getByTestId('slicer-progress')).toHaveCount(0)
  await both(page, '32-dilimleyici-hazir')
})

test('slicer: offline -> a plain message, retry works', async () => {
  h = await launch({ print: 1, slicer: 'missing', slicerFail: 'offline', downloadMs: 1200 })
  const { page } = h
  await settings(page)
  const fail = page.getByTestId('slicer-failure')
  await expect(fail).toBeVisible({ timeout: 15_000 })
  await expect(fail).toContainText('İnternete ulaşılamadı')
  await expect(page.getByTestId('slicer-chip')).toContainText('Dilimleyici kurulamadı')
  await page.getByRole('button', { name: 'Ayrıntı' }).click()
  await expect(fail).toContainText('URLError')
  await both(page, '33-dilimleyici-hata')
  await expectNoViolations(page, 'slicer failure')
  await h.control('/scenario?slicerFail=null')
  await page.getByTestId('slicer-retry').click()
  await expect(page.getByTestId('slicer-active')).toHaveText('2.5.3', { timeout: 20_000 })
})

test('slicer: a new version is installed quietly in the background; a bad one keeps the old one', async () => {
  h = await launch({ print: 1, slicerNew: '2.6.0', downloadMs: 800 })
  const { page } = h
  await expect(page.getByTestId('toast')).toContainText('Dilimleyici arka planda güncellendi (2.6.0)', {
    timeout: 20_000
  })
  await settings(page)
  await expect(page.getByTestId('slicer-active')).toHaveText('2.6.0')
  await expect(page.getByTestId('slicer-previous')).toHaveText('2.5.3')
  // Not safe: the trial slice fails, the working version stays.
  await h.control('/scenario?slicerNew=2.7.0&slicerFail=smoke')
  await page.getByTestId('slicer-check').click()
  await expect(page.getByTestId('slicer-failure')).toContainText('Bu sürüm güvenli bulunmadı', {
    timeout: 20_000
  })
  await expect(page.getByTestId('slicer-failure')).toContainText('önceki sürüm kullanılıyor')
  await expect(page.getByTestId('slicer-active')).toHaveText('2.6.0')
})

// ------------------------------------------------------------------------------------------ the line

const LINE = { realArtifacts: true, print: 1, setupSaved: 1, stationMs: 100 }
let dataDir: string
test.beforeEach(() => {
  dataDir = mkdtempSync(join(tmpdir(), 'cadai-e2e-data-'))
})
test.afterEach(() => {
  rmSync(dataDir, { recursive: true, force: true })
})
const launchLine = (extra: Record<string, unknown> = {}) =>
  launch({ ...LINE, ...extra }, { CADAI_DATA_DIR: dataDir })

async function modelLoaded(page: Page): Promise<void> {
  await expect(page.getByTestId('viewer')).toHaveAttribute('data-model-state', 'loaded')
  await expect(page.getByTestId('viewer-canvas')).toHaveAttribute('data-model', /.+/)
}
const camera = (page: Page): Promise<string> =>
  page.getByTestId('viewer-canvas').evaluate((el) => (el as HTMLElement).dataset.camera ?? '')

test('line: setup card (structured) -> approve -> printability report -> slice report -> delivery with G-code', async () => {
  h = await launchLine({ printFlow: 'needs_setting' })
  const { page } = h
  await startRun(page, '60x40x34 mm L braket')
  // The confirmation card is structured and marked as the user's own decision.
  const card = page.getByTestId('setup-card')
  await expect(card).toBeVisible()
  await expect(page.getByTestId('decision-tag').first()).toContainText('Senin kararın')
  const sum = page.getByTestId('setup-card-summary')
  await expect(sum).toContainText('Prusa MK4S 0.4 nozzle')
  await expect(sum).toContainText('250 × 210 × 220 mm')
  await expect(sum).toContainText('240 °C (ilk katman 245 °C)')
  await expect(sum).toContainText('70 °C')
  await expect(page.getByTestId('setup-approve')).toBeVisible()
  await modelLoaded(page)
  await both(page, '34-kurulum-onay-karti')
  await expectNoViolations(page, 'setup card')
  await page.getByTestId('setup-approve').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 20_000 })

  // Printability report: verdict, findings by severity with numbers and sources, orientation table, applied settings.
  await page.getByTestId('station-printability').click()
  const view = page.getByTestId('printability-view')
  await expect(view).toBeVisible()
  await expect(page.getByTestId('printability-verdict')).toContainText('1 ayar gerekiyor')
  const sev = await page.getByTestId('finding-severity').allTextContents()
  expect(sev).toEqual(['Ayar gerekli', 'Uyarı', 'Bilgi'])
  const thin = page.getByTestId('finding-thin_wall.1')
  await expect(thin).toContainText('0,40 mm')
  await expect(thin).toContainText('0,45 mm')
  await expect(thin).toContainText('yazıcınızın hat genişliği 0,45 mm')
  await expect(page.getByTestId('finding-overhang.2').getByTestId('finding-approx')).toContainText(
    'Yaklaşık ölçüm'
  )
  await expect(page.getByTestId('orientation-chosen')).toContainText('Uzun yüz tablada')
  await expect(page.getByTestId('orientation-table').getByRole('row')).toHaveCount(4)
  await expect(page.getByTestId('applied-settings')).toContainText('Destek açılacak: 12 mm’lik sarkma.')
  await expect(page.getByTestId('not-measured')).toBeVisible()

  // The finding turns the camera and highlights its region on the model.
  await modelLoaded(page)
  const before = await camera(page)
  await page.getByTestId('finding-focus-overhang.2').click()
  await expect(page.getByTestId('viewer-canvas')).toHaveAttribute('data-focus', 'overhang.2')
  await expect.poll(() => camera(page)).not.toBe(before)
  await expect(page.getByTestId('viewer-canvas')).toHaveAttribute('data-print', /^model:\d+$/)
  await both(page, '35-basilabilirlik-raporu')
  // Print orientation + bed volume box; the overhang map.
  await page.getByTestId('oriented-switch').check()
  await expect(page.getByTestId('viewer-canvas')).toHaveAttribute('data-print', /^oriented:/)
  await expect(page.getByTestId('bed-note')).toContainText('250 × 210 × 220')
  await page.getByTestId('tool-overhang').click()
  await expect(page.getByTestId('overhang-legend')).toBeVisible()
  await both(page, '36-sarkma-haritasi')
  await expectNoViolations(page, 'printability report + overhang map')

  // Slice report.
  await page.getByTestId('station-slice').click()
  await expect(page.getByTestId('slice-time')).toHaveText('1 sa 12 dk')
  await expect(page.getByTestId('slice-filament')).toHaveText('5,2 m (15,5 g)')
  await expect(page.getByTestId('slice-support')).toContainText('var')
  await expect(page.getByTestId('slice-nozzle')).toHaveText('240 °C (ilk katman 245 °C)')
  await expect(page.getByTestId('slice-bed')).toContainText('70 °C')
  await expect(page.getByTestId('slice-version')).toHaveText('OrcaSlicer 2.5.3')
  await expect(page.getByTestId('slice-verify')).toHaveAttribute('data-verified', 'true')
  await expect(page.getByTestId('tool-layers')).toContainText('yakında')
  await both(page, '37-dilim-raporu')
  await expectNoViolations(page, 'slice report')

  // Delivery: the G-code is listed next to the model files.
  await expect(page.getByTestId('delivery-file-l_braket_60x40x34_m4.gcode')).toBeVisible()
  await expect(page.getByTestId('delivery-file-l_braket_60x40x34_m4_project.3mf')).toBeVisible()
  await expect(page.getByTestId('delivery-printer')).toContainText('Prusa MK4S 0.4 nozzle')
  await expect(page.getByTestId('delivery-time')).toHaveText('1 sa 12 dk')
  await expect(page.getByTestId('gcode-help')).toContainText('G-code: yazıcının doğrudan okuduğu dosya.')
  await both(page, '38-teslim-gcode')
  await expectNoViolations(page, 'delivery with G-code')
})

async function resize(w: number, ht: number): Promise<void> {
  await h.app.evaluate(
    ({ BrowserWindow }, [ww, hh]) => BrowserWindow.getAllWindows()[0]!.setContentSize(ww!, hh!),
    [w, ht]
  )
  await h.page.waitForTimeout(300)
}

// ------------------------------------------------------------------------------------------ the printer picker

test('printer: search as you type, grouped filaments, plate with temperature, save as default -> top bar badge', async () => {
  h = await launch({ print: 1 })
  const { page } = h
  await settings(page)
  await expect(page.getByTestId('printer-none')).toBeVisible()
  await page.getByTestId('pp-search').fill('mk4')
  await expect(page.getByTestId('pp-machine-item')).toHaveCount(2)
  await page.getByTestId('pp-search').fill('Prusa MK4S 0.4')
  await expect(page.getByTestId('pp-machine-item')).toHaveCount(1)
  await page.getByTestId('pp-machine-item').click()
  // Filaments: grouped by material; the ones whose fit is unknown are apart and explained.
  const filaments = page.getByTestId('pp-filaments')
  await expect(filaments).toBeVisible()
  await expect(filaments.getByRole('group', { name: 'PETG' })).toBeVisible()
  await expect(filaments.getByRole('group', { name: 'PLA' })).toBeVisible()
  const unknown = page.getByTestId('pp-unknown')
  await expect(unknown).toContainText('Uyumluluğu bilinmeyenler')
  await expect(unknown).toContainText('dilimleyici baskı sırasında kontrol eder')
  await expect(unknown).toContainText('Bambu PLA Basic')
  await expect(filaments.getByRole('group', { name: 'PETG' })).not.toContainText('Bambu')
  await page.getByTestId('pp-filament-item').filter({ hasText: 'Generic PETG' }).click()
  // Quality profiles with their layer height.
  const processes = page.getByTestId('pp-processes')
  await expect(processes.getByTestId('pp-process-item')).toHaveCount(3)
  await expect(processes).toContainText('0,28 mm')
  await processes.getByTestId('pp-process-item').filter({ hasText: '0,20 mm' }).click()
  // Two plates: the user picks; each shows its temperature.
  const plates = page.getByTestId('pp-plate-item')
  await expect(plates).toHaveCount(2)
  await expect(page.getByTestId('pp-save')).toBeDisabled()
  await page.getByRole('radio', { name: /High Temp Plate/ }).check()
  const sum = page.getByTestId('pp-summary')
  await sum.scrollIntoViewIfNeeded()
  await expect(sum).toContainText('90 °C (ilk katman 85 °C)')
  await page.getByTestId('pp-save').scrollIntoViewIfNeeded()
  await both(page, '39-yazici-secici')
  await expect(sum).toContainText('250 × 210 × 220 mm')
  await expect(sum).toContainText('240 °C (ilk katman 245 °C)')
  await expect(sum).toContainText('90 °C (ilk katman 85 °C)')
  await expect(page.getByTestId('pp-save')).toBeEnabled()
  await expectNoViolations(page, 'printer picker')
  await page.getByTestId('pp-save').click()
  await expect(page.getByTestId('printer-badge')).toHaveText('MK4S · PETG · 0,20')
  await expect(page.getByTestId('saved-setup')).toContainText('High Temp Plate')
  await expect(page.getByTestId('saved-setup')).toContainText('0,40 mm'.replace('0,40', '0,4'))
  await both(page, '40-yazici-kaydedildi')
})

test('printer: the line asks for a setup -> "Yazıcımı kendim seçeyim" -> card -> approve -> done', async () => {
  h = await launchLine({ setupSaved: 0 })
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('agent-title')).toHaveText('Yapay zekâ bekleniyor: Baskı kurulumu')
  await both(page, '41-kurulum-bekleniyor')
  await page.getByTestId('selfpick-open').click()
  const picker = page.getByTestId('sp-picker')
  await page.getByTestId('sp-search').fill('Prusa MK4S 0.4')
  await expect(picker.getByTestId('pp-machine-item')).toHaveCount(1)
  await picker.getByTestId('pp-machine-item').click()
  await picker.getByTestId('pp-filament-item').filter({ hasText: 'Generic PLA' }).click()
  await picker.getByTestId('pp-process-item').filter({ hasText: '0,20 mm' }).click()
  await page.getByRole('radio', { name: /Textured PEI/ }).check()
  await page.getByTestId('sp-save').click()
  // The line looks again and shows the confirmation card for the user's own choice.
  await expect(page.getByTestId('setup-card')).toBeVisible()
  await expect(page.getByTestId('setup-card-summary')).toContainText('Generic PLA')
  await page.getByTestId('setup-approve').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 20_000 })
})

test('card: "Değiştir" opens the picker, the new choice is asked again', async () => {
  h = await launchLine()
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('setup-card')).toBeVisible()
  await page.getByTestId('setup-change').click()
  await page.getByTestId('sc-machine-change').click()
  const picker = page.getByTestId('sc-picker')
  await page.getByTestId('sc-search').fill('Voron')
  await expect(picker.getByTestId('pp-machine-item')).toHaveCount(1)
  await picker.getByTestId('pp-machine-item').click()
  await picker.getByTestId('pp-filament-item').filter({ hasText: 'Generic ABS' }).click()
  await picker.getByTestId('pp-process-item').first().click()
  await page.getByTestId('sc-save').click()
  await expect(page.getByTestId('setup-card-summary')).toContainText('Voron 2.4 350', { timeout: 15_000 })
  await expect(page.getByTestId('setup-card-summary')).toContainText('Generic ABS')
})

test('card: a plausibility warning is loud, and the decision marker points at the question', async () => {
  h = await launchLine({ badTemps: 1 })
  const { page } = h
  await page.getByTestId('ai-toggle').click()
  await startRun(page)
  await expect(page.getByTestId('setup-card')).toBeVisible()
  const warn = page.getByTestId('setup-card-summary-warnings')
  await expect(warn).toContainText('Tabla 45 °C; PETG için alışılmış 70–90 °C')
  await expect(warn).toContainText('Uyarı:')
  await expect(page.getByTestId('ai-decision')).toContainText('Kararın bekleniyor ↑')
  await both(page, '42-kurulum-uyarisi-ve-karar-isareti')
  await expectNoViolations(page, 'setup card with warning')
})

// ------------------------------------------------------------------------------------------ feedback

test('feedback: numbered suggestions as cards; apply -> "yeniden çalıştırma gerekiyor" (not an error) -> one click re-runs', async () => {
  h = await launchLine({ printFlow: 'suggest' })
  const { page } = h
  await startRun(page)
  await page.getByTestId('setup-approve').click()
  const card = page.getByTestId('feedback-card')
  await expect(card).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('feedback-item')).toHaveCount(2)
  await expect(page.getByTestId('feedback-effect').first()).toContainText('2,1 cm³ -> 0 cm³')
  await expect(page.getByTestId('feedback-summary')).toContainText('1 sa 12 dk')
  // Nothing ticked: "Seçilenleri uygula" says so instead of doing something.
  await page.getByTestId('feedback-apply').click()
  await expect(page.getByTestId('feedback-hint')).toBeVisible()
  await both(page, '43-geri-besleme-onerileri')
  await expectNoViolations(page, 'feedback card')
  await page.getByTestId('feedback-pick-1').check()
  await page.getByTestId('feedback-apply').click()
  const rerun = page.getByTestId('dock-rerun')
  await expect(rerun).toBeVisible()
  await expect(page.getByTestId('rerun-info')).toHaveText('Yön değişti; basılabilirlik yeniden denetleniyor.')
  await expect(page.getByTestId('dock-halt')).toHaveCount(0) // not an error
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.getByTestId('run-pill')).toHaveText('Yeniden çalıştırma gerekiyor')
  await expect(page.getByTestId('station-feedback')).toHaveAttribute('data-calm', 'rerun')
  await expect(page.getByTestId('station-feedback')).toContainText('Yeniden çalıştırma gerekiyor')
  await expect(page.getByTestId('station-feedback')).not.toContainText('Kaldı')
  await page.getByTestId('station-feedback').click()
  await expect(page.getByTestId('report-rerun')).toContainText('Basılabilirlik')
  await both(page, '44-yeniden-calistirma-gerekiyor')
  await expectNoViolations(page, 'rerun needed')
  await page.getByTestId('feedback-rerun').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 25_000 })
  await page.getByTestId('station-slice').click()
  await expect(page.getByTestId('slice-support')).toHaveText('yok') // the accepted orientation took effect
  await expect(page.getByTestId('slice-time')).toHaveText('1 sa 7 dk')
})

test('feedback: keyboard only, from the card to the end', async () => {
  h = await launchLine({ printFlow: 'suggest' })
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('setup-card')).toBeVisible()
  await page.keyboard.press('Tab') // the heading has the focus: the next stop is "Onayla"
  await expect(page.getByTestId('setup-approve')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('feedback-card')).toBeVisible({ timeout: 20_000 })
  await page.keyboard.press('Tab')
  await expect(page.getByTestId('feedback-pick-1')).toBeFocused()
  await page.keyboard.press('Space')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  await expect(page.getByTestId('feedback-accept')).toBeFocused()
  await page.keyboard.press('Enter') // "Böyle bas"
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 25_000 })
})

test('feedback: no suggestions -> the line passes on its own', async () => {
  h = await launchLine({ printFlow: 'ok' })
  const { page } = h
  await startRun(page)
  await page.getByTestId('setup-approve').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 20_000 })
  await expect(page.getByTestId('feedback-card')).toHaveCount(0)
})

// ------------------------------------------------------------------------------------------ stops

test('printability blocker: the line stops, the report says why in plain words with the numbers', async () => {
  h = await launchLine({ printFlow: 'blocking' })
  const { page } = h
  await startRun(page)
  await page.getByTestId('setup-approve').click()
  await expect(page.getByTestId('dock-halt')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('halt-check-label')).toHaveText('Parça tablaya sığıyor')
  await page.getByTestId('tab-report').click()
  await expect(page.getByTestId('printability-verdict')).toContainText('basılamaz')
  await expect(page.getByTestId('findings-blocking')).toContainText('Engel')
  await expect(page.getByTestId('finding-build_volume.1')).toContainText('310 mm')
  await expect(page.getByTestId('finding-build_volume.1')).toContainText('yazıcınızın tabla hacmi 250 mm')
  await both(page, '45-engelleyici-bulgu')
  await expectNoViolations(page, 'blocking finding')
})

test('slice verification mismatch: expected / measured table, never delivered', async () => {
  h = await launchLine({ printFlow: 'verify_mismatch' })
  const { page } = h
  await startRun(page)
  await page.getByTestId('setup-approve').click()
  await expect(page.getByTestId('dock-halt')).toBeVisible({ timeout: 20_000 })
  await page.getByTestId('station-slice').click()
  const verify = page.getByTestId('slice-verify')
  await expect(verify).toHaveAttribute('data-verified', 'false')
  await expect(page.getByTestId('verify-table')).toContainText('nozzle_temperature')
  await expect(page.getByTestId('verify-table')).toContainText('240')
  await expect(page.getByTestId('verify-table')).toContainText('230')
  await both(page, '46-gcode-dogrulama-uyusmazligi')
})

// ------------------------------------------------------------------------------------------ model only

test('"yalnızca model": nothing is sliced, the delivery says why there is no G-code', async () => {
  h = await launchLine()
  const { page } = h
  await page.getByTestId('project-name').fill('L braket')
  await page.getByTestId('create-project').click()
  const toggle = page.getByTestId('model-only')
  await expect(toggle).toBeEnabled()
  await toggle.check()
  await expect(page.getByTestId('toast')).toContainText('Yalnızca model verilecek')
  await both(page, '47-yalnizca-model-secenegi')
  await page.getByTestId('brief-text').fill('40x60 mm L braket')
  await page.getByTestId('start-run').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 20_000 })
  for (const id of ['printability', 'slice', 'feedback'])
    await expect(page.getByTestId(`station-${id}`)).toHaveAttribute('data-status', 'skipped')
  await expect(page.getByTestId('setup-card')).toHaveCount(0)
  await expect(page.getByTestId('delivery-print-skipped')).toContainText('G-code yok')
  await expect(page.getByTestId('delivery-print-skipped')).toContainText('Kullanıcı yalnızca model istedi')
  await expect(page.getByTestId('delivery-files').getByText('.gcode')).toHaveCount(0)
  await both(page, '48-teslim-yalnizca-model')
})

// ------------------------------------------------------------------------------------------ small window

test('small window 1100x700: the card, the report and the picker fit; nothing sticks out (light and dark)', async () => {
  h = await launchLine({ printFlow: 'suggest', badTemps: 1 })
  const { page } = h
  await resize(1100, 700)
  await startRun(page)
  await expect(page.getByTestId('setup-card')).toBeVisible()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(300)
    expect(await layoutOverflow(page), `card in ${theme}`).toEqual([])
    await expectNoViolations(page, `card ${theme} small`)
  }
  await shot(page, '49-kucuk-pencere-kurulum-karti', 'Koyu')
  await setTheme(page, 'Açık')
  await page.getByTestId('setup-approve').click()
  await expect(page.getByTestId('feedback-card')).toBeVisible({ timeout: 20_000 })
  expect(await layoutOverflow(page), 'feedback card').toEqual([])
  await page.getByTestId('feedback-pick-1').check()
  await page.getByTestId('feedback-accept').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı', { timeout: 25_000 })
  await page.getByTestId('station-printability').click()
  await expect(page.getByTestId('printability-view')).toBeVisible()
  expect(await layoutOverflow(page), 'report').toEqual([])
  await page.getByTestId('tab-settings').click()
  expect(await layoutOverflow(page), 'settings').toEqual([])
  await expectNoViolations(page, 'settings small')
})

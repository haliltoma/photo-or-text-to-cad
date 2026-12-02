// The screens built for the REAL line (task 2.7) against the mock daemon that serves artifacts in the shape the real
// stations write (tests/mock-daemon/real-shape.mjs: brief.json, geometry.json, real GLB, contact sheets, delivery
// report, skipped stations). The same screens run against the real daemon in triangle.spec.ts.
import { expect, test } from '@playwright/test'
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import {
  type Launched,
  canvasStats,
  agentApi,
  evidenceDir,
  expectNoViolations,
  launch,
  layoutOverflow,
  setTheme,
  startRun,
  station
} from './fixtures'
import { realBytes, realText } from '../tests/fixtures/real'

const VERDICT = realText('submissions', '05-visual_verify', 'visual_verdict', 'v1.txt')
const STEM = 'l_braket_60x40x34_m4'

const SCENARIO = {
  realArtifacts: true,
  failAt: 'numeric_verify',
  agentAt: 'visual_verify',
  agentWork: [{ id: 'visual_verdict', kind: 'visual_verdict', instructions: 'Hükmünü gönder.' }],
  stationMs: 120
}

let h: Launched
let dataDir: string
test.beforeEach(() => {
  dataDir = mkdtempSync(join(tmpdir(), 'cadai-e2e-data-'))
})
test.afterEach(async () => {
  await h?.close()
  rmSync(dataDir, { recursive: true, force: true })
})

const launchReal = (extra: Record<string, unknown> = {}) =>
  launch({ ...SCENARIO, ...extra }, { CADAI_DATA_DIR: dataDir })

async function runId(): Promise<string> {
  return (await h.stats()).runs[0]!.id
}

async function modelLoaded(): Promise<void> {
  await expect(h.page.getByTestId('viewer')).toHaveAttribute('data-model-state', 'loaded')
  await expect(h.page.getByTestId('viewer-canvas')).toHaveAttribute('data-model', /.+/)
}

/** Start -> halt at numeric verification (the real "two holes 4 mm too high" gate). */
async function toHalt(): Promise<void> {
  await startRun(h.page, '60x40x34 mm L braket, 4 delikli, M4')
  await expect(h.page.getByTestId('dock-halt')).toBeVisible()
  await modelLoaded()
}

/** From the halt through Claude's verdict to a completed run. */
async function toDone(): Promise<void> {
  const { page } = h
  await page.getByTestId('retry').click()
  await expect(page.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')
  const api = agentApi(await h.stats())
  const id = await runId()
  expect((await api.submit(id, 'visual_verify', 'visual_verdict', VERDICT)).status).toBe(201)
  expect((await api.advance(id)).status).toBe(202)
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
}

const slug = (theme: 'Açık' | 'Koyu'): string => (theme === 'Açık' ? 'acik' : 'koyu')

async function shot(name: string): Promise<void> {
  await h.page.waitForTimeout(350) // theme observer + canvas repaint
  await h.page.screenshot({ path: join(evidenceDir, name) })
}

test('(r1) a real-shaped run: summary, hole deviation, evidence, delivery; light and dark, axe clean', async () => {
  h = await launchReal()
  const { page } = h
  await toHalt()

  // --- the stop: the failed hole is marked in 3D with its expected and measured position
  await expect(page.getByTestId('label-expected-kanat1')).toContainText('(15; 0; 22)')
  await expect(page.getByTestId('label-actual-kanat1')).toContainText('(15; 0; 26)')
  await expect(page.getByTestId('label-actual-kanat2')).toContainText('(45; 0; 26)')
  await expect(page.getByTestId('label-actual-kanat1')).toHaveAttribute('data-tone', 'actual')
  await expect(page.getByTestId('label-expected-kanat1')).toHaveAttribute('data-tone', 'expected')
  await expect(page.getByTestId('label-dim-x')).toHaveCount(0) // "Ölçüler" is off
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await shot(`12-delik-sapmasi-${slug(theme)}.png`)
    await expectNoViolations(page, `halted at the hole position, ${theme}`)
  }

  await toDone()
  await expect(page.getByTestId('toast')).toHaveCount(0) // "Yapay zekâ gönderdi" is gone: it would cover the dock in the pictures

  // --- line panel: skipped differs from passed, attempts do not count waiting rounds
  for (const id of ['mesh_prep', 'printability', 'slice', 'feedback']) {
    await expect(station(page, id)).toHaveAttribute('data-status', 'skipped')
    await expect(station(page, id)).toContainText('Atlandı')
  }
  await expect(page.getByTestId('skip-reason-printability')).toContainText("Faz 3'te eklenecek")
  await expect(station(page, 'numeric_verify')).toContainText('2 deneme (kaldı: 1)')
  await expect(station(page, 'visual_verify')).toContainText('Geçti · 1 deneme') // one wait + one evaluated gate

  // --- delivery panel
  const delivery = page.getByTestId('delivery')
  await expect(delivery.getByTestId('delivery-files').getByRole('listitem')).toHaveCount(4)
  for (const ext of ['py', 'step', 'stl', 'glb'])
    await expect(page.getByTestId(`delivery-file-${STEM}.${ext}`)).toBeVisible()
  await expect(page.getByTestId('delivery-size')).toContainText('60 × 40 × 34 mm')
  await expect(page.getByTestId('delivery-volume')).toContainText('16 545,53 mm³')
  await expect(page.getByTestId('skipped-printability')).toContainText(
    "Basılabilirlik: atlandı — Faz 3'te eklenecek"
  )
  await expect(page.getByTestId('skipped-mesh_prep')).toContainText('Yalnızca mesh yolunda çalışır')
  await expect(page.getByTestId('delivery-no-waivers')).toBeVisible()

  // --- summary panel (the "Girdi ve özet" tab) with the real brief
  await page.getByTestId('tab-input').click()
  await expect(page.getByTestId('brief-title')).toHaveText('L braket 60x40x34, M4')
  const size = page.getByTestId('brief-size')
  await expect(size).toContainText('X boyutu')
  await expect(size).toContainText('60 mm ± 0,2')
  await expect(size).toContainText('Kullanıcı')
  await expect(page.getByTestId('brief-hole-kanat1')).toContainText('Ø4,5 mm ± 0,1')
  await expect(page.getByTestId('brief-hole-kanat1')).toContainText('Standart')
  await expect(page.getByTestId('brief-hole-kanat1')).toContainText('(15; 0; 22) mm')
  await expect(page.getByTestId('brief-assumptions')).toContainText('İç köşede yuvarlatma yok')

  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    // summary
    await page.getByTestId('tab-input').click()
    await shot(`8-ozet-paneli-${slug(theme)}.png`)
    await expectNoViolations(page, `summary panel, ${theme}`)
    // measured model
    await page.getByTestId('tool-dims').click()
    await expect(page.getByTestId('tool-dims')).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByTestId('label-dim-x')).toHaveText('X 60 mm')
    await expect(page.getByTestId('label-dim-y')).toHaveText('Y 40 mm')
    await expect(page.getByTestId('label-dim-z')).toHaveText('Z 34 mm')
    await expect(page.getByTestId('label-hole-taban1')).toContainText('taban1 · Ø4,5')
    await expect(page.getByTestId('label-hole-taban1')).toContainText('(15; 28; 4)')
    await expect(page.getByTestId('model-labels')).toContainText('Model sınır kutusu: 60 × 40 × 34 mm')
    await shot(`9-olcu-etiketli-model-${slug(theme)}.png`)
    await expectNoViolations(page, `dimension labels, ${theme}`)
    await page.getByTestId('tool-dims').click()
    await expect(page.getByTestId('label-dim-x')).toHaveCount(0)
    // visual verification report
    await station(page, 'visual_verify').click()
    await expect(page.getByTestId('render-overview')).toHaveAttribute('data-state', 'ready')
    await expect(page.getByTestId('verdict-matches')).toContainText('Model isteğe benziyor')
    await shot(`10-gorsel-dogrulama-${slug(theme)}.png`)
    await expectNoViolations(page, `visual verification report, ${theme}`)
    await page.getByTestId('verdict-items').scrollIntoViewIfNeeded()
    await page.getByTestId('verdict-matches').scrollIntoViewIfNeeded()
    await shot(`10-gorsel-dogrulama-hukum-${slug(theme)}.png`)
    // delivery
    await shot(`11-teslim-paneli-${slug(theme)}.png`)
    await expectNoViolations(page, `delivery panel, ${theme}`)
    expect(await layoutOverflow(page)).toEqual([])
  }
})

test('(r2) the contact sheet is a real image, enlarges on click, and the verdict lists every item', async () => {
  h = await launchReal()
  const { page } = h
  await toHalt()
  await toDone()
  await station(page, 'visual_verify').click()
  const open = page.getByTestId('render-overview-open')
  await expect(open).toBeVisible()
  const img = open.locator('img')
  await expect.poll(() => img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBe(1092) // the real 1092 x 1092 sheet
  expect(await img.getAttribute('src')).toMatch(/^blob:/)
  const token = (await h.stats()).token
  expect(await page.content()).not.toContain(token)
  await open.click()
  const dialog = page.getByTestId('render-overview-dialog')
  await expect(dialog).toBeVisible()
  const small = await img.boundingBox()
  const big = await dialog.locator('img').boundingBox()
  expect(big!.width).toBeGreaterThan(small!.width)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(open).toBeFocused() // focus returns to the thumbnail
  await expect(page.getByTestId('render-section')).toBeVisible()
  const rows = page.getByTestId('verdict-items').getByRole('listitem')
  await expect(rows).toHaveCount(7)
  await expect(page.getByTestId('verdict-item-hole_count')).toContainText('Delik sayısı: 4')
  await expect(page.getByTestId('verdict-item-hole_count')).toContainText('Uygun')
  await expect(page.getByTestId('verdict-item-hole_count')).toContainText('2 in flange (front view)')
})

test('(r3) "Ölçüler" works by mouse and by the M key; the model is Z up with a visible bounding box', async () => {
  h = await launchReal({ failAt: null })
  const { page } = h
  await startRun(page, 'L braket')
  await expect(page.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')
  await modelLoaded()
  // The real GLB is metres with a Y-up root; the frame the app shows is millimetres, Z up, floor at z = 0.
  await expect(page.getByTestId('viewer-canvas')).toHaveAttribute('data-model', '0,0,0,60,40,34')
  await expect(page.getByTestId('tool-dims')).toBeEnabled()
  const viewer = page.getByTestId('viewer')
  await viewer.focus()
  await page.keyboard.press('m')
  await expect(page.getByTestId('label-dim-z')).toHaveText('Z 34 mm')
  await expect(page.getByTestId('tool-dims')).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('m')
  await expect(page.getByTestId('label-dim-z')).toHaveCount(0)
  // The right view puts the camera on +X: the 34 mm flange must stand on the plate, so the picture is taller than wide at the left.
  await page.keyboard.press('3')
  await expect(page.getByTestId('viewer-canvas')).toHaveAttribute('data-camera', /^\d/)
  const stats = await canvasStats(page)
  expect(stats.nonBackground).toBeGreaterThan(2000)
})

test('(r4) a re-run swaps the model without moving the camera', async () => {
  h = await launchReal({ failAt: null, agentAt: null })
  const { page } = h
  await startRun(page, 'L braket')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await modelLoaded()
  const canvas = page.getByTestId('viewer-canvas')
  // Move the camera away from the default view: top view, then orbit with the mouse.
  await page.getByTestId('viewer').focus()
  await page.keyboard.press('5')
  const box = (await canvas.boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width / 2 + 90, box.y + box.height / 2 + 40, { steps: 6 })
  await page.mouse.up()
  const before = await canvas.getAttribute('data-camera')
  expect(before).toBeTruthy()
  const modelBefore = await canvas.getAttribute('data-model')

  const id = await runId()
  const stats = await h.stats()
  const res = await fetch(`http://127.0.0.1:${stats.port}/v1/runs/${id}/rerun`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${stats.token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ station: 'build' })
  })
  expect(res.status).toBe(202)
  // The model goes away while the build runs and comes back by itself.
  await expect(canvas).toHaveAttribute('data-model', '')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await expect(canvas).toHaveAttribute('data-model', modelBefore!)
  expect(await canvas.getAttribute('data-camera')).toBe(before)
})

test('(r5) the 3D background and grid follow the theme: dark theme, dark canvas', async () => {
  h = await launchReal()
  const { page } = h
  await expect(page.getByTestId('new-project')).toBeVisible()
  await page.getByTestId('project-name').fill('Tema')
  await page.getByTestId('create-project').click()
  await expect(page.getByTestId('dropzone')).toBeVisible()
  await setTheme(page, 'Koyu')
  await page.waitForTimeout(300)
  const dark = await canvasStats(page)
  expect(dark.cornerLum).toBeLessThan(40) // the viewport token is #0a0e0d
  expect(dark.maxLum).toBeLessThan(90) // grid lines included: nothing white
  await setTheme(page, 'Açık')
  await page.waitForTimeout(300)
  const light = await canvasStats(page)
  expect(light.cornerLum).toBeGreaterThan(170) // #cdd4d1
  expect(light.maxLum).toBeGreaterThan(190)
  await setTheme(page, 'Koyu')
  await page.waitForTimeout(300)
  expect((await canvasStats(page)).maxLum).toBeLessThan(90) // and back
})

test('(r6) "Klasörde göster" and "Farklı kaydet…" act on the delivered files; the renderer can ask for nothing else', async () => {
  h = await launchReal({ failAt: null, agentAt: null })
  const { page, app } = h
  await startRun(page, 'L braket')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  const target = join(dataDir, 'saved-copy.stl')
  // Stand in for the OS: record where the file manager would open, and answer the save dialog.
  await app.evaluate(({ dialog, shell }, path) => {
    ;(globalThis as { __revealed?: string[] }).__revealed = []
    shell.showItemInFolder = (p: string) =>
      (globalThis as unknown as { __revealed: string[] }).__revealed.push(p)
    dialog.showSaveDialog = (async () => ({
      canceled: false,
      filePath: path
    })) as unknown as typeof dialog.showSaveDialog
  }, target)

  const stl = page.getByTestId(`delivery-file-${STEM}.stl`)
  await stl.getByTestId('file-reveal').click()
  await expect
    .poll(() => app.evaluate(() => (globalThis as { __revealed?: string[] }).__revealed ?? []))
    .toHaveLength(1)
  const revealed = (
    await app.evaluate(() => (globalThis as unknown as { __revealed: string[] }).__revealed)
  )[0]!
  expect(revealed.startsWith(join(dataDir, 'projects'))).toBe(true)
  expect(revealed.endsWith(join('deliverables', `${STEM}.stl`))).toBe(true)
  expect(existsSync(revealed)).toBe(true)

  await stl.getByTestId('file-save').click()
  await expect.poll(() => existsSync(target)).toBe(true)
  expect(statSync(target).size).toBe(102684) // the real STL of the trial run
  expect(readFileSync(target).equals(realBytes('deliverables', `${STEM}.stl`))).toBe(true)
  await expect(page.getByTestId('toast')).toContainText('Dosya kaydedildi')

  // Nothing else can be named: paths, traversal, ids that are not in the delivery report.
  const attempts = await page.evaluate(
    async ({ run }) => {
      const bridge = (
        window as unknown as {
          cadai: {
            revealDeliverable(r: string, a: string): Promise<{ ok: boolean; message?: string }>
            saveDeliverableAs(r: string, a: string): Promise<{ ok: boolean; message?: string }>
          }
        }
      ).cadai
      const out: Record<string, { ok: boolean; message?: string }> = {}
      out.absolute = await bridge.revealDeliverable(run, '/etc/passwd')
      out.traversal = await bridge.saveDeliverableAs(run, '../../../etc/passwd')
      out.badRun = await bridge.revealDeliverable('../..', 'a_1')
      out.notListed = await bridge.saveDeliverableAs(run, 'art-not-in-the-report')
      out.number = await bridge.revealDeliverable(run, 7 as unknown as string)
      return out
    },
    { run: await runId() }
  )
  for (const [name, r] of Object.entries(attempts)) expect(r.ok, name).toBe(false)
  expect(
    await app.evaluate(() => (globalThis as unknown as { __revealed: string[] }).__revealed)
  ).toHaveLength(1)
  expect(existsSync(join('/etc', 'passwd.copy'))).toBe(false)
  rmSync(target, { force: true })
})

test('(r7) cancelling the save dialog saves nothing and is not an error', async () => {
  h = await launchReal({ failAt: null, agentAt: null })
  const { page, app } = h
  await startRun(page, 'L braket')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await app.evaluate(({ dialog }) => {
    dialog.showSaveDialog = (async () => ({
      canceled: true,
      filePath: ''
    })) as unknown as typeof dialog.showSaveDialog
  })
  await page.getByTestId(`delivery-file-${STEM}.glb`).getByTestId('file-save').click()
  await page.waitForTimeout(400)
  await expect(page.getByTestId('toast')).toHaveCount(0)
})

test('(r8) keyboard: the delivery buttons and the verdict thumbnails are reachable and operable', async () => {
  h = await launchReal({ failAt: null })
  const { page } = h
  await startRun(page, 'L braket')
  await expect(page.getByTestId('run-pill')).toContainText('Yapay zekâ bekleniyor')
  const api = agentApi(await h.stats())
  const id = await runId()
  await api.submit(id, 'visual_verify', 'visual_verdict', VERDICT)
  await api.advance(id)
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await page.getByTestId(`delivery-file-${STEM}.step`).getByTestId('file-reveal').focus()
  await expect(page.getByTestId(`delivery-file-${STEM}.step`).getByTestId('file-reveal')).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByTestId(`delivery-file-${STEM}.step`).getByTestId('file-save')).toBeFocused()
  // Thumbnail: Enter opens, Escape closes.
  await station(page, 'visual_verify').click()
  const open = page.getByTestId('render-overview-open')
  await open.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('render-overview-dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('render-overview-dialog')).toBeHidden()
})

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
  startRun,
  station
} from './fixtures'

const ON = { CADAI_GUIDE: 'on' } // the other suites start with the guide off; here it is the subject

let h: Launched
const dirs: string[] = []
test.afterEach(async () => {
  await h?.close()
})
test.afterAll(() => dirs.forEach((d) => rmSync(d, { recursive: true, force: true })))

const guide = (page: Page) => page.getByTestId('guide')
const stepStatus = (page: Page, id: string) => page.getByTestId(`guide-step-${id}`)

async function resize(h: Launched, width: number, height: number): Promise<void> {
  await h.app.evaluate(
    ({ BrowserWindow }, [w, ht]) => {
      BrowserWindow.getAllWindows()[0]!.setContentSize(w!, ht!)
    },
    [width, height]
  )
  await expect.poll(() => h.page.evaluate(() => window.innerWidth)).toBe(width)
}

const shot = (page: Page, name: string, theme: 'Açık' | 'Koyu') =>
  page.screenshot({ path: join(evidenceDir, `${name}-${theme === 'Koyu' ? 'koyu' : 'acik'}.png`) })

test('(a) first launch: the guide opens by itself, "Şimdi değil" closes it, a restart keeps it closed, the top bar reopens it', async () => {
  const userData = mkdtempSync(join(tmpdir(), 'cadai-e2e-guide-'))
  dirs.push(userData)
  h = await launch({}, ON, { userData })
  let { page } = h
  await expect(guide(page)).toBeVisible()
  await expect(page.getByTestId('guide-count')).toHaveText('0/7 adım')
  await expect(stepStatus(page, 'what')).toHaveAttribute('data-status', 'next')
  await expect(page.getByTestId('guide-toggle')).toHaveAttribute('aria-expanded', 'true')
  // Not a wall: the app behind it works. The new-project form is live while the guide is open.
  await expect(page.getByTestId('new-project')).toBeVisible()
  await page.getByTestId('project-name').fill('Plaka')
  await expect(page.getByTestId('create-project')).toBeEnabled()
  await page.getByTestId('project-name').fill('')

  await page.getByTestId('guide-later').click()
  await expect(guide(page)).toHaveCount(0)
  // The empty main area now offers the "Başlamak için" card with the next step.
  await expect(page.getByTestId('guide-start')).toContainText('Başlamak için')
  await expect(page.getByTestId('guide-start')).toContainText('Sıradaki adım: Bu uygulama ne yapar?')
  await expect(page.getByTestId('guide-badge')).toHaveText('0/7')
  await h.close()

  // "Restart the app" on the same user data: it stays closed.
  h = await launch({}, ON, { userData })
  page = h.page
  await expect(page.getByTestId('guide-toggle')).toBeVisible()
  await page.waitForTimeout(800)
  await expect(guide(page)).toHaveCount(0)

  // Reopen: from the card, from the top bar, and from the "?" window.
  await page.getByTestId('guide-start-open').click()
  await expect(guide(page)).toBeVisible()
  await page.getByTestId('guide-toggle').click()
  await expect(guide(page)).toHaveCount(0)
  await page.getByTestId('guide-toggle').click()
  await expect(guide(page)).toBeVisible()
  await page.getByTestId('guide-later').click()
  await page.keyboard.press('?')
  await expect(page.getByTestId('shortcuts')).toBeVisible()
  await page.getByTestId('shortcuts-open-guide').click()
  await expect(guide(page)).toBeVisible()
  await expect(page.getByTestId('shortcuts')).toBeHidden()
})

test('(b) with a project, the guide does not open by itself; the top bar shows the progress', async () => {
  h = await launch({}, ON)
  const { page } = h
  await expect(guide(page)).toBeVisible() // empty start: opens
  await page.getByTestId('project-name').fill('L braket')
  await page.getByTestId('create-project').click()
  await expect(page.getByTestId('brief-text')).toBeVisible()
  await expect(guide(page)).toBeVisible() // the app stayed usable; the guide stayed where the user left it
  await page.getByTestId('guide-later').click()
  await expect(page.getByTestId('guide-toggle')).toContainText('Rehber')
  await expect(page.getByTestId('guide-badge')).toHaveText('0/7')
  await expect(page.getByTestId('guide-toggle')).toHaveAccessibleName('Rehber 0/7 adım tamamlandı')
})

test('(c) start to finish: connect, ask, answer, deliver; each step ticks by itself', async () => {
  h = await launch({ askAt: 'analysis', stationMs: 200 }, ON)
  const { page } = h
  await expect(guide(page)).toBeVisible()
  await stepStatus(page, 'connect').click()
  await expect(page.getByTestId('guide-ai-start')).toHaveText('Yapay zekâyı başlat')
  await expect(page.getByTestId('guide-connect')).not.toContainText(/terminal|yapıştır/i)
  await expect(page.getByTestId('guide-connect-status')).toContainText('Henüz bağlanmadı')
  await expect(stepStatus(page, 'connect')).toHaveAttribute('data-status', 'todo')

  await h.control('/scenario?mcp=1') // an AI client attaches; the app notices within a poll
  await expect(stepStatus(page, 'connect')).toHaveAttribute('data-status', 'done')
  await expect(page.getByTestId('guide-connect-status')).toContainText('Bağlandı ✓')
  await expect(page.getByTestId('guide-feedback')).toContainText('2. adım tamamlandı')
  await expect(page.getByTestId('guide-count')).toHaveText('1/7 adım')

  await startRun(page)
  await expect(stepStatus(page, 'ask')).toHaveAttribute('data-status', 'done')
  await expect(station(page, 'analysis')).toHaveAttribute('data-status', 'waiting_user')

  // Step 4 points at the decision area: a ring plus a text label.
  await stepStatus(page, 'answer').click()
  const dock = page.getByTestId('dock')
  await expect(dock).toHaveAttribute('data-guide-spot', 'Rehber: karar alanı')
  await expect(page.getByTestId('guide-spoken')).toHaveText('Vurgulandı: karar alanı.')
  await expect(stepStatus(page, 'answer')).toHaveAttribute('data-status', 'todo')

  await page.getByTestId('question-input').fill('3,5')
  await page.getByTestId('question-submit').click()
  await expect(stepStatus(page, 'answer')).toHaveAttribute('data-status', 'done')
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await expect(stepStatus(page, 'files')).toHaveAttribute('data-status', 'done')

  // The two information steps are read by hand; the last tick folds the guide away with a short toast.
  await stepStatus(page, 'what').click()
  await page.getByTestId('guide-mark').click()
  await expect(page.getByTestId('guide-count')).toHaveText('5/7 adım')
  await stepStatus(page, 'ask').click()
  await page.getByTestId('guide-unmark').click() // undo works; the step is ticked again by hand
  await expect(stepStatus(page, 'ask')).toHaveAttribute('data-status', 'next')
  await expect(page.getByTestId('guide-count')).toHaveText('4/7 adım')
  await page.getByTestId('guide-mark').click()
  await expect(page.getByTestId('guide-count')).toHaveText('5/7 adım')
  await expect(guide(page)).toBeVisible()
  await stepStatus(page, 'halt').click()
  await page.getByTestId('guide-mark').click()
  // The printer step ticks by itself once the slicer is ready and a printer is saved; here (no printing) by hand.
  await expect(guide(page)).toBeVisible()
  await stepStatus(page, 'printer').click()
  await expect(page.getByTestId('guide-printer-status')).toContainText('Yazıcı henüz seçilmedi')
  await page.getByTestId('guide-mark').click()
  await expect(guide(page)).toHaveCount(0)
  await expect(page.getByTestId('toast')).toContainText('Hepsi tamam. İlk parçan hazır.')
  await expect(page.getByTestId('toast')).toHaveAttribute('data-kind', 'info')
  await expect(page.getByTestId('guide-badge')).toHaveCount(0)
  await expect(page.getByTestId('guide-toggle')).toHaveAccessibleName('Rehber (hepsi tamamlandı)')
})

test('(d) keyboard only: open, move through the steps, tick, Esc folds it and returns the focus', async () => {
  h = await launch({}, ON)
  const { page } = h
  await expect(guide(page)).toBeVisible()
  await page.getByTestId('guide-later').focus()
  await page.keyboard.press('Enter')
  await expect(guide(page)).toHaveCount(0)

  await page.getByTestId('guide-toggle').focus()
  await page.keyboard.press('Enter')
  await expect(guide(page)).toBeVisible()
  await expect(page.locator('#guide-title')).toBeFocused() // the user opened it: focus moves in

  await page.getByTestId('guide-step-what').focus()
  await page.keyboard.press('ArrowDown')
  await expect(stepStatus(page, 'connect')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(stepStatus(page, 'connect')).toHaveAttribute('aria-current', 'step')
  await page.keyboard.press('ArrowDown')
  await expect(stepStatus(page, 'ask')).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await expect(stepStatus(page, 'answer')).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await expect(stepStatus(page, 'halt')).toBeFocused()
  await page.keyboard.press('Enter')
  await page.getByTestId('guide-mark').focus()
  await page.keyboard.press('Enter')
  await expect(stepStatus(page, 'halt')).toHaveAttribute('data-status', 'done')
  await expect(page.getByTestId('guide-count')).toHaveText('1/7 adım')

  // No focus trap: Tab leaves the drawer for the rest of the app.
  let left = false
  await page.getByTestId('guide-later').focus()
  for (let i = 0; i < 40 && !left; i++) {
    await page.keyboard.press('Tab')
    left = !(await page.evaluate(() => document.getElementById('guide')!.contains(document.activeElement)))
  }
  expect(left, 'Tab leaves the drawer (no focus trap)').toBe(true)

  await page.getByTestId('guide-step-ask').focus()
  await page.keyboard.press('Escape')
  await expect(guide(page)).toHaveCount(0)
  await expect(page.getByTestId('guide-toggle')).toBeFocused()
})

test('(e) small window 1100x700: nothing overflows, the app stays usable, with each step', async () => {
  h = await launch({ askAt: 'analysis', stationMs: 400 }, ON)
  const { page } = h
  await resize(h, 1100, 700)
  await expect(guide(page)).toBeVisible()
  const check = async (label: string): Promise<void> => {
    expect(await layoutOverflow(page), label).toEqual([])
    const box = await guide(page).boundingBox()
    expect(box!.y + box!.height, `${label}: inside the window`).toBeLessThanOrEqual(700 + 1)
    const pane = page.getByTestId('guide-pane')
    expect(
      await pane.evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
      `${label}: pane does not scroll sideways`
    ).toBe(true)
  }
  for (const id of ['what', 'connect', 'ask', 'answer', 'halt', 'printer', 'files', 'next']) {
    await page.getByTestId(`guide-step-${id}`).click()
    await check(`step ${id}`)
  }
  // The line panel, the 3D area and the side panel keep a usable size next to the drawer.
  const sizes = await page.evaluate(() => ({
    viewport: document.querySelector('.viewport')!.getBoundingClientRect().height,
    line: document.querySelector('[data-region="line"]')!.getBoundingClientRect().height,
    side: document.querySelector('[data-region="side"]')!.getBoundingClientRect().height
  }))
  expect(sizes.viewport).toBeGreaterThanOrEqual(190)
  expect(sizes.line).toBeGreaterThan(150)
  expect(sizes.side).toBeGreaterThan(150)

  // A question is on screen at the same time: the decision area is still reachable.
  await startRun(page)
  await expect(page.getByTestId('question-input')).toBeVisible()
  await check('with a question')
  const dock = await page.getByTestId('dock').boundingBox()
  expect(dock!.height).toBeGreaterThan(100)
  await page.getByTestId('question-input').fill('3,5')
  await page.getByTestId('question-submit').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  await check('delivered')
})

test('(f) axe finds nothing in the guide, light and dark', async () => {
  h = await launch({}, ON)
  const { page } = h
  await expect(guide(page)).toBeVisible()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(450)
    for (const id of ['what', 'connect', 'ask', 'answer', 'halt', 'printer', 'files', 'next']) {
      await page.getByTestId(`guide-step-${id}`).click()
      if (id === 'connect') await expect(page.getByTestId('guide-ai-start')).toBeVisible()
      await page.waitForTimeout(60)
      await expectNoViolations(page, `guide step ${id} (${theme})`)
    }
    await page.getByTestId('guide-later').click()
    await expectNoViolations(page, `start card (${theme})`)
    await page.getByTestId('guide-toggle').click()
  }
})

test('(g) the highlight is a ring plus a label, and its pulse stops with reduced motion', async () => {
  h = await launch({ askAt: 'analysis' }, ON)
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('question-input')).toBeVisible()
  await page.getByTestId('guide-toggle').click() // fold
  await page.getByTestId('guide-toggle').click() // open again (selection starts at the next step)
  await stepStatus(page, 'answer').click()
  const dock = page.getByTestId('dock')
  await expect(dock).toHaveAttribute('data-guide-spot', /Rehber/)
  const style = await dock.evaluate((el) => {
    const s = getComputedStyle(el)
    const after = getComputedStyle(el, '::after')
    return {
      outline: s.outlineStyle,
      width: s.outlineWidth,
      label: after.content,
      animation: s.animationName
    }
  })
  expect(style.outline).toBe('solid')
  expect(style.width).toBe('3px')
  expect(style.label).toContain('Rehber: karar alanı')
  expect(style.animation).toBe('guide-spot')
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await expect.poll(() => dock.evaluate((el) => getComputedStyle(el).animationName)).toBe('none')
  // The mark goes away by itself.
  await expect(dock).not.toHaveAttribute('data-guide-spot', /./, { timeout: 6000 })
})

test('(h) evidence screenshots: first launch, step 2 (not connected and connected), step 3, start card, small window, all done', async () => {
  mkdirSync(evidenceDir, { recursive: true })
  h = await launch({}, ON)
  const { page } = h
  await expect(guide(page)).toBeVisible()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(400)
    await shot(page, '17-rehber-ilk-acilis', theme)
  }
  await stepStatus(page, 'connect').click()
  await expect(page.getByTestId('guide-ai-start')).toBeVisible()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(400)
    await shot(page, '18-rehber-adim2-bagli-degil', theme)
  }
  await h.control('/scenario?mcp=1')
  await expect(stepStatus(page, 'connect')).toHaveAttribute('data-status', 'done')
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(400)
    await shot(page, '19-rehber-adim2-bagli', theme)
  }
  await stepStatus(page, 'ask').click()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(400)
    await shot(page, '20-rehber-adim3-istek', theme)
  }
  await page.getByTestId('guide-later').click()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(400)
    await shot(page, '21-rehber-bos-baslangic-karti', theme)
  }
  await page.getByTestId('guide-toggle').click()
  await resize(h, 1100, 700)
  await stepStatus(page, 'connect').click()
  await expect(page.getByTestId('guide-ai-start')).toBeVisible()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(400)
    await shot(page, '22-rehber-kucuk-pencere', theme)
  }
  await resize(h, 1280, 800)
  await stepStatus(page, 'printer').click()
  await expect(page.getByTestId('guide-printer-status')).toBeVisible()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(300)
    await shot(page, '56-rehber-yazicini-sec', theme)
  }
  for (const id of ['what', 'ask', 'answer', 'halt', 'printer']) {
    await stepStatus(page, id).click()
    await page.getByTestId('guide-mark').click()
  }
  await stepStatus(page, 'files').click()
  await page.getByTestId('guide-mark').click()
  await expect(guide(page)).toHaveCount(0)
  await expect(page.getByTestId('toast')).toBeVisible()
  for (const theme of ['Açık', 'Koyu'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(300)
    await shot(page, '23-rehber-tumu-tamamlandi', theme)
  }
})

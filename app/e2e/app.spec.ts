import { expect, test } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import {
  type Launched,
  evidenceDir,
  expectNoViolations,
  launch,
  setTheme,
  startRun,
  station
} from './fixtures'

let h: Launched
test.afterEach(async () => {
  await h?.close()
})

test('(f) the renderer cannot reach Node, and only the narrow bridge crosses', async () => {
  // Guide setting left at its default (no "?guide=off" in the address): the page address is asserted exactly.
  h = await launch({}, { CADAI_GUIDE: '' })
  const { page } = h
  const probe = await page.evaluate(async () => {
    const out: Record<string, unknown> = {}
    out.require = typeof (window as unknown as { require?: unknown }).require
    out.process = typeof (globalThis as unknown as { process?: unknown }).process
    out.buffer = typeof (globalThis as unknown as { Buffer?: unknown }).Buffer
    out.bridge = Object.keys((window as unknown as { cadai: object }).cadai).sort()
    out.electronGlobal = typeof (window as unknown as { electron?: unknown }).electron
    const violations: string[] = []
    document.addEventListener('securitypolicyviolation', (e) => violations.push(e.violatedDirective))
    // An injected inline script must not run (CSP script-src 'self').
    const script = document.createElement('script')
    script.textContent = 'window.__injected = true'
    document.head.append(script)
    out.inlineScript = (window as unknown as { __injected?: boolean }).__injected ? 'ran' : 'blocked'
    // A request to a foreign origin must be refused by connect-src, not by the network.
    await fetch('https://example.com/', { mode: 'no-cors' }).catch(() => {})
    await new Promise((r) => setTimeout(r, 50))
    out.violations = [...new Set(violations)].sort()
    out.csp =
      document.querySelector('meta[http-equiv="Content-Security-Policy"]')?.getAttribute('content') ?? ''
    out.open = window.open('https://example.com/') === null ? 'denied' : 'opened'
    return out
  })
  const { csp, ...rest } = probe as { csp: string } & Record<string, unknown>
  expect(rest).toEqual({
    require: 'undefined',
    process: 'undefined',
    buffer: 'undefined',
    bridge: [
      'aiActivity',
      'aiGetSettings',
      'aiNudge',
      'aiOpenLink',
      'aiResize',
      'aiSaveCustomCommand',
      'aiSetSettings',
      'aiStart',
      'aiStatus',
      'aiStop',
      'aiWrite',
      'copyText',
      'decide',
      'getDaemon',
      'getMcpLaunch',
      'onAiData',
      'onAiExit',
      'onDaemonState',
      'openSource',
      'pathForFile',
      'pickFolder',
      'restartDaemon',
      'revealDeliverable',
      'saveDeliverableAs',
      'takeOverDaemon'
    ],
    electronGlobal: 'undefined',
    inlineScript: 'blocked',
    violations: ['connect-src', 'script-src-elem'],
    open: 'denied'
  })
  expect(csp).toContain("default-src 'none'")
  expect(csp).not.toContain('unsafe-')
  expect(page.url()).toBe('app://cadai/index.html')
  // Navigation away is blocked.
  await page.evaluate(() => {
    location.href = 'https://example.com/'
  })
  await page.waitForTimeout(300)
  expect(page.url()).toBe('app://cadai/index.html')
})

test('(f2) the token stays out of the URL, storage and the DOM', async () => {
  h = await launch()
  const { page } = h
  const { token } = await h.stats()
  await startRun(page)
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  const leak = await page.evaluate(
    (t) => ({
      url: location.href.includes(t),
      dom: document.documentElement.outerHTML.includes(t),
      local: JSON.stringify({ ...localStorage }).includes(t),
      session: JSON.stringify({ ...sessionStorage }).includes(t)
    }),
    token
  )
  expect(leak).toEqual({ url: false, dom: false, local: false, session: false })
})

test('(g) light and dark themes follow the tokens; "Sistem" removes the override', async () => {
  h = await launch()
  const { page } = h
  const bg = (): Promise<string> => page.evaluate(() => getComputedStyle(document.body).backgroundColor)
  const attr = (): Promise<string | null> =>
    page.evaluate(() => document.documentElement.getAttribute('data-theme'))
  await setTheme(page, 'Koyu')
  expect(await attr()).toBe('dark')
  expect(await bg()).toBe('rgb(15, 20, 18)') // --surface-canvas dark #0f1412
  await setTheme(page, 'Açık')
  expect(await attr()).toBe('light')
  expect(await bg()).toBe('rgb(220, 225, 222)') // --surface-canvas light #dce1de
  await setTheme(page, 'Sistem')
  expect(await attr()).toBeNull()
  // The choice survives a reload.
  await setTheme(page, 'Koyu')
  await page.reload()
  await expect(page.getByTestId('connection')).toHaveAttribute('data-status', 'connected')
  expect(await attr()).toBe('dark')
})

for (const theme of ['Açık', 'Koyu'] as const) {
  test(`(h) axe finds no violations in the main states (${theme})`, async () => {
    h = await launch({ failAt: 'numeric_verify', askAt: 'analysis', stationMs: 200 })
    const { page } = h
    await setTheme(page, theme)
    await expectNoViolations(page, 'empty / new project')
    await page.getByTestId('project-name').fill('L braket')
    await page.getByTestId('create-project').click()
    await expect(page.getByTestId('dropzone')).toBeVisible()
    await expectNoViolations(page, 'idle / input')
    await page.getByTestId('brief-text').fill('L braket')
    await page.getByTestId('start-run').click()
    await expect(page.getByTestId('dock-wait')).toBeVisible()
    await expectNoViolations(page, 'question')
    await page.getByTestId('question-input').fill('3,5')
    await page.getByTestId('question-submit').click()
    await expect(page.getByTestId('dock-halt')).toBeVisible()
    await expect(page.getByTestId('group-failed')).toBeVisible()
    await page.waitForTimeout(1500) // let the one-time rise/flash animations settle
    await expectNoViolations(page, 'halted')
    await page.getByTestId('retry').click()
    await expect(page.getByTestId('dock-done')).toBeVisible()
    await expect(page.getByTestId('viewer')).toHaveAttribute('data-model-state', 'loaded')
    await page.waitForTimeout(600)
    await expectNoViolations(page, 'completed')
    await page.getByTestId('project-button').click()
    await expect(page.getByTestId('projects-dialog')).toBeVisible()
    await expectNoViolations(page, 'projects dialog')
  })
}

test('evidence screenshots: running, halted, question, completed (dark and light)', async () => {
  mkdirSync(evidenceDir, { recursive: true })
  h = await launch({ failAt: 'numeric_verify', askAt: 'analysis', stationMs: 1200 })
  const { page } = h
  const shot = (state: string, theme: string): Promise<Buffer> =>
    page.screenshot({ path: join(evidenceDir, `${state}-${theme === 'Koyu' ? 'koyu' : 'acik'}.png`) })
  await page.getByTestId('project-name').fill('L braket, M4')
  await page.getByTestId('create-project').click()
  await page.getByTestId('brief-text').fill('40x60 mm, 4 delikli L braket, M4 vidalar için')
  await page.getByTestId('start-run').click()
  await expect(station(page, 'intake')).toHaveAttribute('data-status', 'running')
  for (const theme of ['Koyu', 'Açık'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(250)
    await shot('1-calisiyor', theme)
  }
  await expect(page.getByTestId('dock-wait')).toBeVisible()
  await page.waitForTimeout(600)
  for (const theme of ['Koyu', 'Açık'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(250)
    await shot('3-soru', theme)
  }
  await page.getByTestId('question-input').fill('3,5')
  await page.getByTestId('question-submit').click()
  await expect(page.getByTestId('dock-halt')).toBeVisible({ timeout: 30_000 })
  await page.waitForTimeout(1800)
  for (const theme of ['Koyu', 'Açık'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(250)
    await shot('2-durdu', theme)
  }
  await page.getByTestId('retry').click()
  await expect(page.getByTestId('dock-done')).toBeVisible({ timeout: 40_000 })
  await expect(page.getByTestId('viewer')).toHaveAttribute('data-model-state', 'loaded')
  await page.waitForTimeout(800)
  for (const theme of ['Koyu', 'Açık'] as const) {
    await setTheme(page, theme)
    await page.waitForTimeout(250)
    await shot('4-tamamlandi', theme)
  }
})

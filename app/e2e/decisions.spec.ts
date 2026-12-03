// The decision key end to end with the mock daemon in `--decision-key required` mode (the app's real default):
// the user's decisions reach the daemon through the main process with the key, the renderer never holds it, and the
// folders the AI may read from are managed in Ayarlar.
import { expect, test } from '@playwright/test'
import { type Launched, launch, startRun, station } from './fixtures'

let h: Launched
test.afterEach(async () => {
  await h?.close()
})

test('an answer is sent by the main process with the key; nothing was refused and the key never leaked', async () => {
  h = await launch({ askAt: 'analysis' })
  const { page } = h
  await startRun(page)
  await expect(station(page, 'analysis')).toHaveAttribute('data-status', 'waiting_user')
  await page.getByTestId('question-input').fill('3,5')
  await page.getByTestId('question-submit').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  const stats = await h.stats()
  expect(stats.runs[0]!.answers).toEqual({ wall_mm: '3.5' })
  expect(stats.decisionsKeyed).toBeGreaterThanOrEqual(1)
  expect(stats.decisionsRefused).toBe(0)
  expect(stats.keyLeaks).toBe(0)
})

test('the renderer holds the token but not the key: the same call from the page is refused', async () => {
  h = await launch({ askAt: 'analysis' })
  const { page } = h
  const { decisionKey } = await h.stats()
  expect(decisionKey).toBeTruthy()

  const daemon = await page.evaluate(() => window.cadai.getDaemon())
  expect(JSON.stringify(daemon)).not.toContain(decisionKey!)
  expect(await page.evaluate(() => Object.keys(window.cadai))).not.toContain('decisionKey')

  // The page's own fetch (token, no key) cannot take a decision.
  const refused = await page.evaluate(async () => {
    const d = await window.cadai.getDaemon()
    if (d.status !== 'up') throw new Error('daemon not up')
    const res = await fetch(`${d.info.baseUrl}/v1/settings`, {
      method: 'PUT',
      headers: { Authorization: `Bearer ${d.info.token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ human_decisions: 'relay' })
    })
    return { status: res.status, body: await res.json() }
  })
  expect(refused.status).toBe(403)
  expect(refused.body.error.code).toBe('decision_key_required')

  // Nothing the page can read holds the key.
  const page_ = await page.evaluate(
    () => document.documentElement.outerHTML + JSON.stringify({ ...localStorage })
  )
  expect(page_).not.toContain(decisionKey!)
})

test('the bridge refuses anything that is not a decision route, even from our own page', async () => {
  h = await launch()
  const { page } = h
  const r = await page.evaluate(() =>
    window.cadai.decide({ method: 'POST', path: '/v1/projects', body: { name: 'x' } })
  )
  expect(r.status).toBe(0)
  const before = await h.stats()
  expect(before.decisionsKeyed).toBe(0)
})

async function openSettings(page: import('@playwright/test').Page): Promise<void> {
  await page.getByTestId('tab-settings').click()
  await expect(page.getByTestId('allowed-folders')).toBeVisible()
}

test('Ayarlar: the AI-readable folders are listed, added with the native picker and removed', async () => {
  h = await launch()
  const { page, app } = h
  await openSettings(page)
  const section = page.getByTestId('allowed-folders')
  await expect(section.getByTestId('folders-default')).toContainText('/Users/test/Desktop')
  await expect(section.getByTestId('folders-empty')).toBeVisible()

  await app.evaluate(({ dialog }) => {
    dialog.showOpenDialog = (async () => ({ canceled: false, filePaths: ['/Users/test/parts'] })) as never
  })
  await section.getByTestId('folder-add').click()
  await expect(section.getByTestId('folders-user')).toContainText('/Users/test/parts')
  expect((await h.stats()).allowedFolders).toEqual(['/Users/test/parts'])
  expect((await h.stats()).decisionsKeyed).toBeGreaterThanOrEqual(1)

  await section.getByRole('button', { name: /Kaldır: \/Users\/test\/parts/ }).click()
  await expect(section.getByTestId('folders-empty')).toBeVisible()
  expect((await h.stats()).allowedFolders).toEqual([])
})

test('Ayarlar: a folder the daemon refuses is explained, not silently dropped', async () => {
  h = await launch()
  const { page, app } = h
  await openSettings(page)
  await app.evaluate(({ dialog }) => {
    dialog.showOpenDialog = (async () => ({ canceled: false, filePaths: ['/Users/test/.ssh'] })) as never
  })
  await page.getByTestId('folder-add').click()
  await expect(page.getByRole('alert').filter({ hasText: 'cannot be allowed' })).toBeVisible()
  await expect(page.getByTestId('folders-empty')).toBeVisible()
})

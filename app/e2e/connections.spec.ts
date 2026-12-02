import { expect, test } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import {
  type Launched,
  appDir,
  evidenceDir,
  expectNoViolations,
  launch,
  setTheme,
  startRun
} from './fixtures'

/** Scrolls the settings panel so that `testId` starts at its top edge (or to the very top for null). */
const scrollPanelTo = (page: import('@playwright/test').Page, testId: string | null) =>
  page.locator('#panel-settings').evaluate((el, id) => {
    const body = el.closest('.panel-body') as HTMLElement
    const target = id ? el.querySelector<HTMLElement>(`[data-testid="${id}"]`) : null
    const delta = target ? target.getBoundingClientRect().top - body.getBoundingClientRect().top - 8 : -1e6
    body.scrollBy(0, delta)
  }, testId)

let h: Launched
test.afterEach(async () => {
  await h?.close()
})

const CORE = resolve(appDir, '..', 'core')
const shot = (page: import('@playwright/test').Page, name: string, theme: 'Açık' | 'Koyu') =>
  page.screenshot({ path: join(evidenceDir, `${name}-${theme === 'Koyu' ? 'koyu' : 'acik'}.png`) })

async function openSettings(page: import('@playwright/test').Page): Promise<void> {
  await page.getByTestId('tab-settings').click()
  await expect(page.getByTestId('agent-connections')).toBeVisible()
  await expect(page.getByTestId('client-guide')).toBeVisible()
}

test('(k) Ayarlar > Gelişmiş: başka bir programdan bağlan: pick a client, real paths, copy, source, live status', async () => {
  mkdirSync(evidenceDir, { recursive: true })
  h = await launch({ agentAt: 'analysis' })
  const { page, app } = h

  // The system clipboard is the user's: remember it and put it back.
  const saved = await app.evaluate(({ clipboard }) => clipboard.readText())
  // The documentation link must go to the system browser: record it instead of opening one.
  await app.evaluate(({ shell }) => {
    const g = globalThis as unknown as { __opened: string[] }
    g.__opened = []
    shell.openExternal = async (url: string) => {
      g.__opened.push(url)
    }
  })

  try {
    await startRun(page) // a real run behind the panel: the screenshots show the screen as it is used
    await expect(page.getByTestId('dock-agent')).toBeVisible()
    await openSettings(page)
    await expect(page.getByTestId('tab-settings')).toHaveText('Ayarlar')
    await expect(page.getByRole('heading', { name: 'Gelişmiş: başka bir programdan bağlan' })).toBeVisible()

    // Status: nobody attached; the neutral wording, a waiting hint.
    await expect(page.getByTestId('agent-status')).toHaveAttribute('data-state', 'absent')
    await expect(page.getByTestId('agent-status-title')).toHaveText('Bağlı yapay zekâ yok')
    await expect(page.getByTestId('agent-waiting')).toContainText('Bağlantı bekleniyor…')

    // Default client: the real core path of this machine, no --data-dir (the app was started without one).
    await expect(page.getByTestId('client-name')).toHaveText('Claude Code')
    const claudeCommand = `claude mcp add --transport stdio --scope user cadai -- uv run --directory ${CORE} python -m cadai_core.mcp`
    await expect(page.getByTestId('code-command')).toHaveText(claudeCommand)
    await expect(page.getByTestId('data-dir')).toContainText('varsayılan')
    await expect(page.getByTestId('core-missing')).toHaveCount(0)

    // Copy: the clipboard holds exactly the block, the button confirms.
    await page.getByTestId('copy-command').click()
    await expect(page.getByTestId('copy-command')).toHaveText('Kopyalandı')
    await expect(page.getByTestId('copy-status')).toHaveText('Kopyalandı: Terminal komutu')
    expect(await app.evaluate(({ clipboard }) => clipboard.readText())).toBe(claudeCommand)

    // Evidence, client 1 (and the model note further down), light and dark, with axe.
    for (const theme of ['Açık', 'Koyu'] as const) {
      await setTheme(page, theme)
      await page.waitForTimeout(450)
      await scrollPanelTo(page, null)
      await expectNoViolations(page, `settings, Claude Code (${theme})`)
      await shot(page, '13-ayarlar-durum-ve-istemci-secimi', theme)
      await scrollPanelTo(page, 'client-guide')
      await shot(page, '14-ayarlar-istemci-1-claude-code', theme)
    }

    // Second client with the keyboard: arrow keys move the radio choice.
    await page.getByTestId('client-claude-code').focus()
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await expect(page.getByTestId('client-name')).toHaveText('Codex CLI')
    await expect(page.getByTestId('code-command')).toHaveText(
      `codex mcp add cadai -- uv run --directory ${CORE} python -m cadai_core.mcp`
    )
    await expect(page.getByTestId('code-toml')).toContainText('[mcp_servers.cadai]')
    for (const theme of ['Açık', 'Koyu'] as const) {
      await setTheme(page, theme)
      await page.waitForTimeout(450)
      await scrollPanelTo(page, 'client-guide')
      await expectNoViolations(page, `settings, Codex (${theme})`)
      await shot(page, '15-ayarlar-istemci-2-codex', theme)
    }

    // The copy button works from the keyboard.
    await page.getByTestId('copy-toml').focus()
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('copy-status')).toHaveText('Kopyalandı: Alternatif: ~/.codex/config.toml')
    expect(await app.evaluate(({ clipboard }) => clipboard.readText())).toBe(
      await page.getByTestId('code-toml').innerText()
    )

    // No code block is cut off: every block is fully inside the panel (wraps instead of scrolling sideways).
    const clipped = await page.getByTestId('client-guide').evaluate((guide) => {
      const body = guide.closest('.panel-body') as HTMLElement
      return [...guide.querySelectorAll<HTMLElement>('pre, figure, li, p')].filter(
        (el) =>
          el.scrollWidth > el.clientWidth + 1 ||
          el.getBoundingClientRect().right > body.getBoundingClientRect().right + 1
      ).length
    })
    expect(clipped).toBe(0)

    // The model note and the "other model" note are on the screen, honest and neutral.
    await expect(page.getByTestId('capability-measured')).toContainText('Başka modellerle başarı ölçülmedi')
    await expect(page.getByTestId('alt-model-note')).toContainText('MCP yapılandırması değişmez')
    for (const theme of ['Açık', 'Koyu'] as const) {
      await setTheme(page, theme)
      await page.waitForTimeout(450)
      await page.getByTestId('capability-note').scrollIntoViewIfNeeded()
      await page.locator('#panel-settings').evaluate((el) => el.closest('.panel-body')!.scrollTo(0, 1e6))
      await expectNoViolations(page, `settings, model note (${theme})`)
      await shot(page, '16-ayarlar-model-notu', theme)
    }

    // The documentation link opens in the system browser, by id; the page itself does not navigate.
    const urlBefore = page.url()
    await page.getByTestId('source-codex').click()
    await expect
      .poll(() => app.evaluate(() => (globalThis as unknown as { __opened: string[] }).__opened))
      .toEqual(['https://developers.openai.com/codex/mcp'])
    expect(page.url()).toBe(urlBefore)

    // Live status: an AI client attaches, the screen flips by itself, and back.
    await h.control('/scenario?mcp=1&mcpName=Codex')
    await expect(page.getByTestId('agent-status')).toHaveAttribute('data-state', 'connected')
    await expect(page.getByTestId('agent-status-title')).toHaveText('Codex bağlı')
    await expect(page.getByTestId('mcp-badge')).toHaveText('Codex bağlı')
    await expect(page.getByTestId('agent-waiting')).toHaveCount(0)
    await h.control('/scenario?mcp=2')
    await expect(page.getByTestId('agent-status')).toHaveAttribute('data-state', 'absent')
    await expect(page.getByTestId('agent-status-detail')).toContainText('Son görülme: 5 dk önce')
    await h.control('/scenario?mcp=1&mcpName=null')
    await expect(page.getByTestId('agent-status-title')).toHaveText('Yapay zekâ bağlı (MCP)')
  } finally {
    await app.evaluate(({ clipboard }, text) => clipboard.writeText(text), saved)
  }
})

test('(k2) the data folder the app was started with is passed on, with a path that needs quoting', async () => {
  h = await launch({}, { CADAI_DATA_DIR: "/tmp/cadai data/it's" })
  const { page } = h
  await openSettings(page)
  await expect(page.getByTestId('code-command')).toHaveText(
    `claude mcp add --transport stdio --scope user cadai -- uv run --directory ${CORE} python -m cadai_core.mcp --data-dir '/tmp/cadai data/it'\\''s'`
  )
  await expect(page.getByTestId('data-dir')).toContainText("/tmp/cadai data/it's")
  await expect(page.getByTestId('same-core')).toContainText('aynı olmalı')
  await page.getByTestId('client-claude-desktop').click()
  const json = JSON.parse(await page.getByTestId('code-config').innerText())
  expect(json.mcpServers.cadai.args.slice(-2)).toEqual(['--data-dir', "/tmp/cadai data/it's"])
})

test('(k3) from "waiting for the AI" the way to the connection screen is one keyboard step', async () => {
  h = await launch({ agentAt: 'analysis' })
  const { page } = h
  await startRun(page)
  await expect(page.getByTestId('dock-agent')).toHaveAttribute('data-agent', 'absent')
  await page.getByTestId('agent-connect').focus()
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('tab-settings')).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('agent-connections')).toBeVisible()
  // Ctrl/Cmd+, and 1/2/3 reach the tabs too.
  await page.keyboard.press('ControlOrMeta+1')
  await expect(page.getByTestId('tab-input')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('ControlOrMeta+,')
  await expect(page.getByTestId('tab-settings')).toHaveAttribute('aria-selected', 'true')
})

test('(k4) the bridge opens documentation only by known id and writes only text to the clipboard', async () => {
  h = await launch()
  const { page, app } = h
  await app.evaluate(({ shell }) => {
    const g = globalThis as unknown as { __opened: string[] }
    g.__opened = []
    shell.openExternal = async (url: string) => {
      g.__opened.push(url)
    }
  })
  const out = await page.evaluate(async () => {
    const bridge = window.cadai
    return {
      url: await bridge.openSource('https://evil.example/'),
      proto: await bridge.openSource('__proto__'),
      num: await bridge.openSource(7 as unknown as string),
      empty: await bridge.copyText(''),
      huge: await bridge.copyText('x'.repeat(50_000)),
      obj: await bridge.copyText({} as unknown as string)
    }
  })
  expect(out).toEqual({
    url: { ok: false },
    proto: { ok: false },
    num: { ok: false },
    empty: false,
    huge: false,
    obj: false
  })
  expect(await app.evaluate(() => (globalThis as unknown as { __opened: string[] }).__opened)).toEqual([])
})

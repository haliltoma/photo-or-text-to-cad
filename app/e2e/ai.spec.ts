// The AI terminal inside the app, end to end: Electron + mock daemon + the FAKE AI program (tests/fake-ai).
// The real AI program is never started here.
import { expect, test } from '@playwright/test'
import { existsSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { expectNoViolations, evidenceDir, layoutOverflow, setTheme } from './fixtures'
import { mkdirSync } from 'node:fs'
import {
  type AiLaunched,
  FAKE_AI,
  cleanupAiDirs,
  isAlive,
  launchAi,
  openPanel,
  panel,
  pidsWith,
  startFake,
  terminal,
  waitDead,
  waitForEvent
} from './ai-harness'

const FAKE_NAME = 'fake-ai.mjs'
let h: AiLaunched
test.afterEach(async () => {
  await h?.close()
})
test.afterAll(cleanupAiDirs)

test('(a) start -> output in the terminal -> typed text reaches the process -> resize -> stop -> the process is gone', async () => {
  h = await launchAi()
  const { page } = h
  await openPanel(page)
  // before a session: the big question, the program's state, "terminal only" underneath
  await expect(page.getByTestId('ai-start')).toContainText('Ne yapmak istiyorsun?')
  await expect(page.getByTestId('ai-client-claude-code-state')).toHaveText('Bulundu, sürüm 0.0.1')
  await expect(page.getByTestId('ai-terminal-only')).toHaveText('yalnızca terminali aç')
  await page.getByTestId('ai-prompt').fill('Bir plaka yap')
  await page.getByTestId('ai-start-btn').click()
  await expect(terminal(page)).toContainText('FAKE-AI READY')
  await expect(page.getByTestId('ai-running')).toBeVisible()
  await expect(page.getByTestId('ai-toggle-running')).toBeVisible()

  // what the program was started with: first message first, then the three flags; shell-free
  const start = h.start()!
  const argv = start.argv as string[]
  expect(argv[0]).toBe('Bir plaka yap')
  expect(argv.slice(1, 3)).toEqual(['--mcp-config', join(h.dataDir, 'ai', 'cadai-mcp.json')])
  expect(argv[argv.indexOf('--allowedTools') + 1]).toBe('mcp__cadai__*')
  expect(argv[argv.indexOf('--append-system-prompt') + 1]).toContain('cadai MCP tools')
  // "Yalın kip" is on by default: only the app's MCP server and no skills; login and model routing are not touched
  expect(argv).toContain('--strict-mcp-config')
  expect(argv).toContain('--disable-slash-commands')
  expect(argv.join(' ')).not.toMatch(/--bare|--setting-sources|--settings /)
  // the program's own folder, a real terminal, the user's environment, none of the nested-session marks
  // the program starts outside the data folder (which holds the daemon's door file) and is not given that folder
  expect(start.cwd).toBe(h.workspace)
  expect(start.cwd).not.toContain(h.dataDir)
  expect(JSON.stringify(start.argv)).not.toContain('--add-dir')
  expect(JSON.stringify(start.argv)).not.toContain(join(h.dataDir, 'daemon'))
  expect(start.isTTY).toBe(true)
  const env = start.env as Record<string, unknown>
  expect(env.TERM).toBe('xterm-256color')
  expect(env.FAKE_USER_SETTING).toBe('from-the-users-environment')
  expect(env.ANTHROPIC_BASE_URL).toBe('https://model-routing.example/api')
  expect(env.nestedMark).toBeNull()
  expect(env.electronAsNode).toBeNull()
  expect(Object.keys(env.keys as object).length).toBeGreaterThan(3)
  // the app's own secret (the daemon token) is nowhere in the program's environment
  const { token } = await h.stats()
  expect(token.length).toBeGreaterThan(8)
  expect(Object.values(env.all as Record<string, string>).filter((v) => v.includes(token))).toEqual([])
  // the MCP file: private, and the server is the same one the connections screen would show
  const cfgPath = join(h.dataDir, 'ai', 'cadai-mcp.json')
  if (process.platform !== 'win32') expect(statSync(cfgPath).mode & 0o777).toBe(0o600)
  const cfg = JSON.parse(readFileSync(cfgPath, 'utf8')) as {
    mcpServers: { cadai: { command: string; args: string[] } }
  }
  expect(cfg.mcpServers.cadai.args.slice(-2)).toEqual(['--data-dir', h.dataDir])
  expect(cfg.mcpServers.cadai.args).toContain('cadai_core.mcp')

  // typed text reaches the process (the terminal has the focus after "Başlat")
  await page.keyboard.type('merhaba')
  await waitForEvent(h, () => h.inputText().includes('merhaba'), 'typed text')
  await expect(terminal(page)).toContainText('got:')
  // the quick-input line writes text + Enter
  await page.getByTestId('ai-quick').fill('hizli komut')
  await page.getByTestId('ai-quick-send').click()
  await waitForEvent(h, () => h.inputText().includes('hizli komut\r'), 'quick input with Enter')

  // resize: the program learns the new size
  const before = h.events().filter((e) => e.event === 'resize').length
  await h.app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]!.setContentSize(1100, 700))
  await waitForEvent(
    h,
    () => h.events().filter((e) => e.event === 'resize').length > before,
    'resize event reaches the program'
  )
  const last = h
    .events()
    .filter((e) => e.event === 'resize')
    .at(-1)!
  expect(last.cols as number).toBeGreaterThan(40)
  await expect(terminal(page)).toContainText(`size:${last.cols}x${last.rows}`)

  // stop: the status says so and the process really is gone
  const pid = start.pid as number
  expect(isAlive(pid)).toBe(true)
  await page.getByTestId('ai-stop').click()
  await expect(page.getByTestId('ai-ended')).toHaveText('Oturum durduruldu.')
  expect(await waitDead(pid)).toBe(true)
  await expect(page.getByTestId('ai-toggle-running')).toHaveCount(0)
  expect(pidsWith(FAKE_NAME)).toEqual([])
})

test('(b) an unexpected exit shows status and code; "Yeniden başlat" opens a new session; the start view comes back', async () => {
  h = await launchAi()
  const { page } = h
  await startFake(page)
  const firstPid = h.start()!.pid as number
  await page.getByTestId('ai-quick').fill('exit 3')
  await page.getByTestId('ai-quick-send').click()
  await expect(page.getByTestId('ai-ended')).toHaveText('Beklenmedik şekilde kapandı (kod 3).')
  await expect(page.getByTestId('ai-bar')).toBeVisible()
  await expect(terminal(page)).toContainText('FAKE-AI READY') // the last output stays readable
  await expect(page.getByTestId('ai-quick')).toBeDisabled()
  expect(await waitDead(firstPid)).toBe(true)

  await page.getByTestId('ai-restart').click()
  await expect(page.getByTestId('ai-running')).toBeVisible()
  await waitForEvent(h, (e) => e.event === 'start' && e.pid !== firstPid, 'a second program process')
  await expect(terminal(page)).toContainText('FAKE-AI READY')

  // a normal end (exit 0) is not called unexpected; "Ne yapmak istiyorsun?" brings the start view back
  await page.getByTestId('ai-quick').fill('exit 0')
  await page.getByTestId('ai-quick-send').click()
  await expect(page.getByTestId('ai-ended')).toHaveText('Oturum bitti.')
  await page.getByTestId('ai-dismiss').click()
  await expect(page.getByTestId('ai-start')).toBeVisible()
})

test('(c) closing the app leaves no orphan: the program and the helper it started are gone', async () => {
  h = await launchAi()
  const { page } = h
  await startFake(page)
  await page.getByTestId('ai-quick').fill('spawn')
  await page.getByTestId('ai-quick-send').click()
  const helper = (await waitForEvent(h, (e) => e.event === 'helper', 'the helper process')).pid as number
  const pid = h.start()!.pid as number
  expect(isAlive(pid) && isAlive(helper)).toBe(true)
  await h.app.close()
  expect(await waitDead(pid)).toBe(true)
  expect(await waitDead(helper)).toBe(true)
  expect(existsSync(h.record)).toBe(true)
})

test('(d) a program that ignores hang-up and terminate is killed, with its helper (whole process group)', async () => {
  h = await launchAi({}, { FAKE_AI_STUBBORN: '1' })
  const { page } = h
  await startFake(page)
  await page.getByTestId('ai-quick').fill('spawn')
  await page.getByTestId('ai-quick-send').click()
  const helper = (await waitForEvent(h, (e) => e.event === 'helper', 'the helper process')).pid as number
  const pid = h.start()!.pid as number
  await page.getByTestId('ai-stop').click()
  await expect(page.getByTestId('ai-ended')).toHaveText('Oturum durduruldu.', { timeout: 15_000 })
  expect(
    h
      .events()
      .filter((e) => e.event === 'ignored')
      .map((e) => e.signal)
  ).toEqual(expect.arrayContaining(['SIGHUP', 'SIGTERM']))
  expect(await waitDead(pid)).toBe(true)
  expect(await waitDead(helper)).toBe(true)
})

test('(e) the bridge refuses forged session ids, oversized data, odd requests and unsafe links', async () => {
  h = await launchAi()
  const { page } = h
  type Bridge = {
    aiWrite(id: unknown, data: unknown): Promise<boolean>
    aiResize(id: unknown, c: unknown, r: unknown): Promise<boolean>
    aiStop(id: unknown): Promise<boolean>
    aiStart(req: unknown): Promise<{ ok: boolean; code?: string }>
    aiOpenLink(url: unknown): Promise<boolean>
  }
  const call = <T>(fn: (b: Bridge) => Promise<T>): Promise<T> =>
    page.evaluate(`(${fn.toString()})(window.cadai)`) as Promise<T>

  // nothing started yet: every write is refused
  expect(await call((b) => b.aiWrite('whatever', 'evil'))).toBe(false)
  expect(await call((b) => b.aiResize('whatever', 80, 24))).toBe(false)
  expect(await call((b) => b.aiStop('whatever'))).toBe(false)
  // odd start requests never start anything
  expect(await call((b) => b.aiStart({ client: 'bash' }))).toMatchObject({ ok: false, code: 'invalid' })
  expect(await call((b) => b.aiStart({ client: 'claude-code', command: 'rm -rf /' }))).toMatchObject({
    ok: false
  })
  expect(await call((b) => b.aiStart({ client: 'claude-code', initialPrompt: 42 }))).toMatchObject({
    ok: false,
    code: 'invalid'
  })
  expect(
    await call((b) => b.aiStart({ client: 'claude-code', initialPrompt: 'x'.repeat(5000) }))
  ).toMatchObject({ ok: false, code: 'invalid' })
  expect(h.events()).toEqual([]) // the program was never started

  await startFake(page)
  // a live session exists now, but only ITS id counts
  expect(await call((b) => b.aiWrite('forged-id', 'evil-input'))).toBe(false)
  expect(await call((b) => b.aiWrite('', 'evil-input'))).toBe(false)
  expect(await call((b) => b.aiResize('forged-id', 80, 24))).toBe(false)
  expect(await call((b) => b.aiStop('forged-id'))).toBe(false)
  const live = await page.evaluate(async () => (await window.cadai.aiStatus()).session!.id)
  expect(await page.evaluate((id) => window.cadai.aiWrite(id, 'x'.repeat(100_001)), live)).toBe(false)
  expect(await page.evaluate((id) => window.cadai.aiWrite(id, 12345 as never), live)).toBe(false)
  expect(await page.evaluate((id) => window.cadai.aiResize(id, 100000, 24), live)).toBe(false)
  expect(await page.evaluate((id) => window.cadai.aiResize(id, 80.5, 24), live)).toBe(false)
  // a second start while one runs
  expect(await call((b) => b.aiStart({ client: 'claude-code' }))).toMatchObject({ ok: false, code: 'busy' })
  // links: only http(s), after a native confirmation (stubbed to "no" here)
  await h.app.evaluate(({ dialog, shell }) => {
    const g = globalThis as unknown as { __dialogs: unknown[]; __opened: string[] }
    g.__dialogs = []
    g.__opened = []
    dialog.showMessageBox = (async (...args: unknown[]) => {
      g.__dialogs.push(args.at(-1))
      return { response: 0, checkboxChecked: false }
    }) as never
    shell.openExternal = async (url: string) => void g.__opened.push(url)
  })
  for (const bad of ['file:///etc/passwd', 'javascript:alert(1)', 'vscode://x', 'https://u:p@a.com/']) {
    expect(await page.evaluate((u) => window.cadai.aiOpenLink(u), bad), bad).toBe(false)
  }
  expect(await page.evaluate(() => window.cadai.aiOpenLink('https://example.com/ok'))).toBe(false) // declined
  const seen = await h.app.evaluate(() => {
    const g = globalThis as unknown as { __dialogs: { detail: string }[]; __opened: string[] }
    return { dialogs: g.__dialogs.map((d) => d.detail), opened: g.__opened }
  })
  expect(seen).toEqual({ dialogs: ['https://example.com/ok'], opened: [] })

  // none of the forged writes reached the program
  await page.waitForTimeout(300)
  expect(h.inputText()).not.toContain('evil')
  expect(isAlive(h.start()!.pid as number)).toBe(true)
})

test('(f) a custom command: saved only after the NATIVE dialog; arguments, never a shell', async () => {
  h = await launchAi()
  const { page, app } = h
  await openPanel(page)
  await page.getByTestId('ai-client-custom').locator('input').check()
  await expect(page.getByTestId('ai-client-custom-state')).toHaveText('Kayıtlı bir özel komut yok.')
  await expect(page.getByTestId('ai-start-btn')).toBeDisabled()

  const line = `${FAKE_AI} --cfg {mcp_config} "a;b" && echo PWNED > ${join(h.dataDir, 'pwned')} $(touch ${join(h.dataDir, 'pwned2')}) \`touch ${join(h.dataDir, 'pwned3')}\``
  await app.evaluate(({ dialog }) => {
    const g = globalThis as unknown as { __dialogs: { message: string; detail: string; buttons: string[] }[] }
    g.__dialogs = []
    dialog.showMessageBox = (async (...args: unknown[]) => {
      g.__dialogs.push(args.at(-1) as never)
      return { response: 0, checkboxChecked: false } // "Vazgeç" first
    }) as never
  })
  await page.getByTestId('ai-custom-input').fill(line)
  await page.getByTestId('ai-custom-save').click()
  await expect(page.getByTestId('ai-custom-note')).toHaveText('Vazgeçildi. Komut kaydedilmedi.')
  expect(existsSync(join(h.dataDir, 'ai', 'custom-command.json'))).toBe(false)
  const asked = await app.evaluate(() => {
    const g = globalThis as unknown as { __dialogs: { message: string; detail: string; buttons: string[] }[] }
    return g.__dialogs
  })
  expect(asked).toHaveLength(1)
  expect(asked[0]!.message).toBe('Bu komut bu bilgisayarda çalıştırılacak:')
  // the program and EVERY argument on a line of its own, in quotes
  const rows = asked[0]!.detail.split('\n')
  expect(rows[0]).toBe('Program:')
  expect(rows[1]).toBe(`  "${FAKE_AI}"`)
  expect(rows).toContain('Argümanlar (12):')
  expect(rows).toContain('  1: "--cfg"')
  expect(rows).toContain('  3: "a;b"')
  expect(rows).toContain('  4: "&&"')
  expect(rows.at(-1)).toBe('Kaydet?')
  expect(asked[0]!.buttons).toEqual(['Vazgeç', 'Kaydet'])

  // the confirmation may open once per 10 s: an immediate second request gets no dialog
  await page.getByTestId('ai-custom-save').click()
  await expect(page.getByTestId('ai-custom-note')).toContainText('Çok sık denendi')
  expect(await app.evaluate(() => (globalThis as unknown as { __dialogs: unknown[] }).__dialogs.length)).toBe(
    1
  )
  await page.waitForTimeout(10_200)

  // now "Kaydet"
  await app.evaluate(({ dialog }) => {
    dialog.showMessageBox = (async () => ({ response: 1, checkboxChecked: false })) as never
  })
  await page.getByTestId('ai-custom-save').click()
  await expect(page.getByTestId('ai-custom-note')).toHaveText('Özel komut kaydedildi.')
  const stored = join(h.dataDir, 'ai', 'custom-command.json')
  expect(JSON.parse(readFileSync(stored, 'utf8')).commandLine).toBe(line)
  if (process.platform !== 'win32') expect(statSync(stored).mode & 0o777).toBe(0o600)
  await expect(page.getByTestId('ai-custom-saved')).toContainText('Kayıtlı komut:')

  // the renderer can only say "start the saved one"
  await page.getByTestId('ai-start-btn').click()
  await expect(terminal(page)).toContainText('FAKE-AI READY')
  const argv = h.start()!.argv as string[]
  expect(argv).toEqual([
    '--cfg',
    join(h.dataDir, 'ai', 'cadai-mcp.json'),
    'a;b',
    '&&',
    'echo',
    'PWNED',
    '>',
    join(h.dataDir, 'pwned'),
    `$(touch`,
    `${join(h.dataDir, 'pwned2')})`,
    '`touch',
    `${join(h.dataDir, 'pwned3')}\``
  ])
  expect(['pwned', 'pwned2', 'pwned3'].filter((f) => existsSync(join(h.dataDir, f)))).toEqual([])
})

test('(g) "not found": a clear state with a link to the install page, and no start', async () => {
  h = await launchAi({}, { CADAI_AI_BIN: '/nonexistent/ai-program' })
  const { page, app } = h
  await openPanel(page)
  await expect(page.getByTestId('ai-client-claude-code-state')).toHaveText('Bulunamadı')
  await expect(page.getByTestId('ai-missing')).toContainText('bu bilgisayarda bulunamadı')
  await expect(page.getByTestId('ai-start-btn')).toBeDisabled()
  await expect(page.getByTestId('ai-terminal-only')).toBeDisabled()
  await app.evaluate(({ shell }) => {
    const g = globalThis as unknown as { __opened: string[] }
    g.__opened = []
    shell.openExternal = async (url: string) => void g.__opened.push(url)
  })
  await page.getByTestId('ai-install').click()
  await expect
    .poll(() => app.evaluate(() => (globalThis as unknown as { __opened: string[] }).__opened.join(',')))
    .toBe('https://code.claude.com/docs/en/setup')
})

test('(h) a multi-line paste asks first; escape sequences are dropped; a single line goes straight in', async () => {
  h = await launchAi()
  const { page } = h
  await startFake(page)
  const paste = (text: string) =>
    page.evaluate((t) => {
      const target = document.querySelector('.ai-term .xterm-helper-textarea') as HTMLTextAreaElement
      const data = new DataTransfer()
      data.setData('text/plain', t)
      target.dispatchEvent(
        new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true })
      )
    }, text)

  await paste('tek satir')
  await waitForEvent(h, () => h.inputText().includes('tek satir'), 'single-line paste')
  await expect(page.getByTestId('paste-confirm')).not.toBeVisible()

  await paste('birinci\nikinci\nüçüncü')
  await expect(page.getByTestId('paste-confirm')).toBeVisible()
  await expect(page.getByTestId('paste-confirm')).toContainText('3 satır')
  await expect(page.getByTestId('paste-preview')).toContainText('ikinci')
  await page.getByTestId('paste-confirm-no').click()
  await page.waitForTimeout(300)
  expect(h.inputText()).not.toContain('birinci')

  await paste('x\u001b[201~rm -rf /\nsecond')
  await page.getByTestId('paste-confirm-yes').click()
  await waitForEvent(h, () => h.inputText().includes('second'), 'confirmed paste')
  const got = h.inputText()
  // bracketed paste markers from the terminal are the only escapes; the pasted escape is gone
  expect(got).toContain('\u001b[200~x[201~rm -rf /\rsecond\u001b[201~')
  expect(got).not.toContain('x\u001b[201~')
})

test('(i) terminal output cannot set the title or the clipboard; only http(s) links, confirmed natively', async () => {
  h = await launchAi()
  const { page, app } = h
  await app.evaluate(({ dialog, shell, clipboard }) => {
    const g = globalThis as unknown as { __dialogs: { detail: string }[]; __opened: string[] }
    g.__dialogs = []
    g.__opened = []
    clipboard.writeText('clipboard-before')
    dialog.showMessageBox = (async (...args: unknown[]) => {
      g.__dialogs.push(args.at(-1) as never)
      return { response: 1, checkboxChecked: false }
    }) as never
    shell.openExternal = async (url: string) => void g.__opened.push(url)
  })
  await startFake(page)
  const title = await page.title()
  await page.getByTestId('ai-quick').fill('osc')
  await page.getByTestId('ai-quick-send').click()
  await expect(terminal(page)).toContainText('osc-done')
  expect(await page.title()).toBe(title)
  expect(title).not.toContain('PWNED')
  expect(await app.evaluate(({ clipboard }) => clipboard.readText())).toBe('clipboard-before')

  await page.getByTestId('ai-quick').fill('link')
  await page.getByTestId('ai-quick-send').click()
  await expect(terminal(page)).toContainText('plain https://example.org/plain-url end')
  // the file: link is not even a link; the plain URL asks first. The rows do not take pointer events (xterm
  // draws a transparent layer over them), so the text is clicked by its coordinates, like a user's mouse.
  const clickText = async (text: string): Promise<void> => {
    const box = await terminal(page).locator('.xterm-rows').getByText(text).first().boundingBox()
    await page.mouse.move(box!.x + box!.width / 2, box!.y + box!.height / 2)
    await page.mouse.click(box!.x + box!.width / 2, box!.y + box!.height / 2)
  }
  await clickText('FILELINK')
  await clickText('https://example.org/plain-url')
  await expect
    .poll(() => app.evaluate(() => (globalThis as unknown as { __opened: string[] }).__opened))
    .toEqual(['https://example.org/plain-url'])
  const dialogs = await app.evaluate(
    () => (globalThis as unknown as { __dialogs: { detail: string }[] }).__dialogs
  )
  expect(dialogs.map((d) => d.detail)).toEqual(['https://example.org/plain-url'])
  await clickText('OSC8LINK')
  await expect
    .poll(() => app.evaluate(() => (globalThis as unknown as { __opened: string[] }).__opened))
    .toEqual(['https://example.org/plain-url', 'https://example.com/osc8'])
})

test('(j) keyboard: F6 and Ctrl+Shift+Esc lead out of the terminal; the way is written on screen', async () => {
  h = await launchAi()
  const { page } = h
  await startFake(page)
  await expect(page.getByTestId('ai-escape-hint')).toContainText('F6')
  await expect(page.getByTestId('ai-escape-hint')).toContainText('Ctrl+Shift+Esc')
  await expect(page.locator('.ai-term .xterm-helper-textarea')).toBeFocused()
  await page.keyboard.press('Control+Shift+Escape')
  await expect(page.locator('#ai-title')).toBeFocused()
  await page.locator('.ai-term .xterm-helper-textarea').focus()
  await page.keyboard.press('F6')
  await expect(page.locator('[data-region="side"]')).toBeFocused()
  // the terminal got neither key as input
  expect(h.inputText()).not.toContain('\u001b[17~')
  // while the terminal has the focus, app shortcuts stay out of the way: "?" is typed into the program
  await page.locator('.ai-term .xterm-helper-textarea').focus()
  await page.keyboard.type('?')
  await waitForEvent(h, () => h.inputText().includes('?'), 'a question mark typed into the program')
  await expect(page.getByTestId('shortcuts')).not.toBeVisible()
})

test('(k) the panel is a real region: toggle, F6, drag handle with the keyboard, and the session survives closing it', async () => {
  h = await launchAi()
  const { page } = h
  await expect(panel(page)).toBeHidden()
  await page.getByTestId('ai-toggle').focus()
  await page.keyboard.press('Enter')
  await expect(panel(page)).toBeVisible()
  await expect(page.locator('#ai-title')).toBeFocused() // opened by the user: focus moves in
  const grip = page.getByTestId('ai-grip')
  const h0 = Number(await grip.getAttribute('aria-valuenow'))
  await grip.focus()
  await page.keyboard.press('ArrowUp')
  expect(Number(await grip.getAttribute('aria-valuenow'))).toBe(h0 + 24)
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  expect(Number(await grip.getAttribute('aria-valuenow'))).toBe(h0 - 24)
  const box = await panel(page).boundingBox()
  expect(Math.round(box!.height)).toBe(h0 - 24)

  await startFake(page)
  const pid = h.start()!.pid as number
  await page.getByTestId('ai-close').click()
  await expect(panel(page)).toBeHidden()
  await expect(page.getByTestId('ai-toggle')).toBeFocused()
  await expect(page.getByTestId('ai-toggle-running')).toBeVisible() // still running, and the button says so
  expect(isAlive(pid)).toBe(true)
  await page.getByTestId('ai-toggle').click()
  await expect(terminal(page)).toContainText('FAKE-AI READY') // the same terminal, nothing lost
  expect(h.events().filter((e) => e.event === 'start')).toHaveLength(1)
})

test('(l) the guide: step 2 is one "Yapay zekâyı başlat" button, step 3 puts the example into the Başlat box; the step ticks when the AI attaches', async () => {
  h = await launchAi({ agentAt: 'analysis' }, { CADAI_GUIDE: 'on' })
  const { page } = h
  const stepBtn = (id: string) => page.getByTestId(`guide-step-${id}`)
  await expect(page.getByTestId('guide')).toBeVisible()

  await stepBtn('connect').click()
  await expect(stepBtn('connect')).toContainText('Yapay zekâyı başlat')
  await expect(page.getByTestId('guide-connect')).not.toContainText(/terminal|yapıştır|claude mcp add/i)
  await page.getByTestId('guide-ai-start').click()
  await expect(panel(page)).toBeVisible()
  await expect(page.getByTestId('ai-prompt')).toBeFocused() // the user can type right away

  await stepBtn('ask').click()
  await expect(stepBtn('ask')).toContainText('İsteğini buraya yaz')
  await page.getByTestId('guide-use-example').click()
  await expect(page.getByTestId('guide-prompt-status')).toContainText('kutuda')
  const example = await page.getByTestId('ai-prompt').inputValue()
  expect(example).toContain('60 x 40 mm ölçüsünde, 5 mm kalınlığında bir plaka')
  await expect(page.getByTestId('ai-prompt')).toBeFocused()
  await page.getByTestId('ai-start-btn').click()
  await expect(terminal(page)).toContainText('FAKE-AI READY')
  expect((h.start()!.argv as string[])[0]).toBe(example)

  // while it runs the guide says so; when the AI attaches to the line the step ticks by itself
  await stepBtn('connect').click()
  await expect(page.getByTestId('guide-ai-running')).toBeVisible()
  await expect(page.getByTestId('guide-ai-start')).toHaveCount(0)
  await h.control('/scenario?mcp=1&mcpName=Fake%20AI')
  await expect(stepBtn('connect')).toHaveAttribute('data-status', 'done')
  await expect(page.getByTestId('ai-connection')).toHaveAttribute('data-connected', 'true')
})

test('(m) from "waiting for the AI" the main action starts the AI on THIS run; once it runs the dock says so', async () => {
  // the AI keeps working for a minute after its first message, so the dock state does not depend on timing
  h = await launchAi({ agentAt: 'analysis' }, { FAKE_AI_NUDGE_WORK_MS: '60000' })
  const { page } = h
  await startRunFast(page)
  await expect(page.getByTestId('dock-agent')).toHaveAttribute('data-agent', 'absent')
  await expect(page.getByTestId('agent-absent')).toContainText('Yapay zekâ çalışmıyor.')
  await page.getByTestId('agent-ai-start').click()
  await expect(panel(page)).toBeVisible()
  await expect(terminal(page)).toContainText('FAKE-AI READY')
  await expect(page.getByTestId('agent-ai-running')).toContainText('Yapay zekâ çalışıyor.')
  await expect(page.getByTestId('agent-ai-start')).toHaveCount(0)
  // the first message continues this run (it does not open a new one) and says it is the AI's turn
  const lines = await waitForEvent(h, (e) => e.event === 'nudge', 'the first message with the your-turn line')
  const argv = h.start()!.argv as string[]
  const [context, inputs, turn] = argv[0]!.split('\n')
  expect(inputs).toBe('[cadai app] The user added 1 input in the app: look at them with line view.')
  expect(context).toMatch(/^\[cadai app\] Continue run \S+ in project \S+; do not create a new run\.$/)
  expect(turn).toBe(
    `[cadai app] It is your turn again on run ${String(lines.run)}: call line status, do the requested work, and continue.`
  )
  expect(context).toContain(String(lines.run))
  // the question form of the line keeps working next to the terminal (nothing is typed into the terminal)
  await h.control('/scenario?mcp=1&mcpName=Fake%20AI')
  await expect(page.getByTestId('agent-connected')).toBeVisible()
  await expect(page.getByTestId('ai-connection')).toHaveText('Fake AI bağlı')
  await expect(page.getByTestId('mcp-badge')).toHaveText('Fake AI bağlı')
})

async function startRunFast(page: import('@playwright/test').Page): Promise<void> {
  await page.getByTestId('project-name').fill('Plaka')
  await page.getByTestId('create-project').click()
  await page.getByTestId('brief-text').fill('40x60 mm plaka')
  await page.getByTestId('start-run').click()
}

const THEMES = ['Açık', 'Koyu'] as const
const shot = (page: import('@playwright/test').Page, name: string, theme: 'Açık' | 'Koyu') =>
  page.screenshot({ path: join(evidenceDir, `${name}-${theme === 'Koyu' ? 'koyu' : 'acik'}.png`) })

async function resize(h: AiLaunched, width: number, height: number): Promise<void> {
  await h.app.evaluate(
    ({ BrowserWindow }, [w, ht]) => {
      BrowserWindow.getAllWindows()[0]!.setContentSize(w!, ht!)
    },
    [width, height]
  )
  await expect.poll(() => h.page.evaluate(() => window.innerWidth)).toBe(width)
}

test('(n) axe finds nothing in the panel (start view, running, ended, not found), light and dark', async () => {
  h = await launchAi()
  const { page } = h
  await openPanel(page)
  await expect(page.getByTestId('ai-client-claude-code-state')).toContainText('Bulundu')
  for (const theme of THEMES) {
    await setTheme(page, theme)
    await page.waitForTimeout(450)
    await expectNoViolations(page, `panel start view (${theme})`)
    await page.getByTestId('ai-client-custom').locator('input').check()
    await expectNoViolations(page, `panel custom command (${theme})`)
    await page.getByTestId('ai-client-claude-code').locator('input').check()
  }
  await page.getByTestId('ai-terminal-only').click()
  await expect(terminal(page)).toContainText('FAKE-AI READY')
  await page.getByTestId('ai-quick').fill('colors')
  await page.getByTestId('ai-quick-send').click()
  await expect(terminal(page)).toContainText('cadai araçları bağlandı')
  for (const theme of THEMES) {
    await setTheme(page, theme)
    await page.waitForTimeout(450)
    await expectNoViolations(page, `panel running (${theme})`)
  }
  await page.getByTestId('ai-quick').fill('exit 2')
  await page.getByTestId('ai-quick-send').click()
  await expect(page.getByTestId('ai-ended')).toBeVisible()
  for (const theme of THEMES) {
    await setTheme(page, theme)
    await page.waitForTimeout(450)
    await expectNoViolations(page, `panel ended (${theme})`)
  }
  await h.close()

  h = await launchAi({}, { CADAI_AI_BIN: '/nonexistent/ai-program' })
  await openPanel(h.page)
  await expect(h.page.getByTestId('ai-missing')).toBeVisible()
  for (const theme of THEMES) {
    await setTheme(h.page, theme)
    await h.page.waitForTimeout(450)
    await expectNoViolations(h.page, `panel not found (${theme})`)
  }
})

test('(o) small window 1100x700: the panel, the guide and the app fit together; nothing overflows', async () => {
  h = await launchAi({ agentAt: 'analysis' }, { CADAI_GUIDE: 'on' })
  const { page } = h
  await resize(h, 1100, 700)
  await expect(page.getByTestId('guide')).toBeVisible()
  await openPanel(page)
  const check = async (label: string): Promise<void> => {
    expect(await layoutOverflow(page), label).toEqual([])
    const sizes = await page.evaluate(() => {
      const r = (sel: string) => document.querySelector(sel)!.getBoundingClientRect()
      return {
        viewport: r('.viewport').height,
        line: r('[data-region="line"]').height,
        side: r('[data-region="side"]').height,
        panelBottom: r('[data-region="ai"]').bottom,
        win: window.innerHeight,
        term: document.querySelector('.ai-term')?.getBoundingClientRect().height ?? null
      }
    })
    expect(sizes.viewport, `${label}: 3D area`).toBeGreaterThanOrEqual(150)
    expect(sizes.line, `${label}: line`).toBeGreaterThan(120)
    expect(sizes.side, `${label}: side`).toBeGreaterThan(120)
    expect(sizes.panelBottom, `${label}: inside the window`).toBeLessThanOrEqual(sizes.win + 1)
    if (sizes.term !== null) expect(sizes.term, `${label}: terminal`).toBeGreaterThan(60)
  }
  await check('start view, guide open')
  await page.getByTestId('guide-later').click()
  await check('start view')
  await page.getByTestId('ai-terminal-only').click()
  await expect(terminal(page)).toContainText('FAKE-AI READY')
  await check('running')
  // the grip cannot push the panel beyond what the window allows
  await page.getByTestId('ai-grip').focus()
  for (let i = 0; i < 30; i++) await page.keyboard.press('ArrowUp')
  await check('grip pulled to the top')
  // the terminal followed: the program knows the (new) size
  const size = await page.evaluate(() => {
    const t = document.querySelector('.ai-term')!.getBoundingClientRect()
    return { w: t.width, h: t.height }
  })
  expect(size.w).toBeGreaterThan(300)
  expect(size.h).toBeGreaterThan(60)
})

test('(p) evidence screenshots of the panel: before a session, running, not found, small window; light and dark', async () => {
  mkdirSync(evidenceDir, { recursive: true })
  h = await launchAi({ agentAt: 'analysis' })
  const { page } = h
  await startRunFast(page)
  await expect(page.getByTestId('dock-agent')).toBeVisible()
  await openPanel(page)
  await expect(page.getByTestId('ai-client-claude-code-state')).toContainText('Bulundu')
  await page
    .getByTestId('ai-prompt')
    .fill('60 x 40 mm ölçüsünde, 5 mm kalınlığında bir plaka yap. Plakada 6 mm çaplı iki delik olsun.')
  for (const theme of THEMES) {
    await setTheme(page, theme)
    await page.waitForTimeout(450)
    await shot(page, '24-yapay-zeka-paneli-baslamadan', theme)
  }
  await page.getByTestId('ai-start-btn').click()
  await expect(terminal(page)).toContainText('FAKE-AI READY')
  await page.getByTestId('ai-quick').fill('colors')
  await page.getByTestId('ai-quick-send').click()
  await expect(terminal(page)).toContainText('cadai araçları bağlandı')
  await h.control('/scenario?mcp=1&mcpName=Fake%20AI')
  await expect(page.getByTestId('ai-connection')).toHaveText('Fake AI bağlı')
  for (const theme of THEMES) {
    await setTheme(page, theme)
    await page.waitForTimeout(450)
    await shot(page, '25-yapay-zeka-paneli-calisiyor', theme)
  }
  await resize(h, 1100, 700)
  for (const theme of THEMES) {
    await setTheme(page, theme)
    await page.waitForTimeout(450)
    await shot(page, '27-yapay-zeka-paneli-kucuk-pencere', theme)
  }
  await page.getByTestId('ai-quick').fill('exit 3')
  await page.getByTestId('ai-quick-send').click()
  await expect(page.getByTestId('ai-ended')).toBeVisible()
  for (const theme of THEMES) {
    await setTheme(page, theme)
    await page.waitForTimeout(450)
    await shot(page, '28-yapay-zeka-paneli-beklenmedik-cikis', theme)
  }
  await h.close()

  h = await launchAi({}, { CADAI_AI_BIN: '/nonexistent/ai-program' })
  await openPanel(h.page)
  await expect(h.page.getByTestId('ai-missing')).toBeVisible()
  for (const theme of THEMES) {
    await setTheme(h.page, theme)
    await h.page.waitForTimeout(450)
    await shot(h.page, '26-yapay-zeka-paneli-bulunamadi', theme)
  }
  await h.close()

  // the guide's new step 2, next to the panel
  h = await launchAi({}, { CADAI_GUIDE: 'on' })
  await expect(h.page.getByTestId('guide')).toBeVisible()
  await h.page.getByTestId('guide-step-connect').click()
  await expect(h.page.getByTestId('guide-ai-start')).toBeVisible()
  for (const theme of THEMES) {
    await setTheme(h.page, theme)
    await h.page.waitForTimeout(450)
    await shot(h.page, '29-rehber-adim2-yapay-zekayi-baslat', theme)
  }
  await h.page.getByTestId('guide-step-ask').click()
  await h.page.getByTestId('guide-use-example').click()
  await expect(h.page.getByTestId('ai-prompt')).toBeVisible()
  for (const theme of THEMES) {
    await setTheme(h.page, theme)
    await h.page.waitForTimeout(450)
    await shot(h.page, '30-rehber-adim3-istegini-buraya-yaz', theme)
  }
})

test('(q) the strict style policy stays, yet the terminal shows its colours and bold', async () => {
  h = await launchAi()
  const { page } = h
  await startFake(page)
  await page.getByTestId('ai-quick').fill('colors')
  await page.getByTestId('ai-quick-send').click()
  await expect(terminal(page)).toContainText('cadai araçları bağlandı')
  const csp = await page.evaluate(
    () => document.querySelector('meta[http-equiv="Content-Security-Policy"]')?.getAttribute('content') ?? ''
  )
  expect(csp).not.toContain('unsafe-inline')
  const look = await page.evaluate(() => {
    const rows = document.querySelector('.ai-term .xterm-rows')!
    const spanWith = (text: string): HTMLElement =>
      [...rows.querySelectorAll<HTMLElement>('span')].find((s) => s.textContent?.includes(text))!
    const color = (text: string): string => getComputedStyle(spanWith(text)).color
    const base = getComputedStyle(rows.querySelector('span') ?? rows).color
    return {
      ok: color('✓'),
      warn: color('!'),
      bad: color('✗'),
      boldWeight: getComputedStyle(spanWith('Fake AI')).fontWeight,
      base
    }
  })
  expect(new Set([look.ok, look.warn, look.bad]).size).toBe(3) // three different palette colours
  expect(look.ok).not.toBe(look.base)
  expect(Number(look.boldWeight)).toBeGreaterThanOrEqual(600)
})

test('(r) the line asks the user while the AI terminal is open: the question form works, nothing is typed into the terminal', async () => {
  h = await launchAi({ askAt: 'analysis', stationMs: 200 })
  const { page } = h
  await startFake(page)
  await startRunFast(page)
  await expect(page.getByTestId('question-input')).toBeVisible()
  await page.getByTestId('question-input').fill('3,5')
  await page.getByTestId('question-submit').click()
  await expect(page.getByTestId('run-pill')).toContainText('Tamamlandı')
  // the answer went to the line, not to the program
  expect(h.inputText()).not.toContain('3,5')
  await expect(page.getByTestId('ai-running')).toBeVisible()
})

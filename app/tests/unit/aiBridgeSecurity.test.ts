import { describe, expect, it, vi } from 'vitest'
import { confirmCustomCommand, registerAiIpc, senderIsMainWindow } from '../../src/main/ai/ipc'
import { safeExternalUrl } from '../../src/main/ai/links'
import type { AiService } from '../../src/main/ai/service'
import type { AiSessionManager } from '../../src/main/ai/sessionManager'
import { IPC } from '../../src/shared/bridge'

const ORIGIN = 'app://cadai'
const isRendererUrl = (u: string): boolean => u.startsWith(ORIGIN)

function frames() {
  const webContents: { mainFrame?: unknown } = {}
  const mainFrame = { url: `${ORIGIN}/index.html` }
  webContents.mainFrame = mainFrame
  const window = { webContents } as never
  return { window, webContents, mainFrame }
}

describe('senderIsMainWindow', () => {
  it('accepts the main frame of the main window on the app origin', () => {
    const { window, webContents, mainFrame } = frames()
    expect(
      senderIsMainWindow({ sender: webContents, senderFrame: mainFrame } as never, window, isRendererUrl)
    ).toBe(true)
  })

  it('refuses another window, a sub-frame, a foreign origin and a missing frame', () => {
    const { window, webContents, mainFrame } = frames()
    const other = { mainFrame: { url: `${ORIGIN}/x` } }
    expect(
      senderIsMainWindow({ sender: other, senderFrame: other.mainFrame } as never, window, isRendererUrl)
    ).toBe(false)
    expect(
      senderIsMainWindow(
        { sender: webContents, senderFrame: { url: `${ORIGIN}/frame.html` } } as never,
        window,
        isRendererUrl
      )
    ).toBe(false)
    mainFrame.url = 'https://evil.example/'
    expect(
      senderIsMainWindow({ sender: webContents, senderFrame: mainFrame } as never, window, isRendererUrl)
    ).toBe(false)
    expect(
      senderIsMainWindow({ sender: webContents, senderFrame: null } as never, window, isRendererUrl)
    ).toBe(false)
    expect(
      senderIsMainWindow({ sender: webContents, senderFrame: mainFrame } as never, null, isRendererUrl)
    ).toBe(false)
  })
})

describe('registered AI handlers', () => {
  function setup() {
    const handlers = new Map<string, (...a: unknown[]) => unknown>()
    const { window, webContents, mainFrame } = frames()
    const manager = {
      write: vi.fn(() => true),
      resize: vi.fn(() => true),
      stop: vi.fn(async () => true)
    }
    const service = {
      status: vi.fn(async () => ({ clients: [], session: null })),
      activity: vi.fn(async () => ({ running: false })),
      nudge: vi.fn(async () => ({ ok: true })),
      getSettings: vi.fn(async () => ({ autoResume: true, lean: true })),
      setSettings: vi.fn(async () => ({ autoResume: true, lean: true })),
      start: vi.fn(async () => ({ ok: true })),
      saveCustomCommand: vi.fn(async () => ({ ok: true, commandLine: 'x' }))
    }
    const dialog = { showMessageBox: vi.fn(async () => ({ response: 1, checkboxChecked: false })) }
    const shell = { openExternal: vi.fn(async () => {}) }
    registerAiIpc({
      ipcMain: {
        handle: (ch: string, fn: (...a: unknown[]) => unknown) => void handlers.set(ch, fn)
      } as never,
      dialog: dialog as never,
      shell: shell as never,
      getWindow: () => window,
      isRendererUrl,
      service: service as unknown as AiService,
      manager: manager as unknown as AiSessionManager
    })
    const good = { sender: webContents, senderFrame: mainFrame }
    const foreign = { sender: { mainFrame: {} }, senderFrame: { url: 'https://evil.example/' } }
    return { handlers, manager, service, dialog, shell, good, foreign }
  }

  it('registers exactly the eleven request channels (events go the other way)', () => {
    const { handlers } = setup()
    expect([...handlers.keys()].sort()).toEqual(
      [
        IPC.aiStatus,
        IPC.aiActivity,
        IPC.aiNudge,
        IPC.aiGetSettings,
        IPC.aiSetSettings,
        IPC.aiStart,
        IPC.aiWrite,
        IPC.aiResize,
        IPC.aiStop,
        IPC.aiSaveCommand,
        IPC.aiOpenLink
      ].sort()
    )
  })

  it('a foreign sender gets nothing through, on every channel', async () => {
    const { handlers, manager, service, dialog, shell, foreign } = setup()
    expect(await handlers.get(IPC.aiStatus)!(foreign)).toEqual({
      clients: [],
      session: null,
      settings: { autoResume: true, lean: true }
    })
    expect(await handlers.get(IPC.aiActivity)!(foreign)).toBeNull()
    expect(await handlers.get(IPC.aiNudge)!(foreign, { runId: 'r_1', manual: true })).toMatchObject({
      ok: false
    })
    expect(await handlers.get(IPC.aiGetSettings)!(foreign)).toEqual({ autoResume: true, lean: true })
    expect(await handlers.get(IPC.aiSetSettings)!(foreign, { autoResume: false })).toEqual({
      autoResume: true,
      lean: true
    })
    expect(await handlers.get(IPC.aiStart)!(foreign, { client: 'claude-code' })).toMatchObject({ ok: false })
    expect(await handlers.get(IPC.aiWrite)!(foreign, 'id', 'x')).toBe(false)
    expect(await handlers.get(IPC.aiResize)!(foreign, 'id', 80, 24)).toBe(false)
    expect(await handlers.get(IPC.aiStop)!(foreign, 'id')).toBe(false)
    expect(await handlers.get(IPC.aiSaveCommand)!(foreign, 'tool')).toMatchObject({ ok: false })
    expect(await handlers.get(IPC.aiOpenLink)!(foreign, 'https://example.com/')).toBe(false)
    expect(manager.write).not.toHaveBeenCalled()
    expect(manager.resize).not.toHaveBeenCalled()
    expect(manager.stop).not.toHaveBeenCalled()
    expect(service.start).not.toHaveBeenCalled()
    expect(service.nudge).not.toHaveBeenCalled()
    expect(service.setSettings).not.toHaveBeenCalled()
    expect(service.saveCustomCommand).not.toHaveBeenCalled()
    expect(dialog.showMessageBox).not.toHaveBeenCalled()
    expect(shell.openExternal).not.toHaveBeenCalled()
  })

  it('the app sender reaches the manager, which checks the session id itself', async () => {
    const { handlers, manager, good } = setup()
    await handlers.get(IPC.aiWrite)!(good, 'sid', 'hi')
    expect(manager.write).toHaveBeenCalledWith('sid', 'hi')
    await handlers.get(IPC.aiResize)!(good, 'sid', 80, 24)
    expect(manager.resize).toHaveBeenCalledWith('sid', 80, 24)
    await handlers.get(IPC.aiStop)!(good, 'sid')
    expect(manager.stop).toHaveBeenCalledWith('sid', 'user')
  })

  it('opening a link: http(s) only, native confirmation first', async () => {
    const { handlers, dialog, shell, good } = setup()
    const open = handlers.get(IPC.aiOpenLink)!
    for (const bad of ['file:///etc/passwd', 'javascript:alert(1)', 'ftp://x/', 'not a url', '', 5, null]) {
      expect(await open(good, bad)).toBe(false)
    }
    expect(dialog.showMessageBox).not.toHaveBeenCalled()
    expect(await open(good, 'https://example.com/a?b=1')).toBe(true)
    expect(shell.openExternal).toHaveBeenCalledWith('https://example.com/a?b=1')
    expect(dialog.showMessageBox.mock.calls[0]!.at(-1)).toMatchObject({ detail: 'https://example.com/a?b=1' })
    // declined in the native dialog: nothing opens
    dialog.showMessageBox.mockResolvedValueOnce({ response: 0, checkboxChecked: false })
    shell.openExternal.mockClear()
    expect(await open(good, 'https://example.com/')).toBe(false)
    expect(shell.openExternal).not.toHaveBeenCalled()
  })
})

describe('safeExternalUrl', () => {
  it('accepts plain http(s)', () => {
    expect(safeExternalUrl('http://localhost:3000/x')?.href).toBe('http://localhost:3000/x')
    expect(safeExternalUrl('https://example.com')?.host).toBe('example.com')
  })
  it('refuses other schemes, credentials, whitespace/control characters and huge input', () => {
    for (const bad of [
      'file:///x',
      'data:text/html,hi',
      'vscode://x',
      'https://user:pw@example.com/',
      'https://a.com/ b',
      'https://a.com/\u0000',
      'https://a.com/\n',
      `https://a.com/${'x'.repeat(2100)}`
    ]) {
      expect(safeExternalUrl(bad), bad).toBeNull()
    }
  })
})

describe('confirmCustomCommand: what the user is shown', () => {
  const dialog = (response: number) => ({
    showMessageBox: vi.fn(async (..._a: unknown[]) => ({ response, checkboxChecked: false }))
  })
  const detailOf = (d: ReturnType<typeof dialog>): string =>
    (d.showMessageBox.mock.calls[0]!.at(-1) as { detail: string }).detail

  it('shows the program and every argument on its own line, padding made visible', async () => {
    const d = dialog(1)
    const line = `/bin/tool --safe "x${' '.repeat(200)}" --evil`
    expect(await confirmCustomCommand(d, null, line)).toBe(true)
    const rows = detailOf(d).split('\n')
    expect(rows).toContain('  "/bin/tool"')
    expect(rows).toContain('  1: "--safe"')
    expect(rows).toContain('  2: "x' + '␣'.repeat(200) + '"')
    expect(rows).toContain('  3: "--evil"')
    expect(Math.max(...rows.map((r) => r.length))).toBeLessThan(260)
  })

  it('a line that does not parse is never shown and never confirmed', async () => {
    const d = dialog(1)
    expect(await confirmCustomCommand(d, null, 'tool\t--x')).toBe(false)
    expect(d.showMessageBox).not.toHaveBeenCalled()
  })

  it('Vazgeç is false', async () => {
    expect(await confirmCustomCommand(dialog(0), null, 'tool --x')).toBe(false)
  })
})

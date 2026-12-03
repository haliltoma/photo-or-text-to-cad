// @vitest-environment jsdom
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { AiActivity } from '../../src/shared/aiNudge'
import { DEFAULT_TIMING } from '../../src/shared/aiNudge'
import type { AiSessionInfo, AiStatus } from '../../src/shared/aiSession'
import { AiPanel } from '../../src/renderer/components/AiPanel'
import { NO_AGENT } from '../../src/renderer/state/agentPresence'
import { type AiBridge, useAiSession } from '../../src/renderer/state/useAiSession'

// xterm needs a real layout engine; its own behaviour is covered end to end (e2e/ai.spec.ts).
vi.mock('../../src/renderer/components/AiTerminal', () => ({
  AiTerminal: ({ sessionId, live }: { sessionId: string; live: boolean }) => (
    <div data-testid="ai-terminal" data-session={sessionId} data-live={String(live)} />
  )
}))

const found = (over: Partial<AiStatus['clients'][number]> = {}): AiStatus['clients'][number] => ({
  id: 'claude-code',
  name: 'Programı',
  available: true,
  detail: '1.2.3',
  path: '/bin/x',
  warnings: [],
  installSourceId: null,
  ...over
})
const custom = (over: Partial<AiStatus['clients'][number]> = {}): AiStatus['clients'][number] => ({
  id: 'custom',
  name: 'Özel komut',
  available: false,
  detail: null,
  path: null,
  warnings: [],
  installSourceId: null,
  ...over
})
const session = (over: Partial<AiSessionInfo> = {}): AiSessionInfo => ({
  id: 'sid-1',
  client: 'claude-code',
  clientName: 'Programı',
  state: 'running',
  startedAt: 1,
  cols: 100,
  rows: 30,
  exitCode: null,
  signal: null,
  endReason: null,
  replay: '',
  replayEnd: 0,
  warnings: [],
  ...over
})

function makeBridge(partial: Omit<AiStatus, 'settings'>) {
  const status: AiStatus = { ...partial, settings: { autoResume: true, lean: true } }
  let onExit: (e: never) => void = () => {}
  const bridge = {
    aiStatus: vi.fn(async () => status),
    aiStart: vi.fn(async () => ({ ok: true as const, session: session() })),
    aiWrite: vi.fn(async () => true),
    aiResize: vi.fn(async () => true),
    aiStop: vi.fn(async () => true),
    onAiData: vi.fn(() => () => {}),
    onAiExit: vi.fn((cb: (e: never) => void) => {
      onExit = cb
      return () => {}
    }),
    aiSaveCustomCommand: vi.fn(async () => ({ ok: true as const, commandLine: 'x' })),
    aiOpenLink: vi.fn(async () => true),
    copyText: vi.fn(async () => true),
    openSource: vi.fn(async () => ({ ok: true }))
  }
  return { bridge: bridge as typeof bridge & AiBridge, exit: (e: unknown) => onExit(e as never) }
}

function Harness({
  bridge,
  agent = NO_AGENT,
  initialDraft = '',
  resume = null,
  activity = null
}: {
  activity?: AiActivity | null
  bridge: ReturnType<typeof makeBridge>['bridge']
  agent?: typeof NO_AGENT
  initialDraft?: string
  resume?: { runId: string; projectId: string; inputs?: number } | null
}) {
  const api = useAiSession(bridge)
  const [draft, setDraft] = useState(initialDraft)
  return (
    <AiPanel
      api={api}
      open
      height={300}
      maxHeight={500}
      onHeight={() => {}}
      onClose={() => {}}
      agent={agent}
      bridge={bridge}
      draft={draft}
      onDraft={setDraft}
      focus={{ target: null, seq: 0 }}
      onEscape={() => {}}
      resume={resume}
      activity={activity}
    />
  )
}

afterEach(() => vi.restoreAllMocks())

const act = (over: Partial<AiActivity> = {}): AiActivity => ({
  running: true,
  sessionId: 'sid-1',
  state: 'idle',
  quietMs: 6000,
  typedMsAgo: null,
  ageMs: 60_000,
  nudges: 0,
  dialog: null,
  autoMode: false,
  settings: { autoResume: true, lean: true },
  timing: DEFAULT_TIMING,
  ...over
})

describe('AiPanel: a question on the terminal and the "no questions asked" note', () => {
  const live = () => makeBridge({ clients: [found(), custom()], session: session() })

  it('a question is announced prominently, says the app writes nothing, and names the trust question', async () => {
    const { bridge } = live()
    render(<Harness bridge={bridge} activity={act({ state: 'dialog', dialog: 'question' })} />)
    const box = await screen.findByTestId('ai-asking')
    expect(box).toHaveAttribute('role', 'alert')
    expect(box).toHaveTextContent('Yapay zekâ senden bir onay bekliyor: terminale bak')
    expect(box).toHaveTextContent('Uygulama bu soruya hiçbir şey yazmaz')
    expect(screen.queryByTestId('ai-asking-trust')).toBeNull()
  })

  it('the trust question is explained in its own words', async () => {
    const { bridge } = live()
    render(<Harness bridge={bridge} activity={act({ state: 'dialog', dialog: 'trust' })} />)
    expect(await screen.findByTestId('ai-asking-trust')).toHaveTextContent(
      'Programı bu klasöre güvenip güvenmediğini soruyor (uygulamanın kendi çalışma klasörü).'
    )
  })

  it('no notice when idle or busy; the auto-mode note is calm information and stays', async () => {
    const { bridge } = live()
    const { rerender } = render(<Harness bridge={bridge} activity={act()} />)
    await screen.findByTestId('ai-terminal')
    expect(screen.queryByTestId('ai-asking')).toBeNull()
    expect(screen.queryByTestId('ai-automode')).toBeNull()
    rerender(<Harness bridge={bridge} activity={act({ autoMode: true, state: 'busy' })} />)
    expect(await screen.findByTestId('ai-automode')).toHaveTextContent('Programı onay sormadan çalışıyor.')
    expect(screen.getByTestId('ai-automode')).not.toHaveAttribute('role', 'alert')
  })
})

describe('AiPanel with an open run', () => {
  const RESUME = { runId: 'r_c9d02b1d84b9b6641ee99509', projectId: 'p_ec6922a349ba436c1621ee0d', inputs: 5 }

  it('a typed message goes out with the run to continue (ids and a count only; the text is added in the main process)', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: null })
    render(<Harness bridge={bridge} initialDraft="Kalınlık 3 mm" resume={RESUME} />)
    await screen.findByText(/Bulundu/)
    await user.click(screen.getByTestId('ai-start-btn'))
    expect(bridge.aiStart).toHaveBeenCalledWith({
      client: 'claude-code',
      initialPrompt: 'Kalınlık 3 mm',
      resume: RESUME
    })
  })

  it('"yalnızca terminali aç" sends no message, so no context either', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: null })
    render(<Harness bridge={bridge} initialDraft="x" resume={RESUME} />)
    await screen.findByText(/Bulundu/)
    await user.click(screen.getByTestId('ai-terminal-only'))
    expect(bridge.aiStart).toHaveBeenCalledWith({ client: 'claude-code' })
  })

  it('zero inputs are not announced', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: null })
    render(<Harness bridge={bridge} initialDraft="x" resume={{ ...RESUME, inputs: 0 }} />)
    await screen.findByText(/Bulundu/)
    await user.click(screen.getByTestId('ai-start-btn'))
    const call = (bridge.aiStart.mock.calls[0] as unknown[])[0] as { resume: Record<string, unknown> }
    expect(call.resume).not.toHaveProperty('inputs')
  })
})

describe('AiPanel before a session', () => {
  it('asks "Ne yapmak istiyorsun?" and starts with the typed message', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: null })
    render(<Harness bridge={bridge} />)
    expect(await screen.findByText('Ne yapmak istiyorsun?')).toBeInTheDocument()
    expect(await screen.findByTestId('ai-client-claude-code-state')).toHaveTextContent('Bulundu, sürüm 1.2.3')
    await user.type(screen.getByTestId('ai-prompt'), 'Bir plaka yap')
    await user.click(screen.getByTestId('ai-start-btn'))
    expect(bridge.aiStart).toHaveBeenCalledWith({ client: 'claude-code', initialPrompt: 'Bir plaka yap' })
    expect(await screen.findByTestId('ai-terminal')).toHaveAttribute('data-session', 'sid-1')
  })

  it('"yalnızca terminali aç" starts without a message, even with text in the box', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: null })
    render(<Harness bridge={bridge} initialDraft="yazılmış ama gönderilmez" />)
    await user.click(await screen.findByTestId('ai-terminal-only'))
    expect(bridge.aiStart).toHaveBeenCalledWith({ client: 'claude-code' })
  })

  it('Ctrl+Enter in the box starts; a prefilled example is simply in the box', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: null })
    render(<Harness bridge={bridge} initialDraft="örnek istek" />)
    const box = await screen.findByTestId('ai-prompt')
    expect(box).toHaveValue('örnek istek')
    await waitFor(() => expect(screen.getByTestId('ai-start-btn')).toBeEnabled())
    await user.click(box)
    await user.keyboard('{Control>}{Enter}{/Control}')
    expect(bridge.aiStart).toHaveBeenCalledWith({ client: 'claude-code', initialPrompt: 'örnek istek' })
  })

  it('a missing program: clear state, install link by source id, nothing to start', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({
      clients: [
        found({ available: false, detail: null, path: null, installSourceId: 'claude-code-setup' }),
        custom()
      ],
      session: null
    })
    render(<Harness bridge={bridge} />)
    expect(await screen.findByTestId('ai-missing')).toHaveTextContent('Programı bu bilgisayarda bulunamadı.')
    expect(screen.getByTestId('ai-start-btn')).toBeDisabled()
    expect(screen.getByTestId('ai-terminal-only')).toBeDisabled()
    await user.click(screen.getByTestId('ai-install'))
    expect(bridge.openSource).toHaveBeenCalledWith('claude-code-setup')
  })

  it('shows honest warnings about flags the installed version lacks', async () => {
    const { bridge } = makeBridge({
      clients: [found({ warnings: ['Bu sürüm --allowedTools bayrağını tanımıyor'] }), custom()],
      session: null
    })
    render(<Harness bridge={bridge} />)
    expect(await screen.findByTestId('ai-client-warnings')).toHaveTextContent('--allowedTools')
  })

  it('a refused start shows the message from the main process, in an alert', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: null })
    bridge.aiStart.mockResolvedValueOnce({
      ok: false,
      code: 'failed',
      message: 'Oturum başlatılamadı: x'
    } as never)
    render(<Harness bridge={bridge} />)
    await user.click(await screen.findByTestId('ai-terminal-only'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Oturum başlatılamadı: x')
    expect(screen.queryByTestId('ai-terminal')).not.toBeInTheDocument()
  })

  it("the custom command: saving goes through the bridge (the native dialog is the main process's job)", async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: null })
    bridge.aiSaveCustomCommand.mockResolvedValueOnce({
      ok: false,
      cancelled: true,
      message: 'Vazgeçildi.'
    } as never)
    render(<Harness bridge={bridge} />)
    await user.click((await screen.findByTestId('ai-client-custom')).querySelector('input')!)
    await user.type(screen.getByTestId('ai-custom-input'), 'tool --x {{mcp_config}')
    await user.click(screen.getByTestId('ai-custom-save'))
    expect(bridge.aiSaveCustomCommand).toHaveBeenCalledWith('tool --x {mcp_config}')
    expect(await screen.findByTestId('ai-custom-note')).toHaveTextContent('Vazgeçildi. Komut kaydedilmedi.')
  })
})

describe('AiPanel with a session', () => {
  it('running: status, the program\'s name, "bağlanıyor" until the client attaches, then its own name', async () => {
    const { bridge } = makeBridge({ clients: [found(), custom()], session: session() })
    const view = render(<Harness bridge={bridge} />)
    expect(await screen.findByTestId('ai-running')).toBeInTheDocument()
    expect(screen.getByTestId('ai-bar')).toHaveTextContent('Oturum: Programı')
    expect(screen.getByTestId('ai-connection')).toHaveTextContent('Hatta bağlanıyor…')
    view.rerender(<Harness bridge={bridge} agent={{ connected: true, name: 'Programı', lastSeenAt: null }} />)
    expect(screen.getByTestId('ai-connection')).toHaveTextContent('Programı bağlı')
    expect(screen.getByTestId('ai-connection')).toHaveAttribute('data-connected', 'true')
  })

  it('quick input writes text, then Enter as its own write', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: session() })
    render(<Harness bridge={bridge} />)
    const input = await screen.findByTestId('ai-quick')
    await user.type(input, 'merhaba{Enter}')
    await waitFor(() => expect(bridge.aiWrite).toHaveBeenCalledWith('sid-1', 'merhaba'))
    await waitFor(() => expect(bridge.aiWrite).toHaveBeenCalledWith('sid-1', '\r'), { timeout: 2000 })
    expect(input).toHaveValue('')
  })

  it('the escape route out of the terminal is written on screen', async () => {
    const { bridge } = makeBridge({ clients: [found(), custom()], session: session() })
    render(<Harness bridge={bridge} />)
    expect(await screen.findByTestId('ai-escape-hint')).toHaveTextContent('F6')
    expect(screen.getByTestId('ai-escape-hint')).toHaveTextContent('Ctrl+Shift+Esc')
  })

  it('an unexpected exit: status with the code, input disabled, restart starts a new session', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: session() })
    render(<Harness bridge={bridge} />)
    await screen.findByTestId('ai-running')
    const { exit } = makeBridgeExit(bridge)
    exit({ sessionId: 'sid-1', exitCode: 3, signal: null, reason: 'crash' })
    expect(await screen.findByTestId('ai-ended')).toHaveTextContent('Beklenmedik şekilde kapandı (kod 3).')
    expect(screen.getByTestId('ai-quick')).toBeDisabled()
    expect(screen.getByTestId('ai-terminal')).toHaveAttribute('data-live', 'false')
    await user.click(screen.getByTestId('ai-restart'))
    expect(bridge.aiStart).toHaveBeenCalledWith({ client: 'claude-code' })
  })

  it('stop asks the main process for the live session id', async () => {
    const user = userEvent.setup()
    const { bridge } = makeBridge({ clients: [found(), custom()], session: session() })
    render(<Harness bridge={bridge} />)
    await user.click(await screen.findByTestId('ai-stop'))
    expect(bridge.aiStop).toHaveBeenCalledWith('sid-1')
  })

  it('names nothing but what the main process and the daemon say (no product name in the panel code)', async () => {
    const { bridge } = makeBridge({
      clients: [found({ name: 'Başka Program' }), custom()],
      session: session({ clientName: 'Başka Program' })
    })
    render(<Harness bridge={bridge} />)
    await screen.findByTestId('ai-running')
    expect(screen.getByTestId('ai-panel').textContent).not.toMatch(/claude/i)
  })
})

/** The exit callback the hook registered with the bridge. */
function makeBridgeExit(bridge: ReturnType<typeof makeBridge>['bridge']) {
  const cb = bridge.onAiExit.mock.calls.at(-1)![0] as (e: unknown) => void
  return { exit: (e: unknown) => cb(e) }
}

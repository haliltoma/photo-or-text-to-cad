// @vitest-environment jsdom
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { McpLaunch } from '../../src/shared/aiClients'
import { AgentConnections, type ConnectionsBridge } from '../../src/renderer/components/AgentConnections'
import { Statusbar } from '../../src/renderer/components/Statusbar'
import { initialConnection } from '../../src/renderer/state/connection'
import { type AgentPresence, NO_AGENT } from '../../src/renderer/state/agentPresence'

const CORE = '/opt/cadai-maker/core'
const LAUNCH: McpLaunch = {
  coreDir: CORE,
  command: 'uv',
  args: ['run', '--directory', CORE, 'python', '-m', 'cadai_core.mcp'],
  coreFound: true,
  dataDir: null,
  platform: 'posix'
}

function bridgeWith(
  over: Partial<ConnectionsBridge> = {},
  launch: McpLaunch = LAUNCH
): ConnectionsBridge & {
  copyText: ReturnType<typeof vi.fn>
  openSource: ReturnType<typeof vi.fn>
} {
  return {
    getMcpLaunch: vi.fn(async () => launch),
    copyText: vi.fn(async () => true),
    openSource: vi.fn(async () => ({ ok: true })),
    ...over
  } as never
}

async function mount(bridge: ConnectionsBridge, presence: AgentPresence = NO_AGENT) {
  const view = render(<AgentConnections presence={presence} bridge={bridge} />)
  await screen.findByTestId('client-guide')
  return view
}

beforeEach(() => {
  vi.useRealTimers()
})
afterEach(() => vi.useRealTimers())

describe('status', () => {
  it('nobody attached: neutral wording, nothing seen yet, and a waiting hint', async () => {
    await mount(bridgeWith())
    const status = screen.getByTestId('agent-status')
    expect(status).toHaveAttribute('data-state', 'absent')
    expect(screen.getByTestId('agent-status-title')).toHaveTextContent('Bağlı yapay zekâ yok')
    expect(screen.getByTestId('agent-status-detail')).toHaveTextContent('Henüz hiçbir istemci bağlanmadı.')
    expect(screen.getByTestId('agent-waiting')).toHaveTextContent('Bağlantı bekleniyor…')
  })

  it('attached without a name: "Yapay zekâ bağlı (MCP)"; with a name: that name', async () => {
    const bridge = bridgeWith()
    const { rerender } = await mount(bridge, {
      connected: true,
      name: null,
      lastSeenAt: new Date().toISOString()
    })
    expect(screen.getByTestId('agent-status')).toHaveAttribute('data-state', 'connected')
    expect(screen.getByTestId('agent-status-title')).toHaveTextContent('Yapay zekâ bağlı (MCP)')
    expect(screen.queryByTestId('agent-waiting')).toBeNull()
    rerender(
      <AgentConnections
        presence={{ connected: true, name: 'Codex', lastSeenAt: new Date().toISOString() }}
        bridge={bridge}
      />
    )
    expect(screen.getByTestId('agent-status-title')).toHaveTextContent('Codex bağlı')
  })

  it('flips on its own when the client connects (the poll changes the presence), and back', async () => {
    const bridge = bridgeWith()
    const { rerender } = await mount(bridge)
    expect(screen.getByTestId('agent-waiting')).toBeInTheDocument()
    rerender(
      <AgentConnections
        presence={{ connected: true, name: null, lastSeenAt: new Date().toISOString() }}
        bridge={bridge}
      />
    )
    expect(screen.getByTestId('agent-status')).toHaveAttribute('data-state', 'connected')
    rerender(
      <AgentConnections
        presence={{
          connected: false,
          name: null,
          lastSeenAt: new Date(Date.now() - 4 * 60_000).toISOString()
        }}
        bridge={bridge}
      />
    )
    expect(screen.getByTestId('agent-status')).toHaveAttribute('data-state', 'absent')
    expect(screen.getByTestId('agent-status-detail')).toHaveTextContent('Son görülme: 4 dk önce')
    expect(screen.getByTestId('agent-waiting')).toBeInTheDocument()
  })

  it('only the headline is a live region: the ticking age is not announced', async () => {
    await mount(bridgeWith(), { connected: true, name: null, lastSeenAt: new Date().toISOString() })
    expect(screen.getByTestId('agent-status-title')).toHaveAttribute('role', 'status')
    expect(screen.getByTestId('agent-status-detail').closest('[role="status"]')).toBeNull()
  })

  it('the age keeps counting', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval', 'setTimeout', 'clearTimeout'] })
    const seen = new Date(Date.now()).toISOString()
    render(
      <AgentConnections presence={{ connected: true, name: null, lastSeenAt: seen }} bridge={bridgeWith()} />
    )
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(screen.getByTestId('agent-status-detail')).toHaveTextContent('Son sinyal: az önce')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000)
    })
    expect(screen.getByTestId('agent-status-detail')).toHaveTextContent('Son sinyal: 30 sn önce')
  })
})

describe('client picker and blocks', () => {
  it('lists every client as radios; Claude Code is first and its block has the real core path', async () => {
    await mount(bridgeWith())
    const radios = within(screen.getByTestId('client-picker')).getAllByRole('radio')
    expect(radios.map((r) => r.closest('label')!.textContent)).toEqual([
      'Claude Code',
      'Claude Desktop',
      'Codex CLI',
      'Gemini CLI',
      'VS Code',
      'Zed',
      'Cline',
      'Diğer / genel'
    ])
    expect(radios[0]).toBeChecked()
    expect(screen.getByTestId('client-name')).toHaveTextContent('Claude Code')
    expect(screen.getByTestId('code-command')).toHaveTextContent(
      `claude mcp add --transport stdio --scope user cadai -- uv run --directory ${CORE} python -m cadai_core.mcp`
    )
    const steps = within(screen.getByTestId('client-steps')).getAllByRole('listitem')
    expect(steps.length).toBeGreaterThanOrEqual(2)
    expect(steps.length).toBeLessThanOrEqual(4)
  })

  it('choosing another client swaps the steps and the block', async () => {
    const user = userEvent.setup()
    await mount(bridgeWith())
    await user.click(screen.getByTestId('client-codex'))
    expect(screen.getByTestId('client-name')).toHaveTextContent('Codex CLI')
    expect(screen.getByTestId('code-command')).toHaveTextContent(
      `codex mcp add cadai -- uv run --directory ${CORE} python -m cadai_core.mcp`
    )
    await user.click(screen.getByTestId('client-vscode'))
    expect(screen.getByTestId('code-mcp-json')).toHaveTextContent('"servers"')
  })

  it('the picker works with the keyboard (arrow keys move the choice)', async () => {
    const user = userEvent.setup()
    await mount(bridgeWith())
    screen.getByTestId('client-claude-code').focus()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByTestId('client-name')).toHaveTextContent('Claude Desktop')
  })

  it('names the data directory in a sentence, and shows the one in use', async () => {
    const withData: McpLaunch = {
      ...LAUNCH,
      dataDir: '/var/cadai data',
      args: [...LAUNCH.args, '--data-dir', '/var/cadai data']
    }
    await mount(bridgeWith({}, withData))
    expect(screen.getByTestId('same-core')).toHaveTextContent(/aynı olmalı.*başka bir çekirdeğe/)
    expect(screen.getByTestId('data-dir')).toHaveTextContent('Veri klasörü: /var/cadai data')
    expect(screen.getByTestId('code-command')).toHaveTextContent("--data-dir '/var/cadai data'")
  })

  it('without CADAI_DATA_DIR there is no --data-dir and the default is said so', async () => {
    await mount(bridgeWith())
    expect(screen.getByTestId('code-command')).not.toHaveTextContent('--data-dir')
    expect(screen.getByTestId('data-dir')).toHaveTextContent('varsayılan')
  })

  it('warns when the core directory is not there, and keeps the command visible', async () => {
    await mount(bridgeWith({}, { ...LAUNCH, coreFound: false }))
    expect(screen.getByTestId('core-missing')).toHaveTextContent(CORE)
    expect(screen.getByTestId('code-command')).toBeInTheDocument()
  })

  it('a failing launch lookup says so and can be retried', async () => {
    const getMcpLaunch = vi.fn().mockRejectedValueOnce(new Error('x')).mockResolvedValue(LAUNCH)
    const user = userEvent.setup()
    render(<AgentConnections presence={NO_AGENT} bridge={bridgeWith({ getMcpLaunch })} />)
    expect(await screen.findByTestId('launch-error')).toHaveTextContent('okunamadı')
    await user.click(screen.getByRole('button', { name: 'Yeniden dene' }))
    expect(await screen.findByTestId('client-guide')).toBeInTheDocument()
  })
})

describe('copy', () => {
  it('copies exactly the shown block, then confirms in the button and in a status line', async () => {
    const user = userEvent.setup()
    const bridge = bridgeWith()
    await mount(bridge)
    const shown = screen.getByTestId('code-command').textContent
    await user.click(screen.getByTestId('copy-command'))
    expect(bridge.copyText).toHaveBeenCalledWith(shown)
    await waitFor(() => expect(screen.getByTestId('copy-command')).toHaveTextContent('Kopyalandı'))
    expect(screen.getByTestId('copy-command')).toHaveAccessibleName('Kopyalandı: Terminal komutu')
    expect(screen.getByTestId('copy-status')).toHaveTextContent('Kopyalandı: Terminal komutu')
    expect(screen.getByTestId('copy-status')).toHaveAttribute('role', 'status')
  })

  it('works from the keyboard alone (Tab to the button, Enter)', async () => {
    const user = userEvent.setup()
    const bridge = bridgeWith()
    await mount(bridge)
    const button = screen.getByTestId('copy-command')
    button.focus()
    await user.keyboard('{Enter}')
    expect(bridge.copyText).toHaveBeenCalledOnce()
    await user.keyboard(' ')
    expect(bridge.copyText).toHaveBeenCalledTimes(2)
  })

  it('the confirmation fades by itself', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval', 'setTimeout', 'clearTimeout'] })
    render(<AgentConnections presence={NO_AGENT} bridge={bridgeWith()} />)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    await act(async () => {
      screen.getByTestId('copy-command').click()
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(screen.getByTestId('copy-status')).toHaveTextContent('Kopyalandı')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000)
    })
    expect(screen.getByTestId('copy-status')).toBeEmptyDOMElement()
    expect(screen.getByTestId('copy-command')).toHaveTextContent('Kopyala')
  })

  it('says so when the clipboard refuses, and does not claim success', async () => {
    const user = userEvent.setup()
    await mount(bridgeWith({ copyText: vi.fn(async () => false) }))
    await user.click(screen.getByTestId('copy-command'))
    await waitFor(() => expect(screen.getByTestId('copy-status')).toHaveTextContent('Kopyalanamadı'))
    expect(screen.getByTestId('copy-command')).not.toHaveTextContent('Kopyalandı')
  })

  it('has no automatic "add" button: only copy buttons exist', async () => {
    await mount(bridgeWith())
    const names = screen
      .getAllByRole('button')
      .map((b) => b.getAttribute('aria-label') ?? b.textContent ?? '')
    expect(names.filter((n) => /ekle|kur\b|yükle|install|add/i.test(n))).toEqual([])
  })
})

describe('sources and notes', () => {
  it('the source button shows host and verification date and asks the main process to open it by id', async () => {
    const user = userEvent.setup()
    const bridge = bridgeWith()
    await mount(bridge)
    const button = screen.getByTestId('source-claude-code')
    expect(button).toHaveTextContent('code.claude.com')
    expect(button).toHaveTextContent('2 Aralık 2026')
    await user.click(button)
    expect(bridge.openSource).toHaveBeenCalledWith('claude-code')
  })

  it('says plainly that a different model behind Claude Code does not change the MCP set-up', async () => {
    const user = userEvent.setup()
    const bridge = bridgeWith()
    await mount(bridge)
    const note = screen.getByTestId('alt-model-note')
    expect(note).toHaveTextContent('GLM')
    expect(note).toHaveTextContent('MCP yapılandırması değişmez')
    await user.click(within(note).getByTestId('alt-source-alt-model'))
    expect(bridge.openSource).toHaveBeenCalledWith('alt-model')
  })

  it('the model note is honest about vision and about what was measured', async () => {
    await mount(bridgeWith())
    expect(screen.getByTestId('capability-note')).toHaveTextContent('Tasarım özeti')
    expect(screen.getByTestId('capability-note')).toHaveTextContent('Python')
    expect(screen.getByTestId('capability-vision')).toHaveTextContent(
      /görsel anlayışı olmayan.*"görünmüyor".*karar size kalır/i
    )
    expect(screen.getByTestId('capability-measured')).toHaveTextContent(
      'Hattın ölçümleri Claude Sonnet ile yapıldı. Başka modellerle başarı ölçülmedi'
    )
  })

  it('states what it will not do, and lists the client it could not verify', async () => {
    await mount(bridgeWith())
    const text = screen.getByTestId('agent-connections').textContent ?? ''
    expect(text).toContain('hiçbir istemci ayarını değiştirmez')
    expect(text).toContain('Cursor')
    expect(text).toContain('doğrulanamadığı için yönerge yazılmadı')
  })
})

describe('status bar badge', () => {
  it('is neutral by default, and uses the client name when the daemon gives one', () => {
    const { rerender } = render(
      <Statusbar
        connection={initialConnection}
        run={null}
        agent={{ connected: true, name: null, lastSeenAt: null }}
      />
    )
    expect(screen.getByTestId('mcp-badge')).toHaveTextContent('Yapay zekâ bağlı (MCP)')
    rerender(
      <Statusbar
        connection={initialConnection}
        run={null}
        agent={{ connected: true, name: 'Codex', lastSeenAt: null }}
      />
    )
    expect(screen.getByTestId('mcp-badge')).toHaveTextContent('Codex bağlı')
    rerender(<Statusbar connection={initialConnection} run={null} agent={NO_AGENT} />)
    expect(screen.queryByTestId('mcp-badge')).toBeNull()
  })
})

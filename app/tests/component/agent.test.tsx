// @vitest-environment jsdom
import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Announcer } from '../../src/renderer/components/Announcer'
import { Dock } from '../../src/renderer/components/Dock'
import { DockAgent } from '../../src/renderer/components/DockAgent'
import { LinePanel } from '../../src/renderer/components/LinePanel'
import { ReportPanel } from '../../src/renderer/components/ReportPanel'
import { Topbar } from '../../src/renderer/components/Topbar'
import { initialRunState, runReducer, type RunState } from '../../src/renderer/state/runState'
import { blocking } from '../../src/renderer/state/selectors'
import { agentRun, at, ev, resetSeq } from '../helpers'

const WORK = [
  { id: 'brief', kind: 'design_brief' as const, instructions: 'Submit {"part":"bracket"} via line.submit.' },
  { id: 'verdict', kind: 'visual_verdict' as const, instructions: 'Look at the renders.' }
]

function waiting(work = WORK, finishedAt = at(0)): RunState {
  resetSeq()
  let s = initialRunState('r1')
  for (const event of [
    ev('station_started', { station: 'analysis', attempt: 1, payload: { revision: 2 }, at: at(0) }),
    ev('station_finished', {
      station: 'analysis',
      attempt: 1,
      payload: { status: 'waiting_agent', revision: 3 },
      at: finishedAt
    }),
    ev('run_status', { payload: { status: 'waiting_agent', revision: 3 } })
  ])
    s = runReducer(s, { type: 'event', event })
  return runReducer(s, { type: 'detail', run: agentRun('analysis', work, 3) })
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval', 'setTimeout', 'clearTimeout'] })
})
afterEach(() => vi.useRealTimers())

const noop = () => {}
function renderAgent(
  over: {
    connected?: boolean
    name?: string
    onConnect?: () => void
    onStartAi?: () => void
    aiRunning?: boolean
    run?: RunState
    since?: string | null
  } = {}
) {
  const run = over.run ?? waiting()
  render(
    <DockAgent
      station="analysis"
      blocking={blocking(run)}
      since={over.since === undefined ? at(0) : over.since}
      agentConnected={over.connected ?? false}
      agentName={over.name ?? null}
      aiRunning={over.aiRunning ?? false}
      onStartAi={over.onStartAi ?? noop}
      enabled
      onConnectAgent={over.onConnect ?? noop}
      onCancel={noop}
    />
  )
}

describe('DockAgent (waiting for the AI)', () => {
  it('names the station and what the AI is asked for, in Turkish', () => {
    renderAgent()
    expect(screen.getByTestId('agent-title')).toHaveTextContent(
      'Yapay zekâ bekleniyor: Tasarım özeti, Görsel değerlendirme'
    )
    expect(screen.getByTestId('dock-agent')).toHaveTextContent('2 · Analiz')
    const list = screen.getByTestId('agent-work')
    expect(within(list).getByText('Tasarım özeti')).toBeInTheDocument()
    expect(within(list).getByText('Görsel değerlendirme')).toBeInTheDocument()
  })

  it('is calm: not an alert, no stop band, no retry/accept decisions', () => {
    renderAgent()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByTestId('retry')).toBeNull()
    expect(screen.queryByTestId('accept')).toBeNull()
    expect(document.querySelector('.stopbar')).toBeNull()
    expect(screen.getByRole('button', { name: 'Hattı durdur' })).toBeEnabled()
  })

  it('counts the wait live, from when the station began waiting', () => {
    vi.setSystemTime(new Date(at(0)).getTime() + 5_000)
    renderAgent()
    expect(screen.getByTestId('agent-elapsed')).toHaveTextContent('00:05')
    act(() => void vi.advanceTimersByTime(3_000))
    expect(screen.getByTestId('agent-elapsed')).toHaveTextContent('00:08')
    act(() => void vi.advanceTimersByTime(125_000))
    expect(screen.getByTestId('agent-elapsed')).toHaveTextContent('02:13')
  })

  it('shows a dash instead of a counter when the start is unknown', () => {
    renderAgent({ since: null })
    expect(screen.getByTestId('agent-elapsed')).toHaveTextContent('—')
  })

  it('with an AI client attached: calm "Yapay zekâ çalışıyor…" with a progress bar, no instructions to the user', () => {
    renderAgent({ connected: true })
    expect(screen.getByTestId('dock-agent')).toHaveAttribute('data-agent', 'connected')
    expect(screen.getByTestId('agent-connected')).toHaveTextContent('Yapay zekâ çalışıyor…')
    expect(screen.queryByTestId('agent-absent')).toBeNull()
    expect(document.querySelector('.agent-prog')).not.toBeNull()
    expect(screen.queryByTestId('agent-mcp-help')).toBeNull()
  })

  it('without an AI client: the main action starts the AI inside the app; the old way is a quiet "Gelişmiş" link', async () => {
    const onConnect = vi.fn()
    const onStartAi = vi.fn()
    renderAgent({ connected: false, onConnect, onStartAi })
    expect(screen.getByTestId('dock-agent')).toHaveAttribute('data-agent', 'absent')
    expect(screen.getByTestId('agent-absent')).toHaveTextContent(
      'Bu adımı yapay zekâ tamamlar. Yapay zekâ çalışmıyor.'
    )
    expect(screen.getByTestId('agent-ai-start')).toHaveTextContent('Yapay zekâyı başlat')
    expect(screen.getByTestId('agent-ai-start')).toHaveClass('btn-primary')
    vi.useRealTimers()
    await userEvent.setup().click(screen.getByTestId('agent-ai-start'))
    expect(onStartAi).toHaveBeenCalledOnce()
    expect(document.querySelector('.agent-prog')).toBeNull()
    expect(screen.queryByTestId('agent-mcp-help')).toBeNull()
    expect(screen.getByTestId('agent-absent')).not.toHaveTextContent(/claude|mcp add/i)
    expect(screen.getByTestId('agent-connect')).toHaveTextContent('Gelişmiş: başka bir programdan bağlan')
    await userEvent.setup().click(screen.getByTestId('agent-connect'))
    expect(onConnect).toHaveBeenCalledOnce()
  })

  it('while the in-app session runs but has not attached yet: "Yapay zekâ çalışıyor" instead of a start button', async () => {
    const onStartAi = vi.fn()
    renderAgent({ connected: false, aiRunning: true, onStartAi })
    expect(screen.getByTestId('agent-ai-running')).toHaveTextContent('Yapay zekâ çalışıyor.')
    expect(screen.queryByTestId('agent-ai-start')).toBeNull()
    expect(screen.queryByTestId('agent-absent')).toBeNull()
    vi.useRealTimers()
    await userEvent.setup().click(screen.getByTestId('agent-ai-show'))
    expect(onStartAi).toHaveBeenCalledOnce()
  })

  it('once the client attaches, "bağlı" wins over everything', () => {
    renderAgent({ connected: true, aiRunning: true })
    expect(screen.getByTestId('agent-connected')).toBeInTheDocument()
    expect(screen.queryByTestId('agent-ai-running')).toBeNull()
  })

  it('names the connected client when the daemon reports its name, else stays neutral', () => {
    renderAgent({ connected: true, name: 'Codex' })
    expect(screen.getByTestId('agent-connected')).toHaveTextContent('Codex çalışıyor…')
  })

  it('hides the raw instructions until "Ayrıntı" is opened', async () => {
    renderAgent()
    const details = screen.getByTestId('agent-instructions-brief') as HTMLDetailsElement
    expect(details.open).toBe(false)
    vi.useRealTimers()
    const user = userEvent.setup()
    // A <summary> is a native, focusable control: Enter/Space toggling is the browser's (the e2e covers the keyboard).
    const summary = within(details).getByText(/Ayrıntı/)
    expect(summary.tagName).toBe('SUMMARY')
    await user.click(summary)
    expect(details.open).toBe(true)
    expect(within(details).getByText(/Submit \{"part":"bracket"\}/)).toBeInTheDocument()
    expect(screen.getByTestId('agent-instructions-verdict')).not.toHaveAttribute('open')
  })

  it('shows a skeleton and a generic title while the snapshot is not there yet', () => {
    render(
      <DockAgent
        station="analysis"
        blocking={null}
        since={at(0)}
        agentConnected
        agentName={null}
        aiRunning={false}
        onStartAi={noop}
        enabled
        onConnectAgent={noop}
        onCancel={noop}
      />
    )
    expect(screen.getByTestId('agent-title')).toHaveTextContent(/^Yapay zekâ bekleniyor$/)
    expect(screen.getByLabelText('Ayrıntılar yükleniyor')).toBeInTheDocument()
  })

  it('stopping the line calls onCancel', async () => {
    const onCancel = vi.fn()
    render(
      <DockAgent
        station="analysis"
        blocking={blocking(waiting())}
        since={at(0)}
        agentConnected
        agentName={null}
        aiRunning={false}
        onStartAi={noop}
        enabled
        onConnectAgent={noop}
        onCancel={onCancel}
      />
    )
    vi.useRealTimers()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Hattı durdur' }))
    expect(onCancel).toHaveBeenCalledOnce()
  })
})

describe('Dock face for waiting_agent', () => {
  it('shows the agent face with the live AI client state passed in', () => {
    const props = {
      run: waiting(),
      enabled: true,
      onRetry: async () => true,
      onRerun: async () => true,
      onWaive: async () => true,
      onAnswer: async () => true,
      onCancel: noop,
      onNewRun: noop,
      onInvalid: noop,
      agentName: null,
      aiRunning: false,
      onStartAi: noop,
      onConnectAgent: noop
    }
    const { rerender } = render(<Dock {...props} agentConnected={false} />)
    expect(screen.getByTestId('dock')).toHaveAttribute('data-face', 'waiting_agent')
    expect(screen.getByTestId('agent-absent')).toBeInTheDocument()
    rerender(<Dock {...props} agentConnected />)
    expect(screen.getByTestId('agent-connected')).toBeInTheDocument()
  })
})

describe('the rest of the interface speaks the new status', () => {
  it('top bar pill: "Yapay zekâ bekleniyor" with the hexagon icon and its own colour variable', () => {
    render(
      <Topbar
        projectName="P"
        status="waiting_agent"
        theme="light"
        onTheme={noop}
        onProjects={noop}
        onHelp={noop}
        guide={{ done: 0, total: 7, open: false, onToggle: noop }}
        ai={{ open: false, running: false, onToggle: noop }}
      />
    )
    const pill = screen.getByTestId('run-pill')
    expect(pill).toHaveTextContent('Yapay zekâ bekleniyor')
    expect(pill.querySelector('use')?.getAttribute('href')).toBe('#i-agent')
    expect(pill.getAttribute('style')).toContain('--status-agent')
    expect(pill.getAttribute('style')).not.toContain('--status-failed')
    expect(pill.getAttribute('style')).not.toContain('--status-waiting)')
  })

  it('top bar: a question on the AI terminal is marked on the button while the panel is closed', () => {
    const base = {
      projectName: 'P',
      status: 'waiting_agent' as const,
      theme: 'light' as const,
      onTheme: noop,
      onProjects: noop,
      onHelp: noop,
      guide: { done: 0, total: 7, open: false, onToggle: noop }
    }
    const { rerender } = render(
      <Topbar {...base} ai={{ open: false, running: true, asking: true, onToggle: noop }} />
    )
    expect(screen.getByTestId('ai-toggle-asking')).toHaveTextContent('Onay bekliyor')
    rerender(<Topbar {...base} ai={{ open: true, running: true, asking: true, onToggle: noop }} />)
    expect(screen.queryByTestId('ai-toggle-asking')).toBeNull() // the panel itself shows it
    rerender(<Topbar {...base} ai={{ open: false, running: true, asking: false, onToggle: noop }} />)
    expect(screen.queryByTestId('ai-toggle-asking')).toBeNull()
  })

  it('line panel row: own icon, own text', () => {
    render(<LinePanel run={waiting()} selected={null} onSelect={noop} flash={null} />)
    const row = screen.getByTestId('station-analysis')
    expect(row).toHaveAttribute('data-status', 'waiting_agent')
    expect(row).toHaveTextContent('Yapay zekâ bekleniyor')
    expect(row.querySelector('use')?.getAttribute('href')).toBe('#i-agent')
    expect(row).toHaveAccessibleName(/Analiz Yapay zekâ bekleniyor/)
  })

  it('report panel: explains the wait, and lists submissions with kind, time and size', () => {
    let run = waiting()
    run = runReducer(run, {
      type: 'event',
      event: ev('submission_added', {
        station: 'analysis',
        at: '2026-01-01T00:00:09.000Z',
        payload: { work_id: 'brief', kind: 'design_brief', size_bytes: 2048 }
      })
    })
    render(<ReportPanel run={run} station="analysis" />)
    expect(screen.getByTestId('report-agent')).toHaveTextContent('yapay zekâdan iş bekliyor: Tasarım özeti')
    const item = screen.getByTestId('submission')
    expect(item).toHaveTextContent('Tasarım özeti')
    expect(item).toHaveTextContent('2,0 KB')
    expect(item.querySelector('time')).toHaveAttribute('datetime', '2026-01-01T00:00:09.000Z')
    expect(screen.getByTestId('submissions')).toHaveTextContent('Yapay zekânın gönderimleri (1)')
  })

  it('report panel: another station shows none of it', () => {
    let run = waiting()
    run = runReducer(run, {
      type: 'event',
      event: ev('submission_added', { station: 'analysis', payload: { work_id: 'brief' } })
    })
    render(<ReportPanel run={run} station="build" />)
    expect(screen.queryByTestId('submissions')).toBeNull()
  })
})

describe('Announcer for waiting_agent', () => {
  it('speaks "Yapay zekâ bekleniyor: Tasarım özeti" politely, and not as an alert', () => {
    const run = waiting([WORK[0]!])
    render(<Announcer status="waiting_agent" blocking={blocking(run)} connectionLost={false} notice={null} />)
    const polite = screen.getByTestId('live-region-polite')
    expect(polite).toHaveAttribute('aria-live', 'polite')
    expect(polite).toHaveTextContent('Yapay zekâ bekleniyor: Tasarım özeti')
    expect(screen.getByTestId('live-region')).toBeEmptyDOMElement() // the assertive region stays silent
  })

  it('is silent for every other status', () => {
    render(<Announcer status="running" blocking={null} connectionLost={false} notice={null} />)
    expect(screen.getByTestId('live-region-polite')).toBeEmptyDOMElement()
  })
})

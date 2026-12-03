// @vitest-environment jsdom
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Project } from '../../src/renderer/api'
import type { McpLaunch } from '../../src/shared/aiClients'
import type { ConnectionsBridge } from '../../src/renderer/components/AgentConnections'
import { Guide } from '../../src/renderer/components/Guide'
import { GuideStartCard } from '../../src/renderer/components/GuideStartCard'
import { NO_AGENT } from '../../src/renderer/state/agentPresence'
import { GUIDE_STORAGE_KEY, nextStep, progress } from '../../src/renderer/state/guide'
import { GUIDE_TEXT } from '../../src/renderer/state/guideText'
import { initialRunState } from '../../src/renderer/state/runState'
import { useGuide } from '../../src/renderer/state/useGuide'

const CORE = '/core'
const LAUNCH: McpLaunch = {
  coreDir: CORE,
  command: 'uv',
  args: ['run', '--directory', CORE, 'python', '-m', 'cadai_core.mcp'],
  coreFound: true,
  dataDir: null,
  platform: 'posix'
}

type AppArg = Parameters<typeof useGuide>[0]
const project = (id: string, runs: string[]): Project => ({ id, name: id, run_ids: runs }) as Project
const EMPTY: AppArg = {
  agent: NO_AGENT,
  run: null,
  projects: [],
  projectId: null,
  agentRun: null,
  projectsLoaded: true
}

function makeBridge(): ConnectionsBridge & { copyText: ReturnType<typeof vi.fn> } {
  return {
    getMcpLaunch: vi.fn(async () => LAUNCH),
    copyText: vi.fn(async () => true),
    openSource: vi.fn(async () => ({ ok: true }))
  } as never
}

/** What App does with the guide, without the rest of the app. */
function Harness({
  app,
  bridge: _bridge,
  forcedOff = false,
  onSettings = () => {},
  aiRunning = false,
  onStartAi = () => {},
  onUseExample = () => {}
}: {
  app: AppArg
  bridge: ConnectionsBridge
  forcedOff?: boolean
  onSettings?: () => void
  aiRunning?: boolean
  onStartAi?: () => void
  onUseExample?: (text: string) => void
}) {
  const { model, dispatch } = useGuide(app, forcedOff)
  const next = nextStep(model.state)
  const p = progress(model.state)
  return (
    <>
      <button
        type="button"
        data-testid="toggle"
        onClick={() => dispatch({ type: model.open ? 'close' : 'open' })}
      >
        {`Rehber ${p.done}/${p.total}`}
      </button>
      {model.open ? (
        <Guide
          model={model}
          dispatch={dispatch}
          connected={app.agent.connected}
          aiRunning={aiRunning}
          onStartAi={onStartAi}
          onUseExample={onUseExample}
          focusOnMount={false}
          onClose={() => dispatch({ type: 'close' })}
          onOpenSettings={onSettings}
          print={{ slicer: 'missing', printerSaved: false }}
        />
      ) : next ? (
        <GuideStartCard step={next} onOpen={() => dispatch({ type: 'open' })} />
      ) : null}
    </>
  )
}

const status = (id: string) => screen.getByTestId(`guide-step-${id}`).getAttribute('data-status')
const statuses = () => ['what', 'connect', 'ask', 'answer', 'halt', 'printer', 'files'].map(status)

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('first launch', () => {
  it('opens by itself with no project, shows 7 steps (first one next), and "Şimdi değil" closes it for good', async () => {
    const user = userEvent.setup()
    const bridge = makeBridge()
    const first = render(<Harness app={EMPTY} bridge={bridge} />)
    expect(await screen.findByTestId('guide')).toBeInTheDocument()
    expect(screen.getByTestId('guide-count')).toHaveTextContent('0/7 adım')
    expect(statuses()).toEqual(['next', 'todo', 'todo', 'todo', 'todo', 'todo', 'todo'])
    await user.click(screen.getByTestId('guide-later'))
    expect(screen.queryByTestId('guide')).not.toBeInTheDocument()
    expect(JSON.parse(localStorage.getItem(GUIDE_STORAGE_KEY)!).dismissed).toBe(true)
    // the empty start state shows the "Başlamak için" card with the next step and a button
    expect(screen.getByTestId('guide-start')).toHaveTextContent('Başlamak için')
    expect(screen.getByTestId('guide-start')).toHaveTextContent('Sıradaki adım: Bu uygulama ne yapar?')
    first.unmount()

    // "restart the app": a new mount reads the stored choice and stays closed
    render(<Harness app={EMPTY} bridge={bridge} />)
    await act(async () => {})
    expect(screen.queryByTestId('guide')).not.toBeInTheDocument()
    // ... and the button brings it back
    await user.click(screen.getByTestId('guide-start-open'))
    expect(screen.getByTestId('guide')).toBeInTheDocument()
  })

  it('does not open by itself when a project exists', async () => {
    render(
      <Harness app={{ ...EMPTY, projects: [project('p', ['r'])], projectId: 'p' }} bridge={makeBridge()} />
    )
    await act(async () => {})
    expect(screen.queryByTestId('guide')).not.toBeInTheDocument()
  })

  it('does not open when the explicit "guide off" setting is on', async () => {
    render(<Harness app={EMPTY} bridge={makeBridge()} forcedOff />)
    await act(async () => {})
    expect(screen.queryByTestId('guide')).not.toBeInTheDocument()
  })

  it('waits until the project list is known', async () => {
    const view = render(<Harness app={{ ...EMPTY, projectsLoaded: false }} bridge={makeBridge()} />)
    await act(async () => {})
    expect(screen.queryByTestId('guide')).not.toBeInTheDocument()
    view.rerender(<Harness app={EMPTY} bridge={makeBridge()} />)
    expect(await screen.findByTestId('guide')).toBeInTheDocument()
  })

  it('broken storage (unreadable, malformed, or blocked) never crashes: the guide opens from defaults', async () => {
    localStorage.setItem(GUIDE_STORAGE_KEY, '{not json')
    const a = render(<Harness app={EMPTY} bridge={makeBridge()} />)
    expect(await screen.findByTestId('guide')).toBeInTheDocument()
    a.unmount()
    vi.stubGlobal('localStorage', {
      getItem: () => {
        throw new Error('blocked')
      },
      setItem: () => {
        throw new Error('blocked')
      }
    })
    render(<Harness app={EMPTY} bridge={makeBridge()} />)
    expect(await screen.findByTestId('guide')).toBeInTheDocument()
    await userEvent.setup().click(screen.getByTestId('guide-step-what'))
    await userEvent.setup().click(screen.getByTestId('guide-mark'))
    expect(screen.getByTestId('guide-count')).toHaveTextContent('1/7 adım')
  })
})

describe('steps follow the real state', () => {
  const connected = { connected: true, name: null, lastSeenAt: null }

  it('connection: step 2 turns done by itself, says "Bağlandı ✓", and the feedback is announced politely', async () => {
    const bridge = makeBridge()
    const view = render(<Harness app={EMPTY} bridge={bridge} />)
    await screen.findByTestId('guide')
    await userEvent.setup().click(screen.getByTestId('guide-step-connect'))
    expect(screen.getByTestId('guide-connect-status')).toHaveTextContent('Henüz bağlanmadı')
    expect(screen.getByTestId('guide-connect-help')).toHaveTextContent('Bağlanmadı mı?')
    expect(screen.getByTestId('guide-auto-warning')).toHaveTextContent(
      '"her şeyi kendiliğinden onayla" kipinde çalıştırırsan, bu uygulamanın ona yazdıkları da sorgusuz çalışır'
    )
    expect(status('connect')).toBe('todo')

    view.rerender(<Harness app={{ ...EMPTY, agent: connected }} bridge={bridge} />)
    await waitFor(() => expect(status('connect')).toBe('done'))
    expect(screen.getByTestId('guide-connect-status')).toHaveTextContent('Bağlandı ✓')
    expect(screen.queryByTestId('guide-connect-help')).not.toBeInTheDocument()
    expect(screen.getByTestId('guide-feedback')).toHaveAttribute('role', 'status')
    expect(screen.getByTestId('guide-feedback')).toHaveTextContent('2. adım tamamlandı: Yapay zekâyı başlat')
    expect(screen.getByTestId('guide-count')).toHaveTextContent('1/7 adım')
  })

  it('connected once, gone now: the step stays done and the text says so honestly', async () => {
    const bridge = makeBridge()
    const view = render(<Harness app={{ ...EMPTY, agent: connected }} bridge={bridge} />)
    await screen.findByTestId('guide')
    await userEvent.setup().click(screen.getByTestId('guide-step-connect'))
    await waitFor(() => expect(status('connect')).toBe('done'))
    view.rerender(<Harness app={EMPTY} bridge={bridge} />)
    expect(status('connect')).toBe('done')
    expect(screen.getByTestId('guide-connect-status')).toHaveTextContent('Daha önce bağlandı ✓')
    expect(screen.getByTestId('guide-connect')).toHaveTextContent('Şu an bağlı değil.')
  })

  it('run, approved summary and delivery tick steps 3, 4 and 6', async () => {
    const bridge = makeBridge()
    const p = project('p', ['r1'])
    const idle = initialRunState('r1')
    const view = render(
      <Harness app={{ ...EMPTY, projects: [p], projectId: 'p', run: idle }} bridge={bridge} />
    )
    await userEvent.setup().click(screen.getByTestId('guide-start-open'))
    expect(statuses()).toEqual(['next', 'todo', 'todo', 'todo', 'todo', 'todo', 'todo'])

    const running = { ...idle, status: 'running' as const }
    view.rerender(<Harness app={{ ...EMPTY, projects: [p], projectId: 'p', run: running }} bridge={bridge} />)
    await waitFor(() => expect(status('ask')).toBe('done'))
    expect(status('answer')).toBe('todo')

    const approved = {
      ...running,
      stations: running.stations.map((s) => (s.id === 'analysis' ? { ...s, status: 'passed' as const } : s))
    }
    view.rerender(
      <Harness app={{ ...EMPTY, projects: [p], projectId: 'p', run: approved }} bridge={bridge} />
    )
    await waitFor(() => expect(status('answer')).toBe('done'))
    expect(status('files')).toBe('todo')

    view.rerender(
      <Harness
        app={{ ...EMPTY, projects: [p], projectId: 'p', run: { ...approved, status: 'completed' } }}
        bridge={bridge}
      />
    )
    await waitFor(() => expect(status('files')).toBe('done'))
    expect(statuses()).toEqual(['next', 'todo', 'done', 'done', 'todo', 'todo', 'done'])
  })

  it('by hand: tick any step and undo it; an undone connection stays undone while still connected', async () => {
    const user = userEvent.setup()
    const bridge = makeBridge()
    render(<Harness app={{ ...EMPTY, agent: connected }} bridge={bridge} />)
    await screen.findByTestId('guide')
    await waitFor(() => expect(status('connect')).toBe('done'))

    await user.click(screen.getByTestId('guide-step-connect'))
    await user.click(screen.getByTestId('guide-unmark'))
    expect(status('connect')).toBe('todo')
    expect(screen.getByTestId('guide-feedback')).toHaveTextContent('Geri alındı')

    await user.click(screen.getByTestId('guide-step-halt'))
    await user.click(screen.getByTestId('guide-mark')) // an information step: "Okudum"
    expect(status('halt')).toBe('done')
    await user.click(screen.getByTestId('guide-unmark'))
    expect(status('halt')).toBe('todo')

    await user.click(screen.getByTestId('guide-step-answer'))
    await user.click(screen.getByTestId('guide-mark')) // an automatic step can be ticked by hand
    expect(status('answer')).toBe('done')
  })

  it('all done: a short celebration, the drawer folds away, and the guide does not come back by itself', async () => {
    const user = userEvent.setup()
    render(<Harness app={{ ...EMPTY, agent: connected }} bridge={makeBridge()} />)
    await screen.findByTestId('guide')
    for (const id of ['what', 'ask', 'answer', 'halt', 'printer', 'files']) {
      await user.click(screen.getByTestId(`guide-step-${id}`))
      await user.click(screen.getByTestId('guide-mark'))
      if (id !== 'files') expect(screen.getByTestId('guide')).toBeInTheDocument()
    }
    await waitFor(() => expect(screen.queryByTestId('guide')).not.toBeInTheDocument())
    expect(screen.getByTestId('toggle')).toHaveTextContent('Rehber 7/7')
    expect(JSON.parse(localStorage.getItem(GUIDE_STORAGE_KEY)!).dismissed).toBe(true)
  })

  it('"Rehberi yeniden başlat" clears the steps', async () => {
    const user = userEvent.setup()
    render(<Harness app={EMPTY} bridge={makeBridge()} />)
    await screen.findByTestId('guide')
    await user.click(screen.getByTestId('guide-mark'))
    expect(screen.getByTestId('guide-count')).toHaveTextContent('1/7 adım')
    await user.click(screen.getByTestId('guide-restart'))
    expect(screen.getByTestId('guide-count')).toHaveTextContent('0/7 adım')
    expect(screen.getByTestId('guide-feedback')).toHaveTextContent('Rehber baştan başladı.')
  })
})

describe('step content', () => {
  it('step 1 shows the four-stage flow and the honest sentence about what is missing', async () => {
    render(<Harness app={EMPTY} bridge={makeBridge()} />)
    await screen.findByTestId('guide')
    const flow = screen.getByTestId('guide-flow')
    expect(within(flow).getAllByRole('listitem')).toHaveLength(4)
    expect(screen.getByTestId('guide-honest')).toHaveTextContent('Fotoğraftan model üretme henüz yok')
  })

  it('step 2: one "Yapay zekâyı başlat" button, no terminal talk, MCP explained once, a link to the advanced screen', async () => {
    const user = userEvent.setup()
    const onSettings = vi.fn()
    const onStartAi = vi.fn()
    render(<Harness app={EMPTY} bridge={makeBridge()} onSettings={onSettings} onStartAi={onStartAi} />)
    await screen.findByTestId('guide')
    await user.click(screen.getByTestId('guide-step-connect'))
    const pane = screen.getByTestId('guide-connect')
    expect(screen.getByTestId('guide-step-connect')).toHaveTextContent('Yapay zekâyı başlat')
    expect(pane).toHaveTextContent('MCP: yapay zekânın bu uygulamayla konuşma yolu.')
    expect(pane.textContent).not.toMatch(/terminal|yapıştır|claude mcp add/i)
    expect(screen.queryByTestId('guide-command')).not.toBeInTheDocument()
    await user.click(screen.getByTestId('guide-ai-start'))
    expect(onStartAi).toHaveBeenCalledTimes(1)
    await user.click(screen.getByRole('button', { name: GUIDE_TEXT.connect.moreDetails }))
    expect(onSettings).toHaveBeenCalled()
  })

  it('step 2: while the in-app session runs the button gives way to a "running" line; connected ticks the step', async () => {
    const user = userEvent.setup()
    const onStartAi = vi.fn()
    const view = render(<Harness app={EMPTY} bridge={makeBridge()} aiRunning onStartAi={onStartAi} />)
    await screen.findByTestId('guide')
    await user.click(screen.getByTestId('guide-step-connect'))
    expect(screen.queryByTestId('guide-ai-start')).not.toBeInTheDocument()
    expect(screen.getByTestId('guide-ai-running')).toHaveTextContent('Yapay zekâ çalışıyor')
    await user.click(screen.getByTestId('guide-ai-show'))
    expect(onStartAi).toHaveBeenCalled()
    view.rerender(
      <Harness
        app={{ ...EMPTY, agent: { connected: true, name: null, lastSeenAt: null } }}
        bridge={makeBridge()}
        aiRunning
      />
    )
    await waitFor(() => expect(status('connect')).toBe('done'))
    expect(screen.getByTestId('guide-connect-status')).toHaveTextContent('Bağlandı ✓')
  })

  it('step 3: the ready request goes into the AI panel box with one click, with three tips', async () => {
    const user = userEvent.setup()
    const onUseExample = vi.fn()
    render(<Harness app={EMPTY} bridge={makeBridge()} onUseExample={onUseExample} />)
    await screen.findByTestId('guide')
    await user.click(screen.getByTestId('guide-step-ask'))
    expect(screen.getByTestId('guide-step-ask')).toHaveTextContent('İsteğini buraya yaz')
    expect(screen.getByTestId('guide-prompt-text')).toHaveTextContent('6 mm çaplı iki delik')
    await user.click(screen.getByTestId('guide-use-example'))
    expect(onUseExample).toHaveBeenCalledWith(GUIDE_TEXT.ask.prompt)
    expect(screen.getByTestId('guide-prompt-status')).toHaveTextContent('Örnek isteğin kutuda')
    expect(within(screen.getByTestId('guide-ask')).getAllByRole('listitem')).toHaveLength(3)
  })

  it('"Sırada ne var?" names what comes later', async () => {
    const user = userEvent.setup()
    render(<Harness app={EMPTY} bridge={makeBridge()} />)
    await screen.findByTestId('guide')
    await user.click(screen.getByTestId('guide-step-next'))
    expect(screen.getByTestId('guide-pane-next')).toHaveTextContent('Dilimleme')
    expect(screen.getByTestId('guide-pane-next')).toHaveTextContent('sonraki sürümde')
  })
})

describe('keyboard and screen reader', () => {
  it('Esc folds the drawer away; every step is a button with its state in the name; the chosen one is current', async () => {
    const user = userEvent.setup()
    render(<Harness app={EMPTY} bridge={makeBridge()} />)
    await screen.findByTestId('guide')
    const step2 = screen.getByTestId('guide-step-connect')
    expect(step2).toHaveAccessibleName(/^Adım 2: Yapay zekâyı başlat\s+Yapılacak$/)
    expect(step2).toBeInTheDocument()
    step2.focus()
    await user.keyboard('{Enter}')
    expect(step2).toHaveAttribute('aria-current', 'step')
    await user.keyboard('{ArrowDown}')
    expect(screen.getByTestId('guide-step-ask')).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(screen.queryByTestId('guide')).not.toBeInTheDocument()
  })

  it('nothing traps the focus: the guide is a labelled region, not a dialog', async () => {
    render(<Harness app={EMPTY} bridge={makeBridge()} />)
    const guide = await screen.findByTestId('guide')
    expect(guide.tagName).toBe('SECTION')
    expect(guide).toHaveAccessibleName('Başlangıç rehberi')
    expect(guide.closest('dialog')).toBeNull()
    expect(guide).not.toHaveAttribute('aria-modal')
  })
})

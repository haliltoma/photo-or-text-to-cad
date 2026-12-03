// @vitest-environment jsdom
import { act, render, renderHook, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DockAgent } from '../../src/renderer/components/DockAgent'
import { DEFAULT_TIMING, type AiActivity, type AiActivityState } from '../../src/shared/aiNudge'
import { type RunState, initialRunState, runReducer } from '../../src/renderer/state/runState'
import { blocking } from '../../src/renderer/state/selectors'
import { type ResumeView, useAutoResume } from '../../src/renderer/state/useAutoResume'
import { agentRun, at, ev, resetSeq } from '../helpers'

const WORK = [{ id: 'brief', kind: 'design_brief' as const, instructions: 'Submit the brief.' }]

/** A run that the USER just handed back to the AI (an answer), or that the AI's own call put there. */
function waitingAfter(reason: 'answer' | 'agent_work'): RunState {
  resetSeq()
  let s = initialRunState('r1')
  for (const event of [
    ev('run_invalidated', { station: 'analysis', payload: { reason, stations: ['analysis'], revision: 1 } }),
    ev('run_status', { payload: { status: 'running', revision: 2 } }),
    ev('station_started', { station: 'analysis', attempt: 2, payload: { revision: 3 }, at: at(0) }),
    ev('station_finished', {
      station: 'analysis',
      attempt: 2,
      payload: { status: 'waiting_agent', revision: 4 },
      at: at(0)
    }),
    ev('run_status', { payload: { status: 'waiting_agent', revision: 4 }, at: at(0) })
  ])
    s = runReducer(s, { type: 'event', event })
  return runReducer(s, { type: 'detail', run: agentRun('analysis', WORK, 4) })
}

const activity = (state: AiActivityState, over: Partial<AiActivity> = {}): AiActivity => ({
  running: true,
  sessionId: 's',
  state,
  quietMs: state === 'idle' ? 5000 : 300,
  typedMsAgo: state === 'typing' ? 100 : null,
  ageMs: 60_000,
  nudges: 0,
  dialog: state === 'dialog' ? 'question' : null,
  autoMode: false,
  settings: { autoResume: true, lean: true },
  timing: DEFAULT_TIMING,
  ...over
})

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval', 'setTimeout', 'clearTimeout'] })
  vi.setSystemTime(new Date(at(0)))
})
afterEach(() => vi.useRealTimers())

describe('useAutoResume (the nudge loop, with a fake terminal and a fake clock)', () => {
  function setup(run: RunState, first: AiActivity | null) {
    const state = { current: first }
    const bridge = {
      aiActivity: vi.fn(async () => state.current),
      aiNudge: vi.fn(async (_req: { runId: string; manual: boolean }) => ({ ok: true as const }))
    }
    const hook = renderHook(() => useAutoResume(bridge, run, true))
    return { bridge, state, hook }
  }
  const tick = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)))

  it('the user answered and the AI is idle: exactly one nudge, naming only the run', async () => {
    const { bridge } = setup(waitingAfter('answer'), activity('idle'))
    await tick(10)
    expect(bridge.aiNudge).toHaveBeenCalledTimes(1)
    expect(bridge.aiNudge).toHaveBeenCalledWith({ runId: 'r1', manual: false })
    // still idle for the next 50 seconds: no second one before the gap
    await tick(50_000)
    expect(bridge.aiNudge).toHaveBeenCalledTimes(1)
  })

  it('the second and third come after 60 s and 180 s; then no fourth, and the screen says it does not answer', async () => {
    const { bridge, hook } = setup(waitingAfter('answer'), activity('idle'))
    await tick(10)
    await tick(60_000)
    expect(bridge.aiNudge).toHaveBeenCalledTimes(2)
    await tick(180_000)
    expect(bridge.aiNudge).toHaveBeenCalledTimes(3)
    await tick(300_000)
    expect(bridge.aiNudge).toHaveBeenCalledTimes(3)
    expect(hook.result.current.health).toBe('unresponsive')
  })

  it('no nudge while the AI works; once it is idle the nudge goes out', async () => {
    const { bridge, state } = setup(waitingAfter('answer'), activity('busy'))
    await tick(5000)
    expect(bridge.aiNudge).not.toHaveBeenCalled()
    state.current = activity('idle')
    await tick(1500)
    expect(bridge.aiNudge).toHaveBeenCalledTimes(1)
  })

  it('no nudge while the user types; it waits, then goes out', async () => {
    const { bridge, state } = setup(waitingAfter('answer'), activity('typing'))
    await tick(3000)
    expect(bridge.aiNudge).not.toHaveBeenCalled()
    state.current = activity('idle')
    await tick(1500)
    expect(bridge.aiNudge).toHaveBeenCalledTimes(1)
  })

  it("no automatic nudge for the AI's own call, or with the setting off; the button still sends one (manual)", async () => {
    const agent = setup(waitingAfter('agent_work'), activity('idle'))
    await tick(5000)
    expect(agent.bridge.aiNudge).not.toHaveBeenCalled()
    expect(agent.hook.result.current.health).toBe('idle')
    await act(async () => agent.hook.result.current.nudgeNow())
    expect(agent.bridge.aiNudge).toHaveBeenCalledWith({ runId: 'r1', manual: true })
    expect(agent.hook.result.current.health).toBe('resuming')

    const off = setup(
      waitingAfter('answer'),
      activity('idle', { settings: { autoResume: false, lean: true } })
    )
    await tick(5000)
    expect(off.bridge.aiNudge).not.toHaveBeenCalled()
  })

  it('the refusal of the main process (it saw the AI busy a moment ago) is not counted as a nudge', async () => {
    const { bridge, hook } = setup(waitingAfter('answer'), activity('idle'))
    bridge.aiNudge.mockResolvedValueOnce({ ok: false, code: 'busy' } as never)
    await tick(10)
    expect(bridge.aiNudge).toHaveBeenCalledTimes(1)
    await tick(1500) // the next reading tries again: nothing was spent
    expect(bridge.aiNudge).toHaveBeenCalledTimes(2)
    expect(hook.result.current.sent).toBe(1)
  })

  it('a question on the terminal: nothing is sent however long it lasts, and the health is "asking"', async () => {
    const { bridge, hook } = setup(waitingAfter('answer'), activity('dialog', { quietMs: 90_000 }))
    await tick(120_000)
    expect(bridge.aiNudge).not.toHaveBeenCalled()
    expect(hook.result.current.health).toBe('asking')
  })

  it('without a session the loop says so and sends nothing', async () => {
    const { bridge, hook } = setup(waitingAfter('answer'), { ...activity('none'), running: false })
    await tick(5000)
    expect(bridge.aiNudge).not.toHaveBeenCalled()
    expect(hook.result.current.health).toBe('no_session')
  })
})

describe('DockAgent: the honest states', () => {
  const view = (over: Partial<ResumeView> = {}): ResumeView => ({
    health: 'working',
    quietMs: 12_000,
    sent: 0,
    nudgeNow: vi.fn(),
    pending: false,
    activity: null,
    ...over
  })
  function renderDock(
    resume: ResumeView | null,
    extra: { onStartResumed?: () => void; aiRunning?: boolean } = {}
  ) {
    const run = waitingAfter('answer')
    render(
      <DockAgent
        station="analysis"
        blocking={blocking(run)}
        since={at(0)}
        agentConnected={false}
        agentName={null}
        aiRunning={extra.aiRunning ?? (resume !== null && resume.health !== 'no_session')}
        onStartAi={() => {}}
        enabled
        onConnectAgent={() => {}}
        onCancel={() => {}}
        resume={resume}
        onStartResumed={extra.onStartResumed}
      />
    )
  }

  it('working: says it works and shows how long ago the terminal last moved, next to the counter', () => {
    renderDock(view())
    expect(screen.getByTestId('agent-ai-running')).toHaveTextContent('Yapay zekâ çalışıyor.')
    expect(screen.getByTestId('agent-last-activity')).toHaveTextContent('son etkinlik: 12 sn önce')
    expect(screen.getByTestId('agent-elapsed')).toHaveTextContent('00:00')
    expect(screen.queryByTestId('agent-stuck')).toBeNull()
  })

  it('asking: a question waits for the user; the terminal is offered, "Devam ettir" is not', () => {
    renderDock(view({ health: 'asking', activity: activity('dialog', { dialog: 'trust' }) }))
    const box = screen.getByTestId('agent-asking')
    expect(box).toHaveAttribute('role', 'alert')
    expect(box).toHaveTextContent('Yapay zekâ senden bir onay bekliyor: terminale bak.')
    expect(box).toHaveTextContent('bu klasöre güvenip güvenmediğini soruyor')
    expect(screen.queryByTestId('agent-resume')).toBeNull()
    expect(screen.queryByTestId('agent-stuck')).toBeNull()
  })

  it('resuming: "boşta: devam ettiriliyor…"', () => {
    renderDock(view({ health: 'resuming', quietMs: 6000 }))
    expect(screen.getByTestId('agent-resuming')).toHaveTextContent('Yapay zekâ boşta: devam ettiriliyor…')
  })

  it('idle without automatic resume: says so and offers the button', async () => {
    const v = view({ health: 'idle' })
    renderDock(v)
    expect(screen.getByTestId('agent-idle')).toHaveTextContent('Yapay zekâ boşta.')
    vi.useRealTimers()
    await userEvent.setup().click(screen.getByTestId('agent-resume'))
    expect(v.nudgeNow).toHaveBeenCalledOnce()
  })

  it('unresponsive: a clear warning (alert) with "Devam ettir" and "Yapay zekâyı yeniden başlat"', async () => {
    const v = view({ health: 'unresponsive', quietMs: 200_000 })
    const onStartResumed = vi.fn()
    renderDock(v, { onStartResumed })
    const stuck = screen.getByTestId('agent-stuck')
    expect(stuck).toHaveAttribute('role', 'alert')
    expect(stuck).toHaveTextContent('Yapay zekâ yanıt vermiyor.')
    expect(screen.getByTestId('agent-last-activity')).toHaveTextContent('son etkinlik: 3 dk önce')
    vi.useRealTimers()
    const user = userEvent.setup()
    await user.click(screen.getByTestId('agent-resume'))
    expect(v.nudgeNow).toHaveBeenCalledOnce()
    await user.click(screen.getByTestId('agent-ai-restart'))
    expect(onStartResumed).toHaveBeenCalledOnce()
  })

  it('no session: "Yapay zekâ çalışmıyor." and "Yapay zekâyı başlat" continues THIS run (the new-session callback)', async () => {
    const onStartResumed = vi.fn()
    renderDock(view({ health: 'no_session', quietMs: null }), { onStartResumed, aiRunning: false })
    expect(screen.getByTestId('agent-absent')).toHaveTextContent(
      'Bu adımı yapay zekâ tamamlar. Yapay zekâ çalışmıyor.'
    )
    expect(screen.getByTestId('agent-absent')).toHaveTextContent('yeni bir çalıştırma açmaz')
    expect(screen.queryByTestId('agent-last-activity')).toBeNull()
    vi.useRealTimers()
    await userEvent.setup().click(screen.getByTestId('agent-ai-start'))
    expect(onStartResumed).toHaveBeenCalledOnce()
  })
})

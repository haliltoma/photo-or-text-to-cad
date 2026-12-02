// @vitest-environment jsdom
// Every string that comes from the daemon (check messages, hints, project names, questions, work
// instructions, submission metadata, error texts) must reach the screen as a TEXT NODE only: no element,
// no attribute, no link, no script can be created from it. (Layout under hostile text is covered by the
// Electron end-to-end test "hostile daemon text", which needs real layout.)
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AgentRunBanner } from '../../src/renderer/components/AgentRunBanner'
import { ProjectsDialog } from '../../src/renderer/components/Dialogs'
import { DockAgent } from '../../src/renderer/components/DockAgent'
import { DockHalt } from '../../src/renderer/components/DockHalt'
import { DockRun } from '../../src/renderer/components/DockRun'
import { InputPanel } from '../../src/renderer/components/InputPanel'
import { QuestionForm } from '../../src/renderer/components/QuestionForm'
import { ReportPanel } from '../../src/renderer/components/ReportPanel'
import { SummaryPanel } from '../../src/renderer/components/SummaryPanel'
import { Toast } from '../../src/renderer/components/Toast'
import { Topbar } from '../../src/renderer/components/Topbar'
import { initialRunState, runReducer, type RunState } from '../../src/renderer/state/runState'
import { blocking } from '../../src/renderer/state/selectors'
import { agentRun, at, check, ev, haltedRun, resetSeq } from '../helpers'

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.setAttribute('open', '')
}
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
  this.removeAttribute('open')
}

const HOSTILE: Record<string, string> = {
  'img onerror': '<img src=x onerror="window.__pwn=1">',
  'script tag': '<script>window.__pwn=1</script>',
  'javascript link': '<a href="javascript:window.__pwn=1">tıkla</a> javascript:window.__pwn=1',
  'attribute breakout': '" onmouseover="window.__pwn=1" x="',
  'svg onload': '<svg onload="window.__pwn=1"><circle/></svg>',
  'style and iframe': '<style>body{display:none}</style><iframe src="https://evil.example"></iframe>',
  'long single word': 'A'.repeat(600),
  'bidi override and zero width': '‮evil​‍⁦text⁩‏﻿ end',
  'unicode lookalikes': 'ｓｃｒｉｐｔ\u0000nul'
}

/** Elements the app itself puts on screen; anything else under the checked root would be injected. */
function expectInert(root: ParentNode, payload: string, where: string): void {
  const bad = root.querySelectorAll(
    'img, script, iframe, object, embed, style, link, a, form[action], svg[onload]'
  )
  // The app has no links of its own in these views; its own <svg> icons carry no handlers.
  expect(
    bad.length,
    `${where}: injected element(s) ${[...bad].map((e) => e.outerHTML.slice(0, 60)).join(' | ')}`
  ).toBe(0)
  for (const el of root.querySelectorAll('*')) {
    for (const attr of el.getAttributeNames()) {
      expect(attr.startsWith('on'), `${where}: ${el.tagName} has handler attribute ${attr}`).toBe(false)
      expect(
        el.getAttribute(attr)!.toLowerCase().startsWith('javascript:'),
        `${where}: javascript: in ${attr}`
      ).toBe(false)
    }
  }
  expect((window as unknown as { __pwn?: number }).__pwn, `${where}: script ran`).toBeUndefined()
  // The text really is on screen, as text (so a human can read what the daemon sent).
  const noNul = (t: string): string => t.replace(/\0/g, '')
  expect(noNul(root.textContent ?? ''), `${where}: payload shown literally`).toContain(
    noNul(payload).slice(0, 40)
  )
}

beforeEach(() => {
  delete (window as unknown as { __pwn?: number }).__pwn
  resetSeq()
})

const cases = Object.entries(HOSTILE)

describe.each(cases)('hostile daemon text: %s', (_name, payload) => {
  const failing = () =>
    check({
      id: `id-${payload.slice(0, 5)}`,
      label: payload,
      status: 'failed',
      expected: payload,
      actual: payload,
      tolerance: payload,
      unit: payload,
      message: payload,
      fix_hint: payload,
      fix_station: 'build',
      waivable: true
    })

  function snapshotState(run: ReturnType<typeof haltedRun>): RunState {
    resetSeq()
    let s = initialRunState('r1')
    for (const event of [
      ev('station_started', { station: 'numeric_verify', attempt: 1, payload: { revision: 9 }, at: at(1) }),
      ev('station_finished', {
        station: 'numeric_verify',
        attempt: 1,
        payload: { status: 'failed', revision: 10 },
        at: at(2)
      }),
      ev('run_status', { payload: { status: 'halted', revision: 10 } })
    ])
      s = runReducer(s, { type: 'event', event })
    return runReducer(s, { type: 'detail', run })
  }

  it('stop strip (check label, message, hint, expected/actual/unit, station error)', () => {
    const run = haltedRun('numeric_verify', [failing()])
    run.stations.find((s) => s.id === 'numeric_verify')!.attempts[0]!.error = payload
    const { container } = render(
      <DockHalt
        blocking={blocking(snapshotState(run))}
        station="numeric_verify"
        enabled
        onRetry={async () => true}
        onRerun={async () => true}
        onWaive={async () => true}
      />
    )
    expectInert(container, payload, 'DockHalt')
  })

  it('report panel (check card, summary, waiver reason, skipped reason, submissions list)', () => {
    const run = haltedRun('numeric_verify', [failing()])
    const attempt = run.stations.find((s) => s.id === 'numeric_verify')!.attempts[0]!
    attempt.gate!.summary = payload
    attempt.waivers = [{ check_id: payload, reason: payload, at: at(3) }]
    let state = snapshotState(run)
    state = runReducer(state, {
      type: 'event',
      event: ev('submission_added', {
        station: 'numeric_verify',
        payload: { work_id: payload, kind: payload, size_bytes: 12 }
      })
    })
    const { container } = render(<ReportPanel run={state} station="numeric_verify" />)
    expectInert(container, payload, 'ReportPanel')
  })

  it('report panel for a skipped station and for a crashed one', () => {
    for (const patch of [
      { status: 'skipped' as const, skipped_reason: payload, gate: null },
      { gate: null, error: payload }
    ]) {
      const run = haltedRun('numeric_verify', [])
      Object.assign(run.stations.find((s) => s.id === 'numeric_verify')!.attempts[0]!, patch)
      const { container, unmount } = render(<ReportPanel run={snapshotState(run)} station="numeric_verify" />)
      expectInert(container, payload, 'ReportPanel (skipped / error)')
      unmount()
    }
  })

  it('question form (text, options, unit)', () => {
    const { container } = render(
      <QuestionForm
        station="analysis"
        questions={[{ id: 'q', text: payload, options: [payload, '3,5'], unit: payload }]}
        enabled
        onSubmit={async () => true}
        onInvalid={() => {}}
      />
    )
    expectInert(container, payload, 'QuestionForm')
  })

  it('"Yapay zekâ bekleniyor" (instructions, details opened)', async () => {
    const run = agentRun('analysis', [{ id: 'brief', kind: 'design_brief', instructions: payload }])
    let s = initialRunState('r1')
    for (const event of [
      ev('station_finished', {
        station: 'analysis',
        attempt: 1,
        payload: { status: 'waiting_agent', revision: 10 },
        at: at(2)
      }),
      ev('run_status', { payload: { status: 'waiting_agent', revision: 10 } })
    ])
      s = runReducer(s, { type: 'event', event })
    s = runReducer(s, { type: 'detail', run })
    const { container } = render(
      <DockAgent
        station="analysis"
        blocking={blocking(s)}
        since={at(2)}
        agentConnected={false}
        agentName={null}
        enabled
        onConnectAgent={() => {}}
        aiRunning={false}
        onStartAi={() => {}}
        onCancel={() => {}}
      />
    )
    await userEvent.setup().click(screen.getByText(/Ayrıntı: yapay zekâ/))
    expectInert(container, payload, 'DockAgent')
    expect(container.querySelector('.agent-instructions')!.textContent).toBe(payload)
  })

  it('project names (top bar, project list, Claude banner)', () => {
    const top = render(
      <Topbar
        projectName={payload}
        status="running"
        theme="light"
        onTheme={() => {}}
        onProjects={() => {}}
        onHelp={() => {}}
        guide={{ done: 0, total: 7, open: false, onToggle: () => {} }}
        ai={{ open: false, running: false, onToggle: () => {} }}
      />
    )
    expectInert(top.container, payload, 'Topbar')
    top.unmount()
    const dlg = render(
      <ProjectsDialog
        open
        projects={[{ schema_version: 3, id: 'p1', name: payload, created_at: at(0), run_ids: [] } as never]}
        currentId="p1"
        enabled
        onClose={() => {}}
        onSelect={() => {}}
        onCreate={() => {}}
        onNewRun={() => {}}
      />
    )
    expectInert(dlg.baseElement, payload, 'ProjectsDialog')
    dlg.unmount()
    const banner = render(
      <AgentRunBanner
        offer={{ projectId: 'p', runId: 'r', projectName: payload }}
        onOpen={() => {}}
        onDismiss={() => {}}
      />
    )
    expectInert(banner.container, payload, 'AgentRunBanner')
  })

  it('toast (an error message and hint from the daemon)', () => {
    const { container } = render(
      <Toast notice={{ id: 1, kind: 'error', text: payload }} onDismiss={() => {}} />
    )
    expectInert(container, payload, 'Toast')
  })

  it('progress message while running, and input names in the summary', () => {
    let s = initialRunState('r1')
    for (const event of [
      ev('station_started', { station: 'intake', attempt: 1, payload: { revision: 2 }, at: at(1) }),
      ev('run_status', { payload: { status: 'running', revision: 2 } }),
      ev('station_progress', { station: 'intake', attempt: 1, payload: { message: payload, fraction: 0.5 } }),
      ev('artifact_added', {
        station: 'intake',
        payload: {
          artifact: {
            id: 'a1',
            kind: 'input_file',
            path: `inputs/${payload.replace(/\//g, '_')}`,
            sha256: '0'.repeat(64),
            size_bytes: 1,
            station: 'intake',
            attempt: 1,
            meta: {}
          }
        }
      })
    ])
      s = runReducer(s, { type: 'event', event })
    const a = render(<DockRun run={s} enabled onCancel={() => {}} />)
    expectInert(a.container, payload, 'DockRun')
    a.unmount()
    const b = render(<SummaryPanel run={s} />)
    expectInert(b.container, payload.replace(/\//g, '_'), 'SummaryPanel')
  })

  it("the daemon's refusal of a dropped file (message + hint) in the drop zone", async () => {
    const user = userEvent.setup({ applyAccept: false }) // a drag-and-drop ignores the picker's filter too
    const onStart = vi.fn(async () => ({
      started: false,
      posted: [],
      rejected: [{ input: { kind: 'file' as const, path: '/tmp/x.exe' }, message: `${payload} ${payload}` }]
    }))
    const { container } = render(
      <InputPanel enabled pathForFile={() => '/tmp/x.exe'} onStart={onStart} onReject={() => {}} />
    )
    await user.upload(screen.getByTestId('file-picker'), new File(['x'], 'x.exe'))
    await user.click(screen.getByTestId('start-run'))
    const box = await screen.findByTestId('dz-rejected')
    expectInert(container, payload, 'InputPanel')
    expect(within(box).getByTestId('dz-rejected-reason').textContent).toBe(`${payload} ${payload}`)
  })
})

describe('bidirectional text from the daemon', () => {
  it('is isolated in the stop strip title, so an unterminated override cannot reorder our own words', () => {
    const label = `${String.fromCharCode(0x202e)}tutmadı değil`
    resetSeq()
    let s = initialRunState('r1')
    for (const event of [
      ev('station_started', { station: 'numeric_verify', attempt: 1, payload: { revision: 9 }, at: at(1) }),
      ev('station_finished', {
        station: 'numeric_verify',
        attempt: 1,
        payload: { status: 'failed', revision: 10 },
        at: at(2)
      }),
      ev('run_status', { payload: { status: 'halted', revision: 10 } })
    ])
      s = runReducer(s, { type: 'event', event })
    s = runReducer(s, {
      type: 'detail',
      run: haltedRun('numeric_verify', [check({ id: 'c', label, status: 'failed', message: 'm' })])
    })
    render(
      <DockHalt
        blocking={blocking(s)}
        station="numeric_verify"
        enabled
        onRetry={async () => true}
        onRerun={async () => true}
        onWaive={async () => true}
      />
    )
    const bdi = screen.getByRole('heading', { level: 2 }).querySelector('bdi')
    expect(bdi?.textContent).toBe(label)
  })
})

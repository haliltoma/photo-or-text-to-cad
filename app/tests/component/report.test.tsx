// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ReportPanel } from '../../src/renderer/components/ReportPanel'
import { initialRunState, runReducer } from '../../src/renderer/state/runState'
import { at, check, ev, haltedRun, resetSeq } from '../helpers'

function stateWith(checks: ReturnType<typeof check>[]) {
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
  return runReducer(s, { type: 'detail', run: haltedRun('numeric_verify', checks, 10) })
}

describe('ReportPanel', () => {
  const checks = [
    check({ id: 'p1', label: 'Hacim' }),
    check({ id: 'p2', label: 'Sınır kutusu' }),
    check({
      id: 'f1',
      label: 'Delik 2 konumu',
      status: 'failed',
      message: 'kaymış',
      expected: 45,
      actual: 42.4,
      tolerance: 0.1,
      unit: 'mm'
    }),
    check({
      id: 'u1',
      label: 'Duvar kalınlığı',
      status: 'not_checked',
      required: false,
      message: 'ölçülemedi'
    })
  ]

  it('puts remaining, not-checked and passed checks in separate groups', () => {
    render(<ReportPanel run={stateWith(checks)} station="numeric_verify" />)
    const failed = screen.getByTestId('group-failed')
    const unchecked = screen.getByTestId('group-not-checked')
    const passed = screen.getByTestId('group-passed')
    expect(within(failed).getAllByRole('listitem')).toHaveLength(1)
    expect(within(failed).getByText('Delik 2 konumu')).toBeInTheDocument()
    expect(within(unchecked).getByText('Duvar kalınlığı')).toBeInTheDocument()
    expect(within(passed).getAllByRole('listitem')).toHaveLength(2)
    expect(screen.getByTestId('report-summary')).toHaveTextContent(
      '4 kontrolden 1 tanesi kaldı, 1 tanesi ölçülemedi'
    )
  })

  it('marks "kontrol edilmedi" distinctly and never as passed', () => {
    render(<ReportPanel run={stateWith(checks)} station="numeric_verify" />)
    const card = screen.getByTestId('check-u1')
    expect(card).toHaveAttribute('data-status', 'not_checked')
    expect(card).toHaveTextContent('Kontrol edilmedi')
    expect(card).toHaveTextContent('Ölçülmedi')
    expect(card).toHaveTextContent('isteğe bağlı')
    expect(card).not.toHaveTextContent('Geçti')
    expect(card.querySelector('use')?.getAttribute('href')).toBe('#i-unchecked')
    expect(screen.getByTestId('check-p1').querySelector('use')?.getAttribute('href')).toBe('#i-passed')
  })

  it('shows empty states for stations that have not run', () => {
    render(<ReportPanel run={stateWith(checks)} station="slice" />)
    expect(screen.getByText('Bu istasyon henüz çalışmadı.')).toBeInTheDocument()
  })

  it('shows a skeleton until a fresh snapshot arrives', () => {
    const stale = runReducer(stateWith(checks), {
      type: 'event',
      event: ev('station_started', { station: 'numeric_verify', attempt: 2, payload: { revision: 11 } })
    })
    const failedAgain = runReducer(stale, {
      type: 'event',
      event: ev('station_finished', {
        station: 'numeric_verify',
        attempt: 2,
        payload: { status: 'failed', revision: 12 }
      })
    })
    render(<ReportPanel run={failedAgain} station="numeric_verify" />)
    expect(screen.getByRole('status', { name: 'Rapor yükleniyor' })).toBeInTheDocument()
  })

  it("does not count twice when the daemon's summary already opens with the counts", () => {
    resetSeq()
    let s = stateWith(checks)
    s = {
      ...s,
      detail: {
        ...s.detail!,
        stations: s.detail!.stations.map((st) =>
          st.id === 'numeric_verify'
            ? {
                ...st,
                attempts: st.attempts.map((a) => ({
                  ...a,
                  gate: { ...a.gate!, summary: "4 kontrolden 1'i kaldı: Delik 2 konumu." }
                }))
              }
            : st
        )
      }
    }
    render(<ReportPanel run={s} station="numeric_verify" />)
    expect(screen.getByTestId('report-summary')).toHaveTextContent(
      /^4 kontrolden 1'i kaldı: Delik 2 konumu\.$/
    )
  })
})

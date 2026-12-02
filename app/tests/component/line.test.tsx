// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { LinePanel } from '../../src/renderer/components/LinePanel'
import { initialRunState, runReducer } from '../../src/renderer/state/runState'
import { at, ev, resetSeq } from '../helpers'

function runWith(...events: ReturnType<typeof ev>[]) {
  resetSeq()
  return events.reduce((s, event) => runReducer(s, { type: 'event', event }), initialRunState('r1'))
}

describe('LinePanel', () => {
  it('lists the eleven stations with name, status text, duration and attempts', () => {
    const run = runWith(
      ev('station_started', { station: 'intake', attempt: 1, at: at(0) }),
      ev('station_finished', { station: 'intake', attempt: 1, payload: { status: 'passed' }, at: at(1) }),
      ev('station_started', { station: 'analysis', attempt: 1, at: at(1) }),
      ev('station_finished', {
        station: 'analysis',
        attempt: 1,
        payload: { status: 'waiting_user' },
        at: at(3)
      }),
      ev('station_started', { station: 'route', attempt: 1, at: at(3) })
    )
    render(<LinePanel run={run} selected={null} onSelect={() => {}} flash={null} />)
    expect(screen.getAllByRole('button')).toHaveLength(11)
    const intake = screen.getByTestId('station-intake')
    expect(intake).toHaveAttribute('data-status', 'passed')
    expect(intake).toHaveAccessibleName(/^İstasyon 1 Kabul Geçti · 1 deneme 1 sn$/)
    expect(screen.getByTestId('station-analysis')).toHaveAttribute('data-status', 'waiting_user')
    expect(
      within(screen.getByTestId('station-analysis')).getByText('Kullanıcı bekleniyor')
    ).toBeInTheDocument()
    expect(screen.getByTestId('station-route')).toHaveAttribute('data-status', 'running')
    expect(screen.getByTestId('station-build')).toHaveTextContent('Bekliyor')
    expect(screen.getByTestId('line-meta')).toHaveTextContent('1 / 11')
  })

  it('shows "Uyarıyla geçti" apart from "Geçti" with its own icon', () => {
    const run = runWith(
      ev('station_started', { station: 'intake', attempt: 1 }),
      ev('station_finished', { station: 'intake', attempt: 1, payload: { status: 'failed' } }),
      ev('station_waived', { station: 'intake', payload: { status: 'passed_waived' } })
    )
    render(<LinePanel run={run} selected={null} onSelect={() => {}} flash={null} />)
    const row = screen.getByTestId('station-intake')
    expect(row).toHaveTextContent('Uyarıyla geçti')
    expect(row.querySelector('use')?.getAttribute('href')).toBe('#i-waived')
    expect(screen.getByTestId('line-meta')).toHaveTextContent('1 / 11') // waived does not block progress
  })

  it('selects a station on click and moves focus with the arrow keys (roving tabindex)', async () => {
    const onSelect = vi.fn()
    const run = initialRunState('r1')
    render(<LinePanel run={run} selected="analysis" onSelect={onSelect} flash={null} />)
    expect(screen.getByTestId('station-analysis')).toHaveAttribute('aria-current', 'true')
    expect(screen.getByTestId('station-analysis')).toHaveAttribute('tabindex', '0')
    expect(screen.getByTestId('station-intake')).toHaveAttribute('tabindex', '-1')
    const user = userEvent.setup()
    screen.getByTestId('station-analysis').focus()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByTestId('station-route')).toHaveFocus()
    await user.keyboard('{End}')
    expect(screen.getByTestId('station-deliver')).toHaveFocus()
    await user.keyboard('{Home}{Enter}')
    expect(onSelect).toHaveBeenCalledWith('intake')
  })

  it('renders without a run', () => {
    render(<LinePanel run={null} selected={null} onSelect={() => {}} flash={null} />)
    expect(screen.getByText('henüz seçilmedi')).toBeInTheDocument()
  })
})

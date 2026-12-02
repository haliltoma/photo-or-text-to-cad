// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { LinePanel } from '../../src/renderer/components/LinePanel'
import { realRunState } from '../fixtures/real'

const renderLine = (withDetail: boolean) =>
  render(<LinePanel run={realRunState(withDetail)} selected={null} onSelect={() => {}} flash={null} />)

describe('LinePanel with the real event log', () => {
  it.each([true, false])('(detail=%s) waiting rounds are not "deneme"', (withDetail) => {
    renderLine(withDetail)
    // analysis: 5 daemon attempts, but 4 of them were waiting for Claude or the user
    expect(screen.getByTestId('station-analysis')).toHaveTextContent('Geçti · 1 deneme')
    expect(screen.getByTestId('station-analysis')).not.toHaveTextContent('5 deneme')
    expect(screen.getByTestId('station-build')).toHaveTextContent('Geçti · 2 deneme')
    expect(screen.getByTestId('station-numeric_verify')).toHaveTextContent('2 deneme (kaldı: 1)')
    expect(screen.getByTestId('station-visual_verify')).toHaveTextContent('Geçti · 1 deneme')
    expect(screen.getByTestId('station-intake')).toHaveTextContent('Geçti · 1 deneme')
  })

  it('skipped stations differ from passed ones and say why', () => {
    renderLine(true)
    const printability = screen.getByTestId('station-printability')
    expect(printability).toHaveAttribute('data-status', 'skipped')
    expect(printability).toHaveTextContent('Atlandı')
    expect(printability).not.toHaveTextContent('Geçti')
    expect(printability).not.toHaveTextContent('deneme')
    expect(screen.getByTestId('skip-reason-printability')).toHaveTextContent("Faz 3'te eklenecek")
    expect(screen.getByTestId('skip-reason-mesh_prep')).toHaveTextContent('Yalnızca mesh yolunda çalışır')
    expect(screen.getByTestId('station-deliver')).toHaveAttribute('data-status', 'passed')
  })

  it('a skipped station without a loaded reason still says it was skipped', () => {
    renderLine(false)
    expect(screen.getByTestId('skip-reason-slice')).toHaveTextContent('Neden bildirilmedi')
    expect(screen.getByTestId('station-slice')).toHaveTextContent('Atlandı')
  })
})

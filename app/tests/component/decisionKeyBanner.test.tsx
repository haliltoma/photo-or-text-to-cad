// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { DecisionKeyBanner } from '../../src/renderer/components/DecisionKeyBanner'

describe('DecisionKeyBanner', () => {
  it('shows nothing when the app holds the key', () => {
    render(<DecisionKeyBanner keyless={null} onRestart={() => {}} restarting={false} />)
    expect(screen.queryByTestId('decision-key-banner')).toBeNull()
  })

  it('required: says why the decision buttons are passive and offers "Şimdi yeniden başlat"', async () => {
    const onRestart = vi.fn()
    render(<DecisionKeyBanner keyless="required" onRestart={onRestart} restarting={false} />)
    const banner = screen.getByTestId('decision-key-banner')
    expect(banner).toHaveAttribute('role', 'status')
    expect(banner).toHaveTextContent('Karar vermek için arka plan hizmetinin yeniden başlatılması gerekiyor')
    expect(banner).toHaveTextContent('pasif')
    expect(banner).toHaveTextContent('Süren iş bitince')
    await userEvent.setup().click(screen.getByRole('button', { name: 'Şimdi yeniden başlat' }))
    expect(onRestart).toHaveBeenCalledTimes(1)
  })

  it('the button warns that a running job would be cut', () => {
    render(<DecisionKeyBanner keyless="required" onRestart={() => {}} restarting={false} />)
    expect(screen.getByRole('button', { name: 'Şimdi yeniden başlat' })).toHaveAccessibleDescription(
      /Süren iş yarıda kalır/
    )
  })

  it('optional: says decisions still work', () => {
    render(<DecisionKeyBanner keyless="optional" onRestart={() => {}} restarting={false} />)
    expect(screen.getByTestId('decision-key-banner')).toHaveTextContent('Kararlar çalışıyor')
  })

  it('the button is passive while restarting', () => {
    render(<DecisionKeyBanner keyless="required" onRestart={() => {}} restarting />)
    expect(screen.getByRole('button', { name: 'Şimdi yeniden başlat' })).toBeDisabled()
  })
})

// @vitest-environment jsdom
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Toast } from '../../src/renderer/components/Toast'

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

describe('Toast', () => {
  it('goes away after its time even when the parent re-renders with a new callback every second', () => {
    const dismissed = vi.fn()
    const notice = { id: 1, kind: 'info' as const, text: 'Yapay zekâ gönderdi.' }
    const { rerender } = render(<Toast notice={notice} onDismiss={() => dismissed()} />)
    // The app renders on every health poll and passes a fresh arrow function each time.
    for (let i = 0; i < 2; i++) {
      act(() => void vi.advanceTimersByTime(1000))
      rerender(<Toast notice={notice} onDismiss={() => dismissed()} />)
    }
    expect(screen.getByTestId('toast')).toBeInTheDocument()
    act(() => void vi.advanceTimersByTime(1000))
    expect(dismissed).toHaveBeenCalledTimes(1)
  })

  it('keeps errors longer (8 s)', () => {
    const dismissed = vi.fn()
    render(<Toast notice={{ id: 2, kind: 'error', text: 'Hata' }} onDismiss={dismissed} />)
    act(() => void vi.advanceTimersByTime(7999))
    expect(dismissed).not.toHaveBeenCalled()
    act(() => void vi.advanceTimersByTime(1))
    expect(dismissed).toHaveBeenCalledTimes(1)
  })
})

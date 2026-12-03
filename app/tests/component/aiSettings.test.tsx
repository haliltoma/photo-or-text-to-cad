// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { AiSettings } from '../../src/renderer/components/AiSettings'

function bridge(initial = { autoResume: true, lean: true }) {
  let current = initial
  return {
    aiGetSettings: vi.fn(async () => current),
    aiSetSettings: vi.fn(async (patch: Partial<typeof initial>) => (current = { ...current, ...patch }))
  }
}

describe('AiSettings (Ayarlar)', () => {
  it('both switches are on by default and say what they do in one sentence', async () => {
    render(<AiSettings bridge={bridge()} />)
    const auto = await screen.findByTestId('ai-auto-resume')
    await vi.waitFor(() => expect(auto).toBeEnabled())
    expect(auto).toBeChecked()
    expect(screen.getByTestId('ai-lean')).toBeChecked()
    expect(screen.getByText('Sıra yapay zekâya gelince kendiliğinden devam ettir')).toBeInTheDocument()
    expect(screen.getByText('Yalın kip (daha az token)')).toBeInTheDocument()
    expect(screen.getByText(/yalnızca hat araçlarını yükler/)).toBeInTheDocument()
  })

  it('one plain sentence warns that "approve everything" means the app\'s lines run unquestioned', async () => {
    render(<AiSettings bridge={bridge()} />)
    expect(await screen.findByTestId('ai-auto-warning')).toHaveTextContent(
      'Yapay zekâ programını "her şeyi kendiliğinden onayla" kipinde çalıştırırsan, bu uygulamanın ona yazdıkları da sorgusuz çalışır.'
    )
  })

  it('a change is sent as a single boolean field', async () => {
    const b = bridge()
    render(<AiSettings bridge={b} />)
    const auto = await screen.findByTestId('ai-auto-resume')
    await vi.waitFor(() => expect(auto).toBeEnabled())
    await userEvent.setup().click(auto)
    expect(b.aiSetSettings).toHaveBeenCalledWith({ autoResume: false })
    await vi.waitFor(() => expect(auto).not.toBeChecked())
    expect(screen.getByTestId('ai-lean')).toBeChecked()
  })
})

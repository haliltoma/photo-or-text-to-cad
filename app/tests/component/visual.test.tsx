// @vitest-environment jsdom
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ReportPanel } from '../../src/renderer/components/ReportPanel'
import { parseVerdictDoc } from '../../src/renderer/state/docParsers'
import type { Doc } from '../../src/renderer/state/useArtifactDoc'
import type { Verdict } from '../../src/renderer/state/runDocs'
import { realBytes, realRunState, realVerdict } from '../fixtures/real'

const verdictDoc = (text = realVerdict()): Doc<Verdict> => {
  const r = parseVerdictDoc(text)
  return r.ok ? { status: 'ready', value: r.value } : { status: 'error', reason: r.reason }
}

let fetched: string[]
const source = {
  artifactContent: async (id: string) => {
    fetched.push(id)
    const b = realBytes('stations', '05-visual_verify', 'attempt-2', 'overview.png')
    return new Uint8Array(b).buffer as ArrayBuffer
  }
}

beforeEach(() => {
  fetched = []
  let n = 0
  vi.stubGlobal(
    'URL',
    Object.assign(URL, { createObjectURL: () => `blob:test/${++n}`, revokeObjectURL: () => {} })
  )
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.setAttribute('open', '')
  }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})
afterEach(() => vi.unstubAllGlobals())

describe('visual verification evidence (real run)', () => {
  it('shows both contact sheets (fetched through the controller, as blobs) and enlarges on click', async () => {
    render(
      <ReportPanel run={realRunState()} station="visual_verify" source={source} verdict={verdictDoc()} />
    )
    const overview = await screen.findByTestId('render-overview-open')
    expect(fetched).toContain('a_4373daa3073b407db861c708') // attempt 2 overview
    expect(fetched).toContain('a_a30534ce6df4410124aadcf9') // attempt 2 section
    const img = within(overview).getByRole('img', { name: /kontak sayfası/i })
    expect(img.getAttribute('src')).toMatch(/^blob:/) // never a daemon URL, never a token in a URL
    const dialog = screen.getByTestId('render-overview-dialog')
    expect(dialog).not.toHaveAttribute('open')
    fireEvent.click(overview)
    expect(dialog).toHaveAttribute('open')
    expect(within(dialog).getByRole('img')).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Kapat' }))
    expect(dialog).not.toHaveAttribute('open')
  })

  it("lists Claude's verdict item by item: ok + note", async () => {
    render(
      <ReportPanel run={realRunState()} station="visual_verify" source={source} verdict={verdictDoc()} />
    )
    await screen.findByTestId('render-overview-open')
    expect(screen.getByTestId('verdict-matches')).toHaveTextContent('Model isteğe benziyor')
    const items = screen.getByTestId('verdict-items').querySelectorAll('li')
    expect(items).toHaveLength(7)
    const shape = screen.getByTestId('verdict-item-shape')
    expect(shape).toHaveTextContent('Genel biçim')
    expect(shape).toHaveTextContent('Uygun')
    expect(shape).toHaveTextContent('L profile clear in the right view')
  })

  it('a "not ok" item and a blocking issue are shown as such; an item Claude skipped is "değerlendirmedi"', async () => {
    const text = JSON.stringify({
      render_id: 'rv_2034f746ec',
      matches: false,
      items: [
        { item: 'shape', ok: false, note: 'flange looks too short' },
        { item: 'proportions', ok: true }
      ],
      issues: [{ what: 'Kanat çok kısa', where: 'sağ görünüm', severity: 'blocking' }]
    })
    render(
      <ReportPanel run={realRunState()} station="visual_verify" source={source} verdict={verdictDoc(text)} />
    )
    await screen.findByTestId('render-overview-open')
    expect(screen.getByTestId('verdict-matches')).toHaveTextContent('Model isteğe benzemiyor')
    expect(screen.getByTestId('verdict-item-shape')).toHaveTextContent('Uygun değil')
    expect(screen.getByTestId('verdict-item-shape')).toHaveTextContent('flange looks too short')
    expect(screen.getByTestId('verdict-item-placement')).toHaveTextContent('Yapay zekâ değerlendirmedi')
    expect(screen.getByTestId('verdict-issues')).toHaveTextContent('Kanat çok kısa')
    expect(screen.getByTestId('verdict-issues')).toHaveTextContent('Engelleyici')
    expect(screen.getByTestId('verdict-issues')).toHaveTextContent('Yeri: sağ görünüm')
  })

  it('says so when the verdict is about another render than the one shown', async () => {
    const text = JSON.stringify({ render_id: 'rv_ffffffffff', matches: true, items: [] })
    render(
      <ReportPanel run={realRunState()} station="visual_verify" source={source} verdict={verdictDoc(text)} />
    )
    await screen.findByTestId('render-overview-open')
    expect(screen.getByTestId('verdict-stale')).toHaveTextContent('başka bir görsel')
  })

  it('without a verdict the images are still there and the verdict area says Claude has not judged yet', async () => {
    render(
      <ReportPanel
        run={realRunState()}
        station="visual_verify"
        source={source}
        verdict={{ status: 'none' }}
      />
    )
    await screen.findByTestId('render-overview-open')
    expect(screen.getByTestId('verdict-none')).toHaveTextContent('Yapay zekâ henüz bir hüküm göndermedi')
  })

  it('a broken verdict file is reported, not thrown', async () => {
    render(
      <ReportPanel
        run={realRunState()}
        station="visual_verify"
        source={source}
        verdict={verdictDoc('{oops')}
      />
    )
    expect(screen.getByTestId('verdict-error')).toHaveTextContent('okunamadı')
  })

  it('an image that fails to load says so', async () => {
    const failing = { artifactContent: () => Promise.reject(new Error('network')) }
    render(
      <ReportPanel run={realRunState()} station="visual_verify" source={failing} verdict={verdictDoc()} />
    )
    await waitFor(() => expect(screen.getAllByText('Görsel yüklenemedi.').length).toBeGreaterThan(0))
  })

  it('other stations show no visual evidence', () => {
    render(
      <ReportPanel run={realRunState()} station="numeric_verify" source={source} verdict={verdictDoc()} />
    )
    expect(screen.queryByTestId('visual-evidence')).toBeNull()
  })

  it('releases the blob URLs when the panel goes away', async () => {
    const revoke = vi.fn()
    URL.revokeObjectURL = revoke
    const { unmount } = render(
      <ReportPanel run={realRunState()} station="visual_verify" source={source} verdict={verdictDoc()} />
    )
    await screen.findByTestId('render-overview-open')
    await act(async () => unmount())
    expect(revoke).toHaveBeenCalled()
  })
})

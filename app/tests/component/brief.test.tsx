// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { BriefPanel } from '../../src/renderer/components/BriefPanel'
import { SummaryPanel } from '../../src/renderer/components/SummaryPanel'
import { parseBrief } from '../../src/renderer/state/designBrief'
import { parseBriefDoc } from '../../src/renderer/state/docParsers'
import { initialRunState } from '../../src/renderer/state/runState'
import type { Doc } from '../../src/renderer/state/useArtifactDoc'
import type { Brief } from '../../src/renderer/state/designBrief'
import { realBrief } from '../fixtures/real'

const ready = (text = realBrief()): Doc<Brief> => {
  const r = parseBriefDoc(text)
  if (!r.ok) throw new Error(r.reason)
  return { status: 'ready', value: r.value }
}

describe('BriefPanel with the real brief', () => {
  it('shows title, summary, placement and purpose', () => {
    render(<BriefPanel doc={ready()} analysis="done" />)
    expect(screen.getByTestId('brief-title')).toHaveTextContent('L braket 60x40x34, M4')
    expect(screen.getByTestId('brief-summary')).toHaveTextContent('60x40 mm tabanlı')
    expect(screen.getByTestId('brief-placement')).toHaveTextContent('Base plate on Z=0')
    expect(screen.getByTestId('brief-purpose')).toHaveTextContent('Raf ya da panel')
  })

  it('shows X, Y, Z with tolerance and the source next to each number', () => {
    render(<BriefPanel doc={ready()} analysis="done" />)
    const size = within(screen.getByTestId('brief-size'))
    expect(size.getByText('X boyutu').closest('.brief-row')).toHaveTextContent('60 mm ± 0,2')
    expect(size.getByText('Z boyutu').closest('.brief-row')).toHaveTextContent('34 mm ± 0,2')
    for (const row of screen.getByTestId('brief-size').querySelectorAll('.brief-row')) {
      if (row.textContent?.includes('hacim')) continue
      expect(row).toHaveTextContent('Kullanıcı')
    }
  })

  it('shows the parameters with their sources', () => {
    render(<BriefPanel doc={ready()} analysis="done" />)
    const row = within(screen.getByTestId('brief-params'))
      .getByText('Deliklerin yan kenardan uzaklığı')
      .closest('.brief-row')!
    expect(row).toHaveTextContent('15 mm ± 0,2')
    expect(row).toHaveTextContent('Kullanıcı')
  })

  it('shows every hole: diameter with source and note, position, axis, through', () => {
    render(<BriefPanel doc={ready()} analysis="done" />)
    const kanat = within(screen.getByTestId('brief-hole-kanat1'))
    expect(kanat.getByText('Ø4,5 mm ± 0,1')).toBeInTheDocument()
    expect(kanat.getByText('Standart')).toBeInTheDocument()
    expect(kanat.getByText('ISO 273 orta geçiş, M4')).toBeInTheDocument()
    expect(kanat.getByText('(15; 0; 22) mm')).toBeInTheDocument()
    expect(kanat.getByText('+Y · boydan boya')).toBeInTheDocument()
    expect(within(screen.getByTestId('brief-hole-taban2')).getByText('−Z · boydan boya')).toBeInTheDocument()
    expect(screen.getByTestId('brief-holes').querySelectorAll('.brief-hole')).toHaveLength(4)
  })

  it('lists the assumptions', () => {
    render(<BriefPanel doc={ready()} analysis="done" />)
    const list = within(screen.getByTestId('brief-assumptions'))
    expect(list.getByText('Delikler M4 geçiş deliği (Ø4,5 mm)')).toBeInTheDocument()
    expect(list.getByText('İç köşede yuvarlatma yok')).toBeInTheDocument()
  })
})

describe('source tags', () => {
  const dim = (source: string, confirmed: boolean) => ({
    value: 5,
    tol: 0.1,
    unit: 'mm',
    source,
    confirmed,
    critical: true
  })
  const withSources = (...d: ReturnType<typeof dim>[]) =>
    JSON.stringify({ title: 't', parameters: d.map((x, i) => ({ name: `p${i}`, label: `P${i}`, dim: x })) })

  it('shows all four sources with icon and text; only an unconfirmed guess is marked as a guess', () => {
    const doc = ready(
      withSources(
        dim('user', true),
        dim('standard', false),
        dim('derived', false),
        dim('inferred', false),
        dim('inferred', true)
      )
    )
    const { container } = render(<BriefPanel doc={doc} analysis="done" />)
    const tags = [...container.querySelectorAll('.src')]
    expect(tags.map((t) => t.textContent)).toEqual([
      'Kullanıcı',
      'Standart',
      'Hesaplandı',
      'Tahmin · onaysız (tahmin ve henüz onaylanmadı)',
      'Tahmin · onaylandı'
    ])
    expect(tags.every((t) => t.querySelector('svg use'))).toBe(true)
    expect(tags.map((t) => t.getAttribute('data-guess'))).toEqual([null, null, null, 'true', null])
  })

  it('an unknown source is flagged, not shown as fact', () => {
    const doc = ready(
      JSON.stringify({ title: 't', parameters: [{ name: 'a', dim: { value: 1, source: 'rumor' } }] })
    )
    render(<BriefPanel doc={doc} analysis="done" />)
    expect(screen.getByText('Kaynak belirtilmemiş')).toBeInTheDocument()
  })
})

describe('BriefPanel states', () => {
  it.each([
    ['idle', 'brief-empty', 'Özet henüz yok'],
    ['working', 'brief-waiting', 'Analiz sürüyor'],
    ['waiting_agent', 'brief-waiting', 'Yapay zekâ özeti hazırlıyor'],
    ['waiting_user', 'brief-waiting', 'Özet senden yanıt bekliyor'],
    ['done', 'brief-empty', 'Özet bulunamadı']
  ] as const)('no document while analysis is %s', (analysis, testid, text) => {
    render(<BriefPanel doc={{ status: 'none' }} analysis={analysis} />)
    expect(screen.getByTestId(testid)).toHaveTextContent(text)
  })

  it('loading shows a status skeleton', () => {
    render(<BriefPanel doc={{ status: 'loading' }} analysis="done" />)
    expect(screen.getByRole('status', { name: 'Tasarım özeti yükleniyor' })).toBeInTheDocument()
  })

  it('a broken file shows its reason and does not crash', () => {
    for (const text of ['{oops', '[]', '{}', 'null']) {
      const r = parseBrief(text)
      const doc: Doc<Brief> = r.ok
        ? { status: 'ready', value: r.brief }
        : { status: 'error', reason: r.reason }
      const { unmount } = render(<BriefPanel doc={doc} analysis="done" />)
      expect(screen.getByTestId('brief-error')).toHaveTextContent('Tasarım özeti')
      unmount()
    }
  })

  it('SummaryPanel derives the waiting state from the analysis station', () => {
    const run = initialRunState('r1')
    const stations = run.stations.map((s) =>
      s.id === 'analysis' ? { ...s, status: 'waiting_agent' as const } : s
    )
    render(<SummaryPanel run={{ ...run, status: 'waiting_agent', stations }} brief={{ status: 'none' }} />)
    expect(screen.getByTestId('brief-waiting')).toHaveTextContent('Yapay zekâ özeti hazırlıyor')
  })
})

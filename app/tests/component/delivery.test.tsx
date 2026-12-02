// @vitest-environment jsdom
import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { DockDone } from '../../src/renderer/components/DockDone'
import { parseDeliveryDoc, parseGeometryDoc } from '../../src/renderer/state/docParsers'
import type { Doc } from '../../src/renderer/state/useArtifactDoc'
import { initialRunState } from '../../src/renderer/state/runState'
import { realDelivery, realGeometry, realRunState } from '../fixtures/real'

const doc = <T,>(r: { ok: true; value: T } | { ok: false; reason: string }): Doc<T> =>
  r.ok ? { status: 'ready', value: r.value } : { status: 'error', reason: r.reason }

function renderDone(over: Partial<Parameters<typeof DockDone>[0]> = {}) {
  const onReveal = vi.fn()
  const onSave = vi.fn()
  const view = render(
    <DockDone
      run={realRunState()}
      cancelled={false}
      onNewRun={() => {}}
      delivery={doc(parseDeliveryDoc(realDelivery()))}
      geometry={doc(parseGeometryDoc(realGeometry()))}
      onReveal={onReveal}
      onSave={onSave}
      {...over}
    />
  )
  return { ...view, onReveal, onSave }
}

describe('delivery panel (real delivery.json)', () => {
  it('lists the four delivered files with name, kind and size', () => {
    renderDone()
    const files = within(screen.getByTestId('delivery-files')).getAllByRole('listitem')
    expect(files).toHaveLength(4)
    const stl = screen.getByTestId('delivery-file-l_braket_60x40x34_m4.stl')
    expect(stl).toHaveTextContent('l_braket_60x40x34_m4.stl')
    expect(stl).toHaveTextContent('STL')
    expect(stl).toHaveTextContent('100,3 KB')
    expect(screen.getByTestId('delivery-file-l_braket_60x40x34_m4.py')).toHaveTextContent('CAD kaynağı')
    expect(screen.getByTestId('delivery-file-l_braket_60x40x34_m4.step')).toHaveTextContent('STEP')
    expect(screen.getByTestId('delivery-file-l_braket_60x40x34_m4.glb')).toHaveTextContent('GLB önizleme')
  })

  it('"Klasörde göster" and "Farklı kaydet…" name the file by artifact id, never by path', () => {
    const { onReveal, onSave } = renderDone()
    const stl = within(screen.getByTestId('delivery-file-l_braket_60x40x34_m4.stl'))
    fireEvent.click(stl.getByRole('button', { name: /klasörde göster/ }))
    fireEvent.click(stl.getByRole('button', { name: /farklı kaydet/ }))
    expect(onReveal).toHaveBeenCalledWith('a_c63c85e4dd9f69791ce28d2e')
    expect(onSave).toHaveBeenCalledWith('a_c63c85e4dd9f69791ce28d2e')
  })

  it('shows the measured size and volume', () => {
    renderDone()
    expect(screen.getByTestId('delivery-size')).toHaveTextContent('60 × 40 × 34 mm')
    expect(screen.getByTestId('delivery-volume')).toHaveTextContent('16 545,53 mm³')
  })

  it('shows the skipped stations with their reasons (they are not hidden)', () => {
    renderDone()
    const list = within(screen.getByTestId('delivery-skipped'))
    expect(screen.getByTestId('skipped-printability')).toHaveTextContent(
      "Basılabilirlik: atlandı — Faz 3'te eklenecek"
    )
    expect(screen.getByTestId('skipped-mesh_prep')).toHaveTextContent(
      'Mesh hazırlığı: atlandı — Yalnızca mesh yolunda çalışır'
    )
    expect(list.getAllByRole('listitem')).toHaveLength(4)
  })

  it('says plainly that nothing passed with a warning', () => {
    renderDone()
    expect(screen.getByTestId('delivery-no-waivers')).toBeInTheDocument()
  })

  it("lists accepted checks with the user's reason and optional-check warnings", () => {
    const text = JSON.stringify({
      files: [],
      stations: [
        {
          id: 'visual_verify',
          status: 'passed_waived',
          skipped_reason: null,
          waivers: [{ check: 'visual.items.cavity', reason: 'Kesit gerekmiyor' }],
          warnings: [{ check: 'wall.min', label: 'Duvar kalınlığı', message: 'ölçülemedi' }]
        }
      ]
    })
    renderDone({ delivery: doc(parseDeliveryDoc(text)) })
    const list = screen.getByTestId('delivery-accepted')
    expect(list).toHaveTextContent(
      'Görsel doğrulama · visual.items.cavity kabul edildi. Gerekçe: Kesit gerekmiyor'
    )
    expect(list).toHaveTextContent('Duvar kalınlığı: ölçülemedi')
  })

  it('a delivery report that could not be read says so; the line summary is still there', () => {
    renderDone({ delivery: { status: 'error', reason: 'Teslim raporu okunamadı.' } })
    expect(screen.getByRole('alert')).toHaveTextContent('Teslim raporu okunamadı.')
    expect(screen.getByText('Teslime hazır')).toBeInTheDocument()
  })

  it('falls back to the plain artifact list when the run has no delivery report', () => {
    renderDone({ run: initialRunState('r9'), delivery: { status: 'none' }, geometry: { status: 'none' } })
    expect(screen.queryByTestId('delivery')).toBeNull()
  })

  it('skipped reasons also come from the run when the report is not loaded yet', () => {
    renderDone({ delivery: { status: 'loading' } })
    expect(screen.getByTestId('skipped-slice')).toHaveTextContent("Dilimleme: atlandı — Faz 3'te eklenecek")
  })
})

// @vitest-environment jsdom
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { LinePanel } from '../../src/renderer/components/LinePanel'
import { initialRunState, runReducer } from '../../src/renderer/state/runState'
import { pendingDecision, rerunNeeded } from '../../src/renderer/state/selectors'
import { at, check, ev, haltedRun, resetSeq } from '../helpers'
import type { Question } from '../../src/renderer/api'
import { DecisionTag } from '../../src/renderer/components/DecisionTag'
import { DockRerun } from '../../src/renderer/components/DockRerun'
import { FeedbackQuestion } from '../../src/renderer/components/FeedbackQuestion'
import { PrinterPicker } from '../../src/renderer/components/PrinterPicker'
import { FeedbackView, PrintabilityView, SliceView } from '../../src/renderer/components/PrintReports'
import { QuestionForm } from '../../src/renderer/components/QuestionForm'
import { SetupQuestion } from '../../src/renderer/components/SetupQuestion'
import { SlicerProgress, SlicerSection } from '../../src/renderer/components/SlicerSetup'
import type { AppController } from '../../src/renderer/state/controller'
import { parseFeedback, parsePrintability, parseSliceDoc } from '../../src/renderer/state/printDocs'
import { type PrintState, initialPrintState } from '../../src/renderer/state/printService'
import { slicerView } from '../../src/renderer/state/slicerFlow'
import type { Doc } from '../../src/renderer/state/useArtifactDoc'

// ---------------------------------------------------------------------------------------- picker

type Item = { vendor: string; name: string; compat: 'yes' | 'unknown' | null }
const MACHINES: Item[] = [
  { vendor: 'Prusa', name: 'Prusa MK4S 0.4 nozzle', compat: null },
  { vendor: 'BBL', name: 'Bambu Lab X1 Carbon 0.4 nozzle', compat: null }
]
const FILAMENTS: Item[] = [
  { vendor: 'Generic', name: 'Generic PETG', compat: 'yes' },
  { vendor: 'Generic', name: 'Generic PLA', compat: 'yes' },
  { vendor: 'BBL', name: 'Bambu PLA Basic', compat: 'unknown' }
]
const PROCESSES: Item[] = [{ vendor: 'Prusa', name: '0.20mm SPEED @MK4S 0.4', compat: 'yes' }]

function fakeService(over: { search?: ReturnType<typeof vi.fn>; plates?: number } = {}) {
  const plates = Array.from({ length: over.plates ?? 2 }, (_, i) => ({
    plate: ['Textured PEI Plate', 'High Temp Plate'][i]!,
    temp_c: [70, 90][i]!,
    initial_layer_c: [70, 85][i]!,
    source: 'x',
    level: 'profile'
  }))
  return {
    searchProfiles:
      over.search ??
      vi.fn(async (q: { kind: string; q?: string }) => ({
        kind: q.kind,
        count: 0,
        limit: 20,
        items: (q.kind === 'machine' ? MACHINES : q.kind === 'filament' ? FILAMENTS : PROCESSES).filter(
          (i) => !q.q || i.name.toLowerCase().includes(q.q.toLowerCase())
        )
      })),
    resolve: vi.fn(async () => ({
      limits: {
        build_volume_mm: [250, 210, 220],
        nozzle_diameter_mm: 0.4,
        line_width_mm: 0.45,
        layer_height_mm: 0.2,
        bed_type: null
      },
      temperatures: {
        nozzle_c: 240,
        nozzle_initial_c: 245,
        plate: 'x',
        bed_c: 70,
        bed_initial_c: 70,
        filament_type: 'PETG',
        material: 'PETG',
        warnings: []
      },
      bed: { bed_type: plates.length === 1 ? plates[0]!.plate : null, reason: 'r', options: plates }
    })),
    saveSetup: vi.fn(async () => ({ setup: {} }))
  }
}

describe('printer picker', () => {
  it('waits for the slicer: no list, an honest line', () => {
    const s = fakeService()
    render(<PrinterPicker service={s as never} initial={null} slicerReady={false} />)
    expect(screen.getByTestId('pp-wait')).toHaveTextContent(
      'Yazıcı listesi, dilimleyici hazır olunca açılır.'
    )
    expect(s.searchProfiles).not.toHaveBeenCalled()
    expect(screen.getByTestId('pp-save')).toBeDisabled()
  })

  it('filters while typing, then lists compatible filaments grouped, unknown ones apart and explained', async () => {
    const user = userEvent.setup()
    const s = fakeService()
    render(<PrinterPicker service={s as never} initial={null} slicerReady />)
    expect(await screen.findAllByTestId('pp-machine-item')).toHaveLength(2)
    await user.type(screen.getByTestId('pp-search'), 'prusa')
    await waitFor(() => expect(screen.getAllByTestId('pp-machine-item')).toHaveLength(1))
    expect(s.searchProfiles).toHaveBeenLastCalledWith({ kind: 'machine', q: 'prusa', limit: 30 })
    await user.click(screen.getByTestId('pp-machine-item'))
    // the filament and quality lists are asked for THIS machine only
    await waitFor(() =>
      expect(s.searchProfiles).toHaveBeenCalledWith({
        kind: 'filament',
        machine: 'Prusa/Prusa MK4S 0.4 nozzle',
        limit: 100
      })
    )
    const list = await screen.findByTestId('pp-filaments')
    expect(within(list).getByRole('group', { name: 'PETG' })).toBeInTheDocument()
    expect(within(list).getByRole('group', { name: 'PLA' })).not.toHaveTextContent('Bambu')
    const unknown = screen.getByTestId('pp-unknown')
    expect(unknown).toHaveTextContent('Uyumluluğu bilinmeyenler')
    expect(unknown).toHaveTextContent('Bambu PLA Basic')
  })

  it('save needs every choice; two plates must be picked, a single one is taken', async () => {
    const user = userEvent.setup()
    const s = fakeService({ plates: 2 })
    render(<PrinterPicker service={s as never} initial={null} slicerReady />)
    await user.click((await screen.findAllByTestId('pp-machine-item'))[0]!)
    await user.click((await screen.findAllByTestId('pp-filament-item'))[0]!)
    await user.click((await screen.findAllByTestId('pp-process-item'))[0]!)
    expect(await screen.findAllByTestId('pp-plate-item')).toHaveLength(2)
    expect(screen.getByTestId('pp-save')).toBeDisabled()
    await user.click(screen.getByRole('radio', { name: /High Temp Plate/ }))
    await waitFor(() => expect(screen.getByTestId('pp-save')).toBeEnabled())
    expect(screen.getByTestId('pp-summary')).toHaveTextContent('250 × 210 × 220 mm')
    await user.click(screen.getByTestId('pp-save'))
    expect(s.saveSetup).toHaveBeenCalledWith({
      machine: { vendor: 'Prusa', name: 'Prusa MK4S 0.4 nozzle' },
      filament: { vendor: 'Generic', name: 'Generic PLA' }, // PLA is listed before PETG
      process: { vendor: 'Prusa', name: '0.20mm SPEED @MK4S 0.4' },
      bed_type: 'High Temp Plate'
    })
  })

  it('a daemon without a ready slicer (409) is explained, not a crash', async () => {
    const { ApiError } = await import('../../src/renderer/api')
    const search = vi.fn(async () => {
      throw new ApiError(409, 'slicer_not_ready', 'x')
    })
    render(<PrinterPicker service={fakeService({ search }) as never} initial={null} slicerReady />)
    expect(await screen.findByRole('alert')).toHaveTextContent('dilimleyici hazır olunca')
  })
})

// ---------------------------------------------------------------------------------------- setup card

const CARD = [
  'Önerilen baskı kurulumu (henüz onaylanmadı):',
  '- Yazıcı: Prusa MK4S 0.4 nozzle (Prusa)',
  '- Nozül: 0,4 mm',
  '- Tabla hacmi: 250 x 210 x 220 mm',
  '- Filament: Generic PETG (Generic)',
  '- Süreç: 0.20mm SPEED (katman 0,2 mm)',
  '- Tabla tipi: Cool Plate',
  '- Nozül sıcaklığı: 240 °C',
  '- Tabla sıcaklığı (Cool Plate): 45 °C',
  'Uyarı: Tabla 45 °C; PETG için alışılmış 70–90 °C.',
  '',
  'Bu kurulumla devam edilsin mi?'
].join('\n')

const fakeController = () =>
  ({
    print: { getState: () => initialPrintState, subscribe: () => () => {}, view: () => slicerView(null) },
    inform: vi.fn(),
    rerun: vi.fn()
  }) as unknown as AppController

describe('print-setup question', () => {
  const q: Question = { id: 'print_setup_ab12cd34', text: CARD, options: ['Onayla'], unit: null }
  it('shows the card as numbers with the plausibility warning in front, and answers "Onayla"', async () => {
    const user = userEvent.setup()
    const onAnswer = vi.fn(async () => true)
    render(
      <SetupQuestion
        station="printability"
        question={q}
        enabled
        controller={fakeController()}
        onAnswer={onAnswer}
      />
    )
    expect(screen.getByTestId('decision-tag')).toHaveTextContent('Senin kararın')
    const sum = screen.getByTestId('setup-card-summary')
    expect(within(sum).getByText('Prusa MK4S 0.4 nozzle (Prusa)')).toBeInTheDocument()
    expect(sum).toHaveTextContent('250 × 210 × 220 mm')
    expect(screen.getByTestId('setup-card-summary-warnings')).toHaveTextContent(
      'Tabla 45 °C; PETG için alışılmış 70–90 °C.'
    )
    await user.click(screen.getByTestId('setup-approve'))
    expect(onAnswer).toHaveBeenCalledWith({ print_setup_ab12cd34: 'Onayla' })
  })
  it('renders nothing for text that is not a card (the generic form takes over elsewhere)', () => {
    const { container } = render(
      <SetupQuestion
        station="printability"
        question={{ ...q, text: 'serbest metin' }}
        enabled
        controller={fakeController()}
        onAnswer={vi.fn()}
      />
    )
    expect(container).toBeEmptyDOMElement()
  })
})

// ---------------------------------------------------------------------------------------- feedback

describe('feedback question', () => {
  const q: Question = {
    id: 'feedback.r1.abc123',
    text: 'Özet.\n\nÖneriler:\n1. Yönü değiştirin. Destek var. Destek 2,1 cm³ -> 0.\n2. Katmanı artırın.\n\nNe yapalım?',
    options: ['Böyle bas', 'Önerileri uygula: 1, 2', 'Durdur'],
    unit: null
  }
  it('selection builds the daemon answer; nothing selected explains itself instead of sending', async () => {
    const user = userEvent.setup()
    const onAnswer = vi.fn(async () => true)
    render(<FeedbackQuestion station="feedback" question={q} report={null} enabled onAnswer={onAnswer} />)
    expect(screen.getAllByTestId('feedback-item')).toHaveLength(2)
    expect(screen.getByTestId('decision-tag')).toBeInTheDocument()
    await user.click(screen.getByTestId('feedback-apply'))
    expect(onAnswer).not.toHaveBeenCalled()
    expect(screen.getByTestId('feedback-hint')).toHaveTextContent('en az bir öneri')
    await user.click(screen.getByTestId('feedback-pick-2'))
    await user.click(screen.getByTestId('feedback-pick-1'))
    expect(screen.getByTestId('feedback-apply')).toHaveTextContent('Seçilenleri uygula (2)')
    await user.click(screen.getByTestId('feedback-apply'))
    expect(onAnswer).toHaveBeenCalledWith({ 'feedback.r1.abc123': 'Önerileri uygula: 1, 2' })
  })
  it('"Böyle bas" and "Durdur" answer at once', async () => {
    const user = userEvent.setup()
    const onAnswer = vi.fn(async () => true)
    const { unmount } = render(
      <FeedbackQuestion station="feedback" question={q} report={null} enabled onAnswer={onAnswer} />
    )
    await user.click(screen.getByTestId('feedback-accept'))
    expect(onAnswer).toHaveBeenLastCalledWith({ 'feedback.r1.abc123': 'Böyle bas' })
    unmount()
    render(<FeedbackQuestion station="feedback" question={q} report={null} enabled onAnswer={onAnswer} />)
    await user.click(screen.getByTestId('feedback-stop'))
    expect(onAnswer).toHaveBeenLastCalledWith({ 'feedback.r1.abc123': 'Durdur' })
  })
  it('after three rounds there are no checkboxes and no apply button', () => {
    render(
      <FeedbackQuestion
        station="feedback"
        question={{ ...q, options: ['Böyle bas', 'Durdur'] }}
        report={null}
        enabled
        onAnswer={vi.fn()}
      />
    )
    expect(screen.queryByTestId('feedback-apply')).toBeNull()
    expect(screen.queryByTestId('feedback-pick-1')).toBeNull()
  })
})

describe('re-run needed (after "apply")', () => {
  it('is calm, not an alert, and restarts from the right station with one click', async () => {
    const user = userEvent.setup()
    const onRerun = vi.fn(async () => true)
    render(<DockRerun station="printability" enabled onRerun={onRerun} />)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByTestId('rerun-info')).toHaveTextContent(
      'Yön değişti; basılabilirlik yeniden denetleniyor.'
    )
    await user.click(screen.getByTestId('feedback-rerun'))
    expect(onRerun).toHaveBeenCalledWith('printability')
  })
})

describe('decision mark', () => {
  it('is text plus an icon, and the plain question form carries it only for decisions', () => {
    const { unmount } = render(<DecisionTag />)
    expect(screen.getByText('Senin kararın')).toBeInTheDocument()
    unmount()
    const plain: Question = { id: 'wall_mm', text: 'Duvar?', options: [], unit: 'mm' }
    const { unmount: u2 } = render(
      <QuestionForm station="analysis" questions={[plain]} enabled onSubmit={vi.fn()} onInvalid={vi.fn()} />
    )
    expect(screen.queryByTestId('decision-tag')).toBeNull()
    u2()
    render(
      <QuestionForm
        station="analysis"
        questions={[{ ...plain, id: 'brief.approve.1' }]}
        enabled
        onSubmit={vi.fn()}
        onInvalid={vi.fn()}
      />
    )
    expect(screen.getByTestId('decision-tag')).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------------------- reports

const ready = <T,>(value: T): Doc<T> => ({ status: 'ready', value })

describe('reports never crash on damaged files', () => {
  const noop = () => {}
  it('error and loading states become a message / a skeleton', () => {
    const { unmount } = render(
      <PrintabilityView doc={{ status: 'error', reason: 'x' }} focusId={null} onFocus={noop} />
    )
    expect(screen.getByTestId('print-doc-error')).toHaveTextContent('Basılabilirlik raporu okunamadı.')
    unmount()
    render(<SliceView doc={{ status: 'loading' }} />)
    expect(screen.getByRole('status')).toBeInTheDocument()
  })
  it('a minimal printability report still renders (no findings, no table)', () => {
    const r = parsePrintability(
      JSON.stringify({ chosen: { rpy_deg: [0, 0, 0], label: 'Düz', height_mm: 5 } })
    )!
    render(<PrintabilityView doc={ready(r)} focusId={null} onFocus={noop} />)
    expect(screen.getByTestId('printability-verdict')).toHaveTextContent('sorun bulunmadı')
    expect(screen.queryByTestId('orientation-table')).toBeNull()
  })
  it('findings show number, threshold, its source, approximate flag; "show on model" only with a place', async () => {
    const user = userEvent.setup()
    const onFocus = vi.fn()
    const r = parsePrintability(
      JSON.stringify({
        chosen: { rpy_deg: [0, 0, 0], label: 'Düz', height_mm: 5 },
        limits: {
          line_width_mm: 0.45,
          nozzle_diameter_mm: 0.4,
          layer_height_mm: 0.2,
          build_volume_mm: [250, 210, 220]
        },
        findings: [
          { id: 'i', kind: 'bed_contact', severity: 'info', message: 'Temas yeterli.' },
          {
            id: 'w',
            kind: 'thin_wall',
            severity: 'warning',
            value: 0.4,
            threshold: 0.45,
            unit: 'mm',
            message: 'İnce duvar.',
            approximate: true,
            regions: [{ center: [0, 0, 0], size: [1, 1, 1] }]
          },
          { id: 'b', kind: 'build_volume', severity: 'blocking', message: 'Sığmıyor.' }
        ],
        overrides: { enable_support: 1 },
        override_reasons: { enable_support: 'Destek açılacak: 12 mm’lik sarkma.' }
      })
    )!
    render(<PrintabilityView doc={ready(r)} focusId={null} onFocus={onFocus} />)
    expect(screen.getAllByTestId('finding-severity').map((e) => e.textContent)).toEqual([
      'Engel',
      'Uyarı',
      'Bilgi'
    ])
    const w = screen.getByTestId('finding-w')
    expect(w).toHaveTextContent('0,40 mm')
    expect(w).toHaveTextContent('yazıcınızın hat genişliği 0,45 mm')
    expect(within(w).getByTestId('finding-approx')).toBeInTheDocument()
    expect(screen.queryByTestId('finding-focus-b')).toBeNull()
    await user.click(screen.getByTestId('finding-focus-w'))
    expect(onFocus).toHaveBeenCalledWith('w')
    expect(screen.getByTestId('applied-settings')).toHaveTextContent('destek: açık')
    expect(screen.getByTestId('applied-settings')).toHaveTextContent('Destek açılacak')
  })
  it('a slice report shows time, filament, support and the mismatch table when the G-code disagrees', () => {
    const d = parseSliceDoc(
      JSON.stringify({
        report: {
          print_time_s: 4320,
          filament_mm: 5200,
          filament_g: 15.5,
          layers: 200,
          support_used: true,
          support_filament_mm: 624,
          effective: { nozzle_temperature: 230, nozzle_temperature_initial_layer: 235, bed_temperature: 70 }
        },
        slicer_version: '2.5.3',
        layer_height_mm: 0.2,
        verified: false,
        mismatches: [{ key: 'nozzle_temperature', expected: 240, actual: 230 }]
      })
    )!
    render(<SliceView doc={ready(d)} />)
    expect(screen.getByTestId('slice-time')).toHaveTextContent('1 sa 12 dk')
    expect(screen.getByTestId('slice-filament')).toHaveTextContent('5,2 m (15,5 g)')
    expect(screen.getByTestId('slice-support')).toHaveTextContent("var, filamentin %12'si")
    expect(screen.getByTestId('slice-nozzle')).toHaveTextContent('230 °C (ilk katman 235 °C)')
    expect(screen.getByTestId('verify-table')).toHaveTextContent('240')
    expect(screen.getByTestId('slice-verify')).toHaveAttribute('data-verified', 'false')
  })
  it('the feedback list in the report is read-only', () => {
    const f = parseFeedback(
      JSON.stringify({
        print_time_s: 1,
        summary: 'S',
        suggestions: [{ id: 'a', kind: 'design', title: 'T', why: 'W', effect: 'E' }]
      })
    )!
    render(<FeedbackView doc={ready(f)} />)
    expect(screen.getByTestId('feedback-view')).toHaveTextContent('T')
    expect(screen.queryByRole('checkbox')).toBeNull()
  })
})

// ---------------------------------------------------------------------------------------- slicer section

describe('slicer set-up screen', () => {
  const status = (job: object, active: string | null = null) =>
    ({
      ready: active !== null,
      slicer: { active, previous: null, installed: [], last_smoke: null, known_bad: {}, warnings: [] },
      update: { checked: false, update_available: null, latest: null, error: null, at: null },
      update_job: {
        state: 'idle',
        message: '',
        progress: null,
        started_at: null,
        finished_at: null,
        result: null,
        ...job
      }
    }) as never
  const state = (over: Partial<PrintState> = {}): PrintState => ({
    ...initialPrintState,
    support: 'yes',
    ...over
  })
  const section = (
    view: ReturnType<typeof slicerView>,
    print: PrintState,
    fns: Partial<Record<'onInstall' | 'onCheck' | 'onAuto', () => void>> = {}
  ) =>
    render(
      <SlicerSection
        view={view}
        print={print}
        now={0}
        onInstall={fns.onInstall ?? vi.fn()}
        onCheck={fns.onCheck ?? vi.fn()}
        onAuto={fns.onAuto ?? vi.fn()}
      />
    )

  it('progress: a percent while downloading, an unknown-length bar with elapsed time otherwise', () => {
    const { rerender } = render(
      <SlicerProgress
        view={slicerView(status({ state: 'running', progress: 0.42, started_at: 0 }), 5)}
        now={0}
      />
    )
    expect(screen.getByTestId('slicer-stage-text')).toHaveTextContent('İndiriliyor %42')
    expect(screen.getByTestId('slicer-bar')).toHaveAttribute('value', '42')
    rerender(
      <SlicerProgress
        view={slicerView(status({ state: 'running', progress: null, started_at: 0 }), 65)}
        now={0}
      />
    )
    expect(screen.getByTestId('slicer-stage-text')).toHaveTextContent('Hazırlanıyor')
    expect(screen.getByTestId('slicer-bar')).not.toHaveAttribute('value')
    expect(screen.getByTestId('slicer-progress')).toHaveTextContent('1 dk 05 sn')
    rerender(
      <SlicerProgress
        view={slicerView(status({ state: 'running', progress: 1, started_at: 0 }), 70)}
        now={0}
      />
    )
    expect(screen.getByTestId('slicer-stage-text')).toHaveTextContent('Doğrulanıyor ve deneme dilimi')
  })
  it('failure: plain words, a retry button, the daemon\'s sentence only behind "Ayrıntı"', async () => {
    const user = userEvent.setup()
    const onInstall = vi.fn()
    section(
      slicerView(
        status({
          state: 'failed',
          message: 'x',
          result: { ok: false, error: 'URLError: nodename nor servname' }
        })
      ),
      state(),
      { onInstall }
    )
    const fail = screen.getByTestId('slicer-failure')
    expect(fail).toHaveTextContent('İnternete ulaşılamadı.')
    expect(fail).not.toHaveTextContent('URLError')
    await user.click(screen.getByRole('button', { name: 'Ayrıntı' }))
    expect(fail).toHaveTextContent('URLError')
    await user.click(screen.getByTestId('slicer-retry'))
    expect(onInstall).toHaveBeenCalled()
  })
  it('ready: version, previous version, last trial; check now; auto switch', async () => {
    const user = userEvent.setup()
    const onAuto = vi.fn()
    const onCheck = vi.fn()
    const s = status({}, '2.6.0')
    ;(s as { slicer: { previous: string; last_smoke: object } }).slicer.previous = '2.5.3'
    ;(s as { slicer: { last_smoke: object } }).slicer.last_smoke = {
      version: '2.6.0',
      at: '2026-12-02T08:00:00+00:00',
      ok: true
    }
    section(slicerView(s), state({ status: s }), { onAuto, onCheck })
    expect(screen.getByTestId('slicer-active')).toHaveTextContent('2.6.0')
    expect(screen.getByTestId('slicer-previous')).toHaveTextContent('2.5.3')
    expect(screen.getByTestId('slicer-smoke')).toHaveTextContent('başarılı')
    expect(screen.getByTestId('slicer-rollback')).toBeDisabled() // honest: no daemon endpoint for it yet
    await user.click(screen.getByTestId('slicer-check'))
    expect(onCheck).toHaveBeenCalled()
    await user.click(screen.getByTestId('slicer-auto'))
    expect(onAuto).toHaveBeenCalledWith(false)
  })
  it('missing slicer offers an install button; a daemon without printing says so', async () => {
    const user = userEvent.setup()
    const onInstall = vi.fn()
    const { unmount } = section(slicerView(status({})), state(), { onInstall })
    await user.click(screen.getByTestId('slicer-install'))
    expect(onInstall).toHaveBeenCalled()
    unmount()
    section({ ...slicerView(null), phase: 'unavailable' }, state({ support: 'no' }))
    expect(screen.getByTestId('slicer-section')).toHaveTextContent('Bu çekirdek baskı özelliğini sunmuyor.')
  })
})

// ---------------------------------------------------------------------------------------- deliberate stop

describe('after "apply" the stop is calm everywhere', () => {
  function stopped(station: 'feedback' | 'numeric_verify', checkId: string) {
    resetSeq()
    let st = initialRunState('r1')
    for (const event of [
      ev('station_started', { station, attempt: 1, payload: { revision: 9 }, at: at(1) }),
      ev('station_finished', { station, attempt: 1, payload: { status: 'failed', revision: 10 }, at: at(2) }),
      ev('run_status', { payload: { status: 'halted', revision: 10 } })
    ])
      st = runReducer(st, { type: 'event', event })
    return runReducer(st, {
      type: 'detail',
      run: haltedRun(
        station,
        [check({ id: checkId, status: 'failed', fix_station: 'printability', label: 'x' })],
        10
      )
    })
  }
  it('feedback.rerun is recognised and its station is shown as waiting, not as failed', () => {
    const run = stopped('feedback', 'feedback.rerun')
    expect(rerunNeeded(run)).toBe('printability')
    render(<LinePanel run={run} selected={null} onSelect={() => {}} flash={null} />)
    const row = screen.getByTestId('station-feedback')
    expect(row).toHaveAttribute('data-calm', 'rerun')
    expect(row).toHaveAttribute('data-status', 'waiting_user')
    expect(row).toHaveTextContent('Yeniden çalıştırma gerekiyor')
    expect(row).not.toHaveTextContent('Kaldı')
  })
  it('any other failed check stays a failure', () => {
    const run = stopped('numeric_verify', 'hole.2.position')
    expect(rerunNeeded(run)).toBeNull()
    render(<LinePanel run={run} selected={null} onSelect={() => {}} flash={null} />)
    expect(screen.getByTestId('station-numeric_verify')).toHaveAttribute('data-status', 'failed')
  })
  it('a plain running run claims no decision', () => {
    expect(pendingDecision(initialRunState('r1'))).toBeNull()
  })
  it('an open decision question is found; an information question is not', () => {
    const waiting = (qid: string) => {
      resetSeq()
      let st = initialRunState('r1')
      for (const event of [
        ev('station_started', { station: 'printability', attempt: 1, payload: { revision: 9 }, at: at(1) }),
        ev('station_finished', {
          station: 'printability',
          attempt: 1,
          payload: { status: 'waiting_user', revision: 10 },
          at: at(2)
        }),
        ev('run_status', { payload: { status: 'waiting_user', revision: 10 } })
      ])
        st = runReducer(st, { type: 'event', event })
      const snap = haltedRun('printability', [], 10)
      const stations = snap.stations.map((x) =>
        x.id === 'printability'
          ? {
              ...x,
              status: 'waiting_user' as const,
              attempts: [
                {
                  ...x.attempts[0]!,
                  status: 'waiting_user' as const,
                  gate: null,
                  questions: [{ id: qid, text: 't', options: [], unit: null }]
                }
              ]
            }
          : x
      )
      return runReducer(st, { type: 'detail', run: { ...snap, status: 'waiting_user', stations } })
    }
    expect(pendingDecision(waiting('print_setup_ab12'))?.question.id).toBe('print_setup_ab12')
    expect(pendingDecision(waiting('printability.orientation'))).toBeNull()
  })
})

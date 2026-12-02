import { describe, expect, it } from 'vitest'
import type { Finding, PrintStatus, Question } from '../../src/renderer/api'
import { isDecisionQuestion } from '../../src/renderer/state/decisions'
import { applyAnswer, feedbackAsk } from '../../src/renderer/state/feedbackAsk'
import {
  groupFindings,
  measuredText,
  sortFindings,
  thresholdSource,
  verdictOf
} from '../../src/renderer/state/printFindings'
import {
  formatFilament,
  formatPercent,
  formatPrintTime,
  formatTemp,
  settingLabel,
  settingValue
} from '../../src/renderer/state/printFormat'
import {
  parseFeedback,
  parseHeatmap,
  parsePrintability,
  parseSliceDoc
} from '../../src/renderer/state/printDocs'
import { parseSetupCard } from '../../src/renderer/state/setupCard'
import {
  groupFilaments,
  machineShortName,
  printerBadge,
  summaryFromCard,
  summaryRows
} from '../../src/renderer/state/setupSummary'
import { classifyFailure, slicerLine, slicerView } from '../../src/renderer/state/slicerFlow'
import { pendingDecision } from '../../src/renderer/state/selectors'
import { initialRunState } from '../../src/renderer/state/runState'

const finding = (over: Partial<Finding> & { id: string }): Finding => ({
  kind: 'overhang',
  severity: 'info',
  value: null,
  threshold: null,
  unit: null,
  regions: [],
  message: 'm',
  suggestion_ids: [],
  method: 'mesh normals',
  approximate: false,
  ...over
})

describe('formatting of times, amounts and temperatures (Turkish, human readable)', () => {
  it('print time reads like a person says it', () => {
    expect(formatPrintTime(4320)).toBe('1 sa 12 dk')
    expect(formatPrintTime(2700)).toBe('45 dk')
    expect(formatPrintTime(7200)).toBe('2 sa')
    expect(formatPrintTime(40)).toBe('40 sn')
    expect(formatPrintTime(59.6)).toBe('1 dk')
    expect(formatPrintTime(null)).toBe('—')
    expect(formatPrintTime(Number.NaN)).toBe('—')
  })
  it('filament in metres and grams, with a decimal comma', () => {
    expect(formatFilament(5200, 15.5)).toBe('5,2 m (15,5 g)')
    expect(formatFilament(12345, null)).toBe('12,35 m')
    expect(formatFilament(null, 3)).toBe('3 g')
    expect(formatFilament(null, null)).toBe('—')
  })
  it('percent and temperatures', () => {
    expect(formatPercent(0.124)).toBe('%12')
    expect(formatTemp(240, 245)).toBe('240 °C (ilk katman 245 °C)')
    expect(formatTemp(70, 70)).toBe('70 °C')
    expect(formatTemp(null)).toBe('tanımsız')
  })
  it('settings get words, not keys', () => {
    expect(settingLabel('enable_support')).toBe('destek')
    expect(settingValue('enable_support', 1)).toBe('açık')
    expect(settingValue('enable_support', '0')).toBe('kapalı')
    expect(settingValue('layer_height', 0.28)).toBe('0,28')
    expect(settingLabel('unknown_key')).toBe('unknown_key')
  })
})

describe('findings: order, groups, numbers and where the threshold comes from', () => {
  const list = [
    finding({ id: 'a', severity: 'info' }),
    finding({ id: 'b', severity: 'warning' }),
    finding({ id: 'c', severity: 'blocking' }),
    finding({ id: 'd', severity: 'needs_setting' }),
    finding({ id: 'e', severity: 'warning' })
  ]
  it('most serious first, stable inside one severity', () => {
    expect(sortFindings(list).map((f) => f.id)).toEqual(['c', 'd', 'b', 'e', 'a'])
  })
  it('groups in severity order and leaves empty groups out', () => {
    expect(groupFindings(list).map((g) => [g.severity, g.findings.length])).toEqual([
      ['blocking', 1],
      ['needs_setting', 1],
      ['warning', 2],
      ['info', 1]
    ])
    expect(groupFindings([])).toEqual([])
  })
  it('the verdict names the worst thing', () => {
    expect(verdictOf(list).tone).toBe('failed')
    expect(verdictOf(list.slice(3, 4)).tone).toBe('waiting')
    expect(verdictOf([list[1]!]).tone).toBe('warn')
    expect(verdictOf([list[0]!]).tone).toBe('passed')
    expect(verdictOf([]).text).toContain('sorun bulunmadı')
  })
  it('short lengths keep two decimals; areas and big numbers do not', () => {
    expect(measuredText(finding({ id: 'x', value: 0.4, unit: 'mm' }))).toBe('0,40 mm')
    expect(measuredText(finding({ id: 'x', value: 312, unit: 'mm²' }))).toBe('312 mm²')
    expect(measuredText(finding({ id: 'x', value: null }))).toBeNull()
  })
  it('the threshold source is the printer, not a magic number', () => {
    const report = parsePrintability(
      JSON.stringify({
        chosen: { rpy_deg: [0, 0, 0], label: 'x', height_mm: 1 },
        limits: {
          build_volume_mm: [250, 210, 220],
          line_width_mm: 0.45,
          nozzle_diameter_mm: 0.4,
          layer_height_mm: 0.2
        },
        calibration: { measured: false }
      })
    )!
    expect(thresholdSource(finding({ id: 't', kind: 'thin_wall', threshold: 0.45 }), report)).toBe(
      'yazıcınızın hat genişliği 0,45 mm'
    )
    expect(thresholdSource(finding({ id: 'o', kind: 'overhang', threshold: 8 }), report)).toContain(
      'ölçülmedi'
    )
    expect(thresholdSource(finding({ id: 'b', kind: 'build_volume', threshold: 250 }), report)).toContain(
      '250'
    )
    expect(thresholdSource(finding({ id: 'n', threshold: null }), report)).toBeNull()
  })
})

describe('documents: damaged, truncated or older files never throw', () => {
  const bad = ['', 'not json', '{', '[]', 'null', '"x"', '{"chosen": 3}', '{"report": []}']
  it('every reader answers null', () => {
    for (const text of bad) {
      expect(parsePrintability(text)).toBeNull()
      expect(parseSliceDoc(text)).toBeNull()
      expect(parseFeedback(text)).toBeNull()
    }
    expect(parseHeatmap('{}')).toBeNull()
    expect(parseHeatmap('nope')).toBeNull()
  })
  it('missing parts degrade to empty, wrong parts are dropped', () => {
    const r = parsePrintability(
      JSON.stringify({
        chosen: { rpy_deg: [0, 0, 0], label: 'Düz' },
        findings: [
          { id: 'ok', message: 'x', severity: 'weird', regions: [{ center: [1, 2], size: [1, 1, 1] }, 7] },
          5,
          { nope: true }
        ],
        orientations: ['x'],
        overrides: 'bad'
      })
    )!
    expect(r.findings).toHaveLength(1)
    expect(r.findings[0]!.severity).toBe('info')
    expect(r.findings[0]!.regions).toEqual([])
    expect(r.orientations).toEqual([])
    expect(r.overrides).toEqual({})
    expect(r.limits.build_volume_mm).toEqual([0, 0, 0])
  })
  it('a slice report needs its time; the rest has defaults', () => {
    const d = parseSliceDoc(JSON.stringify({ report: { print_time_s: 100 } }))!
    expect(d.report.layers).toBe(0)
    expect(d.verified).toBe(false)
    expect(d.mismatches).toEqual([])
  })
  it('a heat map keeps only findings that have regions', () => {
    const h = parseHeatmap(
      JSON.stringify({
        orientation: { label: 'L', rpy_deg: [90, 0, 0] },
        findings: [
          {
            id: 'a',
            kind: 'overhang',
            severity: 'warning',
            message: 'x',
            regions: [{ center: [0, 0, 0], size: [1, 2, 3] }]
          },
          { id: 'b', regions: [] }
        ]
      })
    )!
    expect(h.findings.map((f) => f.id)).toEqual(['a'])
    expect(h.orientation.rpyDeg).toEqual([90, 0, 0])
  })
})

describe('the setup card text', () => {
  const text = [
    'Önerilen baskı kurulumu (henüz onaylanmadı):',
    '- Yazıcı: Prusa MK4S 0.4 nozzle (Prusa)',
    '- Nozül: 0,4 mm',
    '- Tabla hacmi: 250 x 210 x 220 mm',
    '- Filament: Generic PETG (Generic)',
    '- Süreç: 0.20mm SPEED @MK4S 0.4 (katman 0,2 mm)',
    '- Tabla tipi: Cool Plate',
    '- Nozül sıcaklığı: 240 °C (ilk katman 245 °C)',
    '- Tabla sıcaklığı (Cool Plate): 45 °C',
    'Uyarı: Tabla 45 °C; PETG için alışılmış 70–90 °C. Tabla tipi yanlış seçilmiş olabilir.',
    '',
    'Bu kurulumla devam edilsin mi?'
  ].join('\n')
  it('is read into rows and warnings', () => {
    const card = parseSetupCard(text)!
    expect(card.confirmed).toBe(false)
    expect(card.warnings).toEqual([
      'Tabla 45 °C; PETG için alışılmış 70–90 °C. Tabla tipi yanlış seçilmiş olabilir.'
    ])
    expect(card.closing).toBe('Bu kurulumla devam edilsin mi?')
    const s = summaryFromCard(card)
    expect(s.nozzleMm).toBe(0.4)
    expect(s.volume).toEqual([250, 210, 220])
    expect(s.layerMm).toBe(0.2)
    expect(s.process).toBe('0.20mm SPEED @MK4S 0.4')
    expect(s.bedTemp).toBe('45 °C')
    expect(summaryRows(s).map((r) => r.label)).toContain('Tabla hacmi')
  })
  it('a confirmed title is recognised, free text is not a card', () => {
    expect(
      parseSetupCard(
        text.replace(
          'Önerilen baskı kurulumu (henüz onaylanmadı):',
          'Geçen seferki baskı kurulumu (onaylanmış):'
        )
      )!.confirmed
    ).toBe(true)
    expect(parseSetupCard('Hangi yazıcıyla basılacak?')).toBeNull()
    expect(parseSetupCard('')).toBeNull()
  })
})

describe('feedback question', () => {
  const q: Question = {
    id: 'feedback.r1.abc123',
    text: 'Dilimleme sonucu: süre 1 sa 12 dk.\n\nÖneriler:\n1. Yönü değiştirin. Neden. Etki.\n2. Katmanı artırın.\n\nNe yapalım?',
    options: ['Böyle bas', 'Önerileri uygula: 1, 2', 'Durdur'],
    unit: null
  }
  it('numbered suggestions from the text, the three decisions from the options', () => {
    const a = feedbackAsk(q, null)
    expect(a.items.map((i) => i.n)).toEqual([1, 2])
    expect(a.summary).toBe('Dilimleme sonucu: süre 1 sa 12 dk.')
    expect(a.canApply).toBe(true)
    expect([a.accept, a.apply, a.stop]).toEqual(['Böyle bas', 'Önerileri uygula', 'Durdur'])
  })
  it('the report supplies title, reason and effect when it matches the list', () => {
    const a = feedbackAsk(
      q,
      parseFeedback(
        JSON.stringify({
          print_time_s: 1,
          summary: 'S',
          suggestions: [
            { id: 'a', kind: 'orientation', title: 'A', why: 'W', effect: 'E' },
            { id: 'b', kind: 'setting', title: 'B' }
          ]
        })
      )
    )
    expect(a.items[0]).toEqual({ n: 1, title: 'A', why: 'W', effect: 'E' })
    expect(a.summary).toBe('S')
  })
  it('a report that does not match the numbered list is ignored', () => {
    const a = feedbackAsk(
      q,
      parseFeedback(
        JSON.stringify({ print_time_s: 1, suggestions: [{ id: 'a', kind: 'design', title: 'only one' }] })
      )
    )
    expect(a.items).toHaveLength(2)
  })
  it('after three rounds only "Böyle bas" and "Durdur" are offered', () => {
    expect(feedbackAsk({ ...q, options: ['Böyle bas', 'Durdur'] }, null).canApply).toBe(false)
  })
  it('the answer is the daemon format, sorted', () => {
    expect(applyAnswer('Önerileri uygula', [3, 1])).toBe('Önerileri uygula: 1, 3')
  })
})

describe('decision questions', () => {
  it('are told apart by id prefix (core decisions.py)', () => {
    for (const id of [
      'brief.approve.x',
      'print_setup_ab12',
      'print_bed_ab12',
      'feedback.r1.abc',
      'visual_review'
    ])
      expect(isDecisionQuestion(id)).toBe(true)
    for (const id of ['wall_mm', 'brief.confirm.a', 'printability.orientation', ''])
      expect(isDecisionQuestion(id)).toBe(false)
  })
  it("pendingDecision finds the user's own question only while waiting for the user", () => {
    const run = { ...initialRunState('r1'), status: 'waiting_user' as const }
    expect(pendingDecision(run)).toBeNull() // no snapshot yet: nothing to claim
    expect(pendingDecision({ ...run, status: 'running' })).toBeNull()
  })
})

describe('slicer set-up as the user sees it', () => {
  const status = (over: Partial<PrintStatus['update_job']> = {}, active: string | null = null): PrintStatus =>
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
        ...over
      }
    }) as unknown as PrintStatus
  it('before the first answer nothing is claimed', () => {
    expect(slicerView(null).phase).toBe('unknown')
  })
  it('no slicer and no job: missing', () => {
    expect(slicerView(status()).phase).toBe('missing')
    expect(slicerLine(slicerView(status()))).toBe('Dilimleyici kurulu değil')
  })
  it('a running job walks preparing -> downloading with a percent -> verifying', () => {
    const t = 1000
    const prep = slicerView(status({ state: 'running', progress: null, started_at: t }), t + 65)
    expect([prep.phase, prep.stage, prep.elapsedS]).toEqual(['working', 'preparing', 65])
    const dl = slicerView(status({ state: 'running', progress: 0.42, started_at: t }), t + 5)
    expect(dl.stage).toBe('downloading')
    expect(slicerLine(dl)).toBe('Dilimleyici hazırlanıyor: indiriliyor %42')
    expect(slicerView(status({ state: 'running', progress: 1 }), t).stage).toBe('verifying')
  })
  it('an update of a working slicer is an update, not a first install', () => {
    expect(slicerView(status({ state: 'running', progress: 0.1 }, '2.5.3')).isUpdate).toBe(true)
  })
  it('failures get plain words and a way forward', () => {
    expect(
      classifyFailure('URLError: <urlopen error [Errno 8] nodename nor servname provided>', null).kind
    ).toBe('offline')
    expect(classifyFailure('sha256 mismatch', null).kind).toBe('checksum')
    const smoke = classifyFailure('smoke test failed: bed_temperature_plausible', '2.5.3')
    expect(smoke.kind).toBe('smoke')
    expect(smoke.title).toBe('Bu sürüm güvenli bulunmadı.')
    expect(smoke.help).toContain('önceki sürüm kullanılıyor')
    expect(classifyFailure('weird', null).kind).toBe('other')
    const v = slicerView(
      status({ state: 'failed', message: 'x', result: { ok: false, error: 'URLError offline' } })
    )
    expect(v.phase).toBe('failed')
    expect(v.failure?.kind).toBe('offline')
  })
})

describe('printer choice helpers', () => {
  it('short machine names and the top bar badge', () => {
    expect(machineShortName('Prusa MK4S 0.4 nozzle', 'Prusa')).toBe('MK4S')
    expect(machineShortName('Bambu Lab X1 Carbon 0.4 nozzle', 'BBL')).toBe('X1 Carbon')
    expect(machineShortName('Voron 2.4 350 0.4 nozzle', 'Voron')).toBe('2.4 350')
    const setup = {
      setup: {
        schema_version: 1,
        machine: { kind: 'machine', vendor: 'Prusa', name: 'Prusa MK4S 0.4 nozzle' },
        filament: { kind: 'filament', vendor: 'Generic', name: 'Generic PETG' },
        process: { kind: 'process', vendor: 'Prusa', name: '0.20mm SPEED @MK4S 0.4' },
        bed_type: 'Textured PEI Plate',
        confirmed: true,
        note: null
      }
    } as unknown as Parameters<typeof printerBadge>[0]
    expect(printerBadge(setup)).toBe('MK4S · PETG · 0,20')
    expect(printerBadge(null)).toBeNull()
  })
  it('filaments group by material; unknown compatibility is kept apart', () => {
    const g = groupFilaments([
      { vendor: 'Generic', name: 'Generic PETG', compat: 'yes' },
      { vendor: 'Generic', name: 'Generic PLA', compat: 'yes' },
      { vendor: 'X', name: 'Odd Stuff', compat: 'yes' },
      { vendor: 'BBL', name: 'Bambu PLA Basic', compat: 'unknown' },
      { vendor: 'Y', name: 'Nope PLA', compat: 'no' }
    ])
    expect(g.known.map((x) => x.material)).toEqual(['PLA', 'PETG', 'Diğer'])
    expect(g.unknown.map((x) => x.name)).toEqual(['Bambu PLA Basic'])
    expect(g.known.flatMap((x) => x.items).some((i) => i.name === 'Nope PLA')).toBe(false)
  })
})

import { describe, expect, it } from 'vitest'
import { parseDelivery, parseGeometry, parseVerdict } from '../../src/renderer/state/runDocs'
import { realDelivery, realGeometry, realVerdict } from '../fixtures/real'

describe('parseGeometry (real geometry.json)', () => {
  const g = parseGeometry(realGeometry())!
  it('reads the measured box, volume and solids', () => {
    expect(g.bboxMax).toEqual([60, 40, 34])
    expect(g.size[0]).toBeCloseTo(60)
    expect(g.size[1]).toBeCloseTo(40)
    expect(g.size[2]).toBeCloseTo(34)
    expect(g.volumeMm3).toBeCloseTo(16545.53, 1)
    expect(g.solids).toBe(1)
    expect(g.watertight).toBe(true)
  })
  it('keeps the four cylinder holes and ignores planes', () => {
    expect(g.holes).toHaveLength(4)
    expect(g.holes[0]).toMatchObject({ radiusMm: 2.25, axis: [0, 1, 0] })
  })
  it.each(['{', '[]', '{"measurements":{}}', '{"measurements":{"bbox_min":[0,0,0]}}'])('rejects %s', (t) => {
    expect(parseGeometry(t)).toBeNull()
  })
})

describe('parseDelivery (real delivery.json)', () => {
  const d = parseDelivery(realDelivery())!
  it('lists the four delivered files with their artifact ids', () => {
    expect(d.files.map((f) => f.name)).toEqual([
      'l_braket_60x40x34_m4.py',
      'l_braket_60x40x34_m4.step',
      'l_braket_60x40x34_m4.stl',
      'l_braket_60x40x34_m4.glb'
    ])
    expect(d.files.map((f) => f.kind)).toEqual(['cad_source', 'step', 'stl', 'glb'])
    expect(d.files[2]).toMatchObject({ artifact: 'a_c63c85e4dd9f69791ce28d2e', sizeBytes: 102684 })
  })
  it('reads volume and the skipped stations with their reasons', () => {
    expect(d.volumeMeasured).toBeCloseTo(16545.53, 1)
    expect(d.volumeExpected).toBe(16545.53)
    const skipped = d.stations.filter((s) => s.status === 'skipped')
    expect(skipped.map((s) => [s.id, s.skippedReason])).toEqual([
      ['mesh_prep', 'Yalnızca mesh yolunda çalışır'],
      ['printability', "Faz 3'te eklenecek"],
      ['slice', "Faz 3'te eklenecek"],
      ['feedback', "Faz 3'te eklenecek"]
    ])
    expect(d.ok).toBe(true)
  })
  it('reads waivers and warnings when there are some', () => {
    const r = parseDelivery(
      JSON.stringify({
        files: [],
        stations: [
          {
            id: 'visual_verify',
            status: 'passed_waived',
            waivers: [{ check: 'visual.items.cavity', reason: 'Kesit gerekmiyor' }],
            warnings: [{ check: 'wall.min', label: 'Duvar', message: 'ölçülemedi' }]
          }
        ]
      })
    )!
    expect(r.stations[0]!.waivers).toEqual([{ check: 'visual.items.cavity', reason: 'Kesit gerekmiyor' }])
    expect(r.stations[0]!.warnings[0]).toMatchObject({ label: 'Duvar', message: 'ölçülemedi' })
  })
  it('skips file entries without an artifact id or a name; rejects non-reports', () => {
    expect(
      parseDelivery('{"files":[{"name":"a"},{"artifact":"x"},{"name":"b","artifact":"y"}]}')!.files
    ).toHaveLength(1)
    expect(parseDelivery('{"nope":1}')).toBeNull()
    expect(parseDelivery('bozuk')).toBeNull()
  })
})

describe('parseVerdict (real visual verdict)', () => {
  const v = parseVerdict(realVerdict())!
  it('reads the render id, the match flag and the items', () => {
    expect(v.renderId).toBe('rv_2034f746ec')
    expect(v.matches).toBe(true)
    expect(v.items).toHaveLength(7)
    expect(v.items[0]).toEqual({ item: 'shape', ok: true, note: 'L profile clear in the right view' })
    expect(v.issues).toEqual([])
  })
  it('tolerates a markdown fence and reads issues', () => {
    const r = parseVerdict(
      '```json\n{"render_id":"rv_1","matches":false,"items":[{"item":"a","ok":false}],"issues":[{"what":"delik yok","where":"üst","severity":"minor"},{"what":"x","severity":"bogus"}]}\n```'
    )!
    expect(r.matches).toBe(false)
    expect(r.items[0]).toEqual({ item: 'a', ok: false, note: '' })
    expect(r.issues.map((i) => i.severity)).toEqual(['minor', 'blocking'])
  })
  it.each(['{', '[]', '{"render_id":"x"}', '{"matches":"yes"}'])('rejects %s', (t) => {
    expect(parseVerdict(t)).toBeNull()
  })
})

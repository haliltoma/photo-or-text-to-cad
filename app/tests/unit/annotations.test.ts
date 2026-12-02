import { describe, expect, it } from 'vitest'
import type { Check } from '../../src/renderer/api'
import { parseBrief } from '../../src/renderer/state/designBrief'
import { parseGeometry } from '../../src/renderer/state/runDocs'
import { buildAnnotations, labelSpecs, pointText } from '../../src/renderer/viewer/annotations'
import { check } from '../helpers'
import { realBrief, realGeometry, realRunJson } from '../fixtures/real'

const brief = (() => {
  const r = parseBrief(realBrief())
  if (!r.ok) throw new Error(r.reason)
  return r.brief
})()
const geometry = parseGeometry(realGeometry())!

/** The checks the numeric gate really failed on in the trial run (attempt 1). */
function realFailedChecks(): Check[] {
  const numeric = realRunJson().stations.find((s) => s.id === 'numeric_verify')!
  return numeric.attempts[0]!.gate!.checks.filter((c) => c.required && c.status !== 'passed') as Check[]
}

describe('buildAnnotations', () => {
  it('without a stop: bounding box from geometry.json and the four holes from the brief', () => {
    const a = buildAnnotations(brief, geometry, [])
    expect(a.bbox?.max).toEqual([60, 40, 34])
    expect(a.holes.map((h) => h.id)).toEqual(['taban1', 'taban2', 'kanat1', 'kanat2'])
    expect(a.holes[0]).toMatchObject({ position: [15, 28, 4], diameter: 4.5, bad: false })
    expect(a.deviations).toEqual([])
  })

  it('falls back to the measured features when there is no brief', () => {
    const a = buildAnnotations(null, geometry, [])
    expect(a.holes).toHaveLength(4)
    expect(a.holes[0]).toMatchObject({ id: 'delik 1', diameter: 4.5 })
  })

  it('without geometry: no box, holes still known from the brief', () => {
    const a = buildAnnotations(brief, null, [])
    expect(a.bbox).toBeNull()
    expect(a.holes).toHaveLength(4)
  })

  it('the real numeric stop marks kanat1 and kanat2 with expected and measured positions', () => {
    const a = buildAnnotations(brief, geometry, realFailedChecks())
    expect(a.deviations.map((d) => d.id).sort()).toEqual(['kanat1', 'kanat2'])
    const kanat1 = a.deviations.find((d) => d.id === 'kanat1')!
    expect(kanat1.expected).toEqual([15, 0, 22])
    expect(kanat1.actual).toEqual([15, 0, 26])
    expect(kanat1.axis).toEqual([0, 1, 0])
    expect(a.holes.find((h) => h.id === 'kanat1')!.bad).toBe(true)
    expect(a.holes.find((h) => h.id === 'taban1')!.bad).toBe(false)
  })

  it('a position check that names an unknown hole still produces a marker', () => {
    const a = buildAnnotations(null, null, [
      check({ id: 'hole.x9.position', status: 'failed', expected: [1, 2, 3], actual: [1, 2, 9] })
    ])
    expect(a.deviations).toHaveLength(1)
    expect(a.holes[0]).toMatchObject({ id: 'x9', bad: true })
  })

  it('ignores a failed position check without two points (not measured)', () => {
    const a = buildAnnotations(brief, geometry, [
      check({ id: 'hole.kanat1.position', status: 'not_checked', expected: [15, 0, 22], actual: null })
    ])
    expect(a.deviations).toEqual([])
  })
})

describe('labelSpecs', () => {
  it('"Ölçüler" off: only the failed-hole markers', () => {
    const ann = buildAnnotations(brief, geometry, realFailedChecks())
    const keys = labelSpecs(ann, false).map((l) => l.key)
    expect(keys).toEqual(['expected-kanat1', 'actual-kanat1', 'expected-kanat2', 'actual-kanat2'])
  })

  it('"Ölçüler" on: X Y Z sizes and a Ø/position label per hole; failed holes keep only their markers', () => {
    const ann = buildAnnotations(brief, geometry, realFailedChecks())
    const specs = labelSpecs(ann, true)
    expect(specs.filter((l) => l.tone === 'dim').map((l) => l.lines[0])).toEqual([
      'X 60 mm',
      'Y 40 mm',
      'Z 34 mm'
    ])
    const hole = specs.find((l) => l.key === 'hole-taban1')!
    expect(hole.lines).toEqual(['taban1 · Ø4,5', '(15; 28; 4)'])
    expect(specs.some((l) => l.key === 'hole-kanat1')).toBe(false)
    expect(specs.find((l) => l.key === 'actual-kanat1')!.lines).toEqual(['kanat1 ölçülen', '(15; 0; 26)'])
  })

  it('a hole label floats off the face, against the hole axis', () => {
    const ann = buildAnnotations(brief, geometry, [])
    const taban = labelSpecs(ann, true).find((l) => l.key === 'hole-taban1')!
    expect(taban.anchor[2]).toBeGreaterThan(4) // axis -Z -> label above the top face
    const kanat = labelSpecs(ann, true).find((l) => l.key === 'hole-kanat1')!
    expect(kanat.anchor[1]).toBeLessThan(0) // axis +Y -> label in front of the Y=0 face
  })

  it('formats points with decimal commas', () => {
    expect(pointText([1.5, -0.001, 22])).toBe('(1,5; 0; 22)')
  })
})

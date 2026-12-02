// What the "Ölçüler" tool draws on the model: the bounding-box sizes (measured, from geometry.json), the holes
// (from brief.json, else from the measured features) and, when the numeric gate stopped on a hole position, the
// expected and the measured position of that hole. Pure data: the three.js side is in annotationScene.ts.
import type { Check } from '../api'
import type { Brief, Vec3 } from '../state/designBrief'
import { vec3 } from '../state/designBrief'
import { formatNumber } from '../state/format'
import type { Geometry } from '../state/runDocs'

export interface HoleMark {
  id: string
  position: Vec3
  /** Direction the hole goes into the material, when known. */
  axis: Vec3 | null
  /** Diameter in mm, when known. */
  diameter: number | null
  /** A check about this hole failed. */
  bad: boolean
}

export interface Deviation {
  id: string
  expected: Vec3
  actual: Vec3
  axis: Vec3 | null
  diameter: number | null
}

export interface ModelAnnotations {
  bbox: { min: Vec3; max: Vec3 } | null
  holes: readonly HoleMark[]
  deviations: readonly Deviation[]
}

export const NO_ANNOTATIONS: ModelAnnotations = { bbox: null, holes: [], deviations: [] }

const HOLE_CHECK = /^hole\.(.+)\.([a-z_]+)$/

export function buildAnnotations(
  brief: Brief | null,
  geometry: Geometry | null,
  blockingChecks: readonly Check[]
): ModelAnnotations {
  const failing = new Map<string, Check[]>()
  for (const c of blockingChecks) {
    const m = HOLE_CHECK.exec(c.id)
    if (m && c.status !== 'passed') failing.set(m[1]!, [...(failing.get(m[1]!) ?? []), c])
  }

  let holes: HoleMark[] = []
  for (const h of brief?.holes ?? []) {
    if (h.position) {
      holes.push({
        id: h.id,
        position: h.position,
        axis: h.axis,
        diameter: h.diameter?.value ?? null,
        bad: failing.has(h.id)
      })
    }
  }
  if (holes.length === 0 && geometry) {
    holes = geometry.holes.map((h, i) => ({
      id: `delik ${i + 1}`,
      position: h.origin,
      axis: h.axis,
      diameter: h.radiusMm * 2,
      bad: false
    }))
  }

  const deviations: Deviation[] = []
  for (const [id, checks] of failing) {
    const pos = checks.find((c) => c.id.endsWith('.position'))
    const expected = vec3(pos?.expected)
    const actual = vec3(pos?.actual)
    if (!expected || !actual) continue
    const mark = holes.find((h) => h.id === id)
    deviations.push({ id, expected, actual, axis: mark?.axis ?? null, diameter: mark?.diameter ?? null })
    // The hole is flagged even when the brief has no such hole (the check still names it).
    if (!mark) holes.push({ id, position: expected, axis: null, diameter: null, bad: true })
  }

  return {
    bbox: geometry ? { min: geometry.bboxMin, max: geometry.bboxMax } : null,
    holes,
    deviations
  }
}

const n2 = (v: number): string => formatNumber(Math.abs(v) < 5e-3 ? 0 : v, { maxFraction: 2 })
export const pointText = (p: Vec3): string => `(${n2(p[0])}; ${n2(p[1])}; ${n2(p[2])})`
export const diameterText = (d: number): string => `Ø${n2(d)}`

export interface LabelSpec {
  key: string
  lines: string[]
  anchor: Vec3
  tone: 'dim' | 'hole' | 'expected' | 'actual'
  /** Where the box sits relative to its anchor. */
  side: 'center' | 'left' | 'right'
}

const add = (a: Vec3, b: Vec3, k = 1): Vec3 => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k]
const norm = (v: Vec3): Vec3 => {
  const l = Math.hypot(...v) || 1
  return [v[0] / l, v[1] / l, v[2] / l]
}

/** Largest bounding-box extent, or a fallback so offsets never collapse. */
export function extentOf(ann: ModelAnnotations): number {
  if (!ann.bbox) return 50
  const { min, max } = ann.bbox
  return Math.max(max[0] - min[0], max[1] - min[1], max[2] - min[2], 1e-3)
}

/** Where the three bounding-box dimension lines run (front-bottom X, right-bottom Y, front-right Z). */
export function dimLines(
  ann: ModelAnnotations
): { key: 'x' | 'y' | 'z'; from: Vec3; to: Vec3; size: number }[] {
  if (!ann.bbox) return []
  const { min, max } = ann.bbox
  const off = extentOf(ann) * 0.12
  return [
    {
      key: 'x',
      from: [min[0], min[1] - off, min[2]],
      to: [max[0], min[1] - off, min[2]],
      size: max[0] - min[0]
    },
    {
      key: 'y',
      from: [max[0] + off, min[1], min[2]],
      to: [max[0] + off, max[1], min[2]],
      size: max[1] - min[1]
    },
    {
      key: 'z',
      from: [max[0] + off, min[1] - off, min[2]],
      to: [max[0] + off, min[1] - off, max[2]],
      size: max[2] - min[2]
    }
  ]
}

/** Outward normal of a hole face: against the axis the hole goes in along. */
export const outward = (axis: Vec3 | null): Vec3 => (axis ? norm([-axis[0], -axis[1], -axis[2]]) : [0, 0, 1])

/**
 * Every label the model can carry. `dims` = the "Ölçüler" tool is on (bounding box + all holes); the position
 * marks of a failed hole are always listed: they explain why the line stopped.
 */
export function labelSpecs(ann: ModelAnnotations, dims: boolean): LabelSpec[] {
  const out: LabelSpec[] = []
  const lift = extentOf(ann) * 0.06
  if (dims) {
    for (const d of dimLines(ann)) {
      out.push({
        key: `dim-${d.key}`,
        lines: [`${d.key.toUpperCase()} ${n2(d.size)} mm`],
        anchor: [(d.from[0] + d.to[0]) / 2, (d.from[1] + d.to[1]) / 2, (d.from[2] + d.to[2]) / 2],
        tone: 'dim',
        side: 'center'
      })
    }
  }
  const deviating = new Set(ann.deviations.map((d) => d.id))
  if (dims) {
    for (const h of ann.holes) {
      if (deviating.has(h.id)) continue
      out.push({
        key: `hole-${h.id}`,
        lines: [h.diameter === null ? h.id : `${h.id} · ${diameterText(h.diameter)}`, pointText(h.position)],
        anchor: add(h.position, outward(h.axis), lift),
        tone: 'hole',
        side: 'center'
      })
    }
  }
  for (const d of ann.deviations) {
    const out3 = outward(d.axis)
    out.push(
      {
        key: `expected-${d.id}`,
        lines: [`${d.id} beklenen`, pointText(d.expected)],
        anchor: add(d.expected, out3, lift),
        tone: 'expected',
        side: 'left'
      },
      {
        key: `actual-${d.id}`,
        lines: [`${d.id} ölçülen`, pointText(d.actual)],
        anchor: add(d.actual, out3, lift),
        tone: 'actual',
        side: 'right'
      }
    )
  }
  return out
}

// three.js side of the model annotations: dimension lines, hole rings and the expected/measured markers.
import {
  BufferGeometry,
  type Color,
  Group,
  LineBasicMaterial,
  LineDashedMaterial,
  LineLoop,
  LineSegments,
  Vector3
} from 'three'
import { type ModelAnnotations, dimLines, extentOf } from './annotations'
import type { Vec3 } from '../state/designBrief'

export interface AnnotationColors {
  dim: Color
  hole: Color
  expected: Color
  actual: Color
}

const v3 = (v: Vec3): Vector3 => new Vector3(v[0], v[1], v[2])
const SEGMENTS = 40

/** Two unit vectors that span the plane perpendicular to `axis`. */
function basis(axis: Vec3 | null): [Vector3, Vector3] {
  const n = axis ? v3(axis).normalize() : new Vector3(0, 0, 1)
  const helper = Math.abs(n.z) > 0.9 ? new Vector3(1, 0, 0) : new Vector3(0, 0, 1)
  const u = new Vector3().crossVectors(n, helper).normalize()
  const v = new Vector3().crossVectors(n, u).normalize()
  return [u, v]
}

function ring(center: Vec3, axis: Vec3 | null, radius: number): BufferGeometry {
  const [u, v] = basis(axis)
  const c = v3(center)
  const pts: Vector3[] = []
  for (let i = 0; i < SEGMENTS; i++) {
    const a = (i / SEGMENTS) * Math.PI * 2
    pts.push(
      c
        .clone()
        .addScaledVector(u, Math.cos(a) * radius)
        .addScaledVector(v, Math.sin(a) * radius)
    )
  }
  return new BufferGeometry().setFromPoints(pts)
}

/**
 * Builds the 3D marks. Lines ignore depth so a mark is never hidden by the part it describes.
 * `dims` adds the bounding-box dimension lines and a ring on every hole; the markers of a failed hole
 * (expected = dashed ring, measured = solid ring, a line between them) are always drawn.
 */
export function buildAnnotationScene(
  ann: ModelAnnotations,
  dims: boolean,
  colors: AnnotationColors
): { group: Group; dispose: () => void } {
  const group = new Group()
  group.name = 'annotations'
  const geometries: BufferGeometry[] = []
  const materials: (LineBasicMaterial | LineDashedMaterial)[] = []
  const extent = extentOf(ann)
  const defaultRadius = extent * 0.02

  const basic = (color: Color): LineBasicMaterial => {
    const m = new LineBasicMaterial({ color, depthTest: false, transparent: true })
    materials.push(m)
    return m
  }
  const dashed = (color: Color): LineDashedMaterial => {
    const m = new LineDashedMaterial({
      color,
      depthTest: false,
      transparent: true,
      dashSize: extent * 0.012,
      gapSize: extent * 0.008
    })
    materials.push(m)
    return m
  }
  const addLoop = (geometry: BufferGeometry, material: LineBasicMaterial | LineDashedMaterial): void => {
    geometries.push(geometry)
    const loop = new LineLoop(geometry, material)
    if (material instanceof LineDashedMaterial) loop.computeLineDistances()
    loop.renderOrder = 10
    group.add(loop)
  }
  const addSegments = (points: Vector3[], material: LineBasicMaterial | LineDashedMaterial): void => {
    const geometry = new BufferGeometry().setFromPoints(points)
    geometries.push(geometry)
    const lines = new LineSegments(geometry, material)
    if (material instanceof LineDashedMaterial) lines.computeLineDistances()
    lines.renderOrder = 10
    group.add(lines)
  }

  if (dims && ann.bbox) {
    const material = basic(colors.dim)
    const { min, max } = ann.bbox
    const tick = extent * 0.02
    for (const d of dimLines(ann)) {
      const from = v3(d.from)
      const to = v3(d.to)
      // Extension lines run from the box edge to the dimension line; end ticks cross it.
      const edge = (p: Vector3): Vector3 =>
        d.key === 'x'
          ? new Vector3(p.x, min[1], p.z)
          : d.key === 'y'
            ? new Vector3(max[0], p.y, p.z)
            : new Vector3(max[0], min[1], p.z)
      const cross = (d.key === 'z' ? new Vector3(1, 0, 0) : new Vector3(0, 0, 1)).multiplyScalar(tick)
      addSegments(
        [
          from,
          to,
          from,
          edge(from),
          to,
          edge(to),
          from.clone().sub(cross),
          from.clone().add(cross),
          to.clone().sub(cross),
          to.clone().add(cross)
        ],
        material
      )
    }
  }
  if (dims) {
    const material = basic(colors.hole)
    for (const h of ann.holes) {
      if (ann.deviations.some((d) => d.id === h.id)) continue
      addLoop(ring(h.position, h.axis, h.diameter === null ? defaultRadius : h.diameter / 2), material)
    }
  }
  if (ann.deviations.length > 0) {
    const good = dashed(colors.expected)
    const bad = basic(colors.actual)
    const link = dashed(colors.actual)
    for (const d of ann.deviations) {
      const radius = d.diameter === null ? defaultRadius : d.diameter / 2
      addLoop(ring(d.expected, d.axis, radius), good)
      addLoop(ring(d.actual, d.axis, radius), bad)
      addSegments([v3(d.expected), v3(d.actual)], link)
    }
  }
  return {
    group,
    dispose: () => {
      for (const g of geometries) g.dispose()
      for (const m of materials) m.dispose()
    }
  }
}

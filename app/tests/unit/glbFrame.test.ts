// @vitest-environment jsdom
import { Box3, Mesh, Vector3 } from 'three'
import { describe, expect, it } from 'vitest'
// @ts-expect-error plain .mjs without types
import { makeBoxGlb } from '../mock-daemon/glb.mjs'
import { parseGlb, toCadFrame, unitScale } from '../../src/renderer/viewer/glbLoader'
import { realGlb } from '../fixtures/real'

const asBuffer = (b: Buffer): ArrayBuffer => new Uint8Array(b).buffer as ArrayBuffer

function vertices(frame: import('three').Group): Vector3[] {
  const out: Vector3[] = []
  frame.updateMatrixWorld(true)
  frame.traverse((o) => {
    if (!(o instanceof Mesh)) return
    const pos = o.geometry.getAttribute('position')
    for (let i = 0; i < pos.count; i++)
      out.push(new Vector3().fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld))
  })
  return out
}

describe('toCadFrame with the real GLB (metres, Y-up root rotation)', () => {
  it('comes out in millimetres with the CAD bounding box', async () => {
    const frame = toCadFrame((await parseGlb(realGlb())).scene)
    const box = new Box3().setFromObject(frame)
    expect(box.min.toArray().map((n) => Math.round(n * 100) / 100 + 0)).toEqual([0, 0, 0])
    expect(box.max.toArray().map((n) => Math.round(n * 100) / 100)).toEqual([60, 40, 34])
  })

  it('is Z up: the base plate is at the bottom, the flange rises along the Y=0 edge', async () => {
    const frame = toCadFrame((await parseGlb(realGlb())).scene, 60)
    const v = vertices(frame)
    // Everything above the 4 mm base lies inside the 4 mm flange (Y 0..4); the base reaches Y=40 at Z<=4.
    const above = v.filter((p) => p.z > 4.01)
    expect(above.length).toBeGreaterThan(0)
    expect(Math.max(...above.map((p) => p.y))).toBeLessThanOrEqual(4.01)
    expect(Math.max(...v.filter((p) => p.y > 4.01).map((p) => p.z))).toBeLessThanOrEqual(4.01)
    expect(Math.max(...v.map((p) => p.y))).toBeCloseTo(40, 1)
  })

  it('holes sit where geometry.json says (flange hole axes +Y at X=15, Z=22)', async () => {
    const frame = toCadFrame((await parseGlb(realGlb())).scene)
    const v = vertices(frame).filter(
      (p) => Math.abs(p.x - 15) < 2.3 && p.y < 4.01 && Math.abs(p.z - 22) < 2.3
    )
    expect(v.length).toBeGreaterThan(50) // the bore's wall vertices
  })
})

describe('toCadFrame with a plain millimetre Z-up file (the mock GLB)', () => {
  it('leaves it alone', async () => {
    const frame = toCadFrame((await parseGlb(asBuffer(makeBoxGlb([60, 40, 4])))).scene)
    const size = new Box3().setFromObject(frame).getSize(new Vector3())
    expect(size.toArray().map((n) => Math.round(n))).toEqual([60, 40, 4])
  })
})

describe('unitScale', () => {
  it('uses the expected size when known, else guesses metres for tiny extents', () => {
    expect(unitScale(0.06, 60)).toBe(1000)
    expect(unitScale(60, 60)).toBe(1)
    expect(unitScale(0.06, null)).toBe(1000)
    expect(unitScale(60, null)).toBe(1)
    expect(unitScale(0, null)).toBe(1)
  })
})

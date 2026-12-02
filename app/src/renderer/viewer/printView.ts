import type { Region } from '../api'

/** What the print stations give the 3D view (all lengths in millimetres, in the ORIENTED model's frame). */
export interface PrintView {
  /** Rotation of the chosen print orientation (Rz·Ry·Rx about the model origin), degrees. */
  rpyDeg: [number, number, number]
  /** Show the model in that orientation (on the bed) instead of as modelled. */
  oriented: boolean
  /** Bed volume (x, y, z) for the plate grid and the volume box; null when unknown. */
  bedMm: [number, number, number] | null
  findings: { id: string; kind: string; severity: string; regions: Region[] }[]
  /** Finding to emphasise and turn the camera to. */
  focusId: string | null
  /** "Sarkma" tool: only overhang-like findings, in stronger colour. */
  overhangOnly: boolean
}

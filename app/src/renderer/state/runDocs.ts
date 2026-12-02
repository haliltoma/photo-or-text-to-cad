// Tolerant readers for the other JSON documents the real stations write: `geometry.json` (build),
// `delivery.json` (deliver) and the visual verdict (a `visual_verdict` submission). None of them throws.
import { type Vec3, vec3 } from './designBrief'

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v)
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v !== '' ? v : null)

function json(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

// --------------------------------------------------------------------------- geometry.json

export interface GeometryHole {
  origin: Vec3
  axis: Vec3
  radiusMm: number
  depthMm: number | null
}

export interface Geometry {
  bboxMin: Vec3
  bboxMax: Vec3
  /** Extent per axis (max - min), mm. */
  size: Vec3
  volumeMm3: number | null
  solids: number | null
  watertight: boolean | null
  holes: readonly GeometryHole[]
}

export function parseGeometry(text: string): Geometry | null {
  const raw = json(text)
  if (!isRecord(raw) || !isRecord(raw.measurements)) return null
  const m = raw.measurements
  const min = vec3(m.bbox_min)
  const max = vec3(m.bbox_max)
  if (!min || !max) return null
  const holes: GeometryHole[] = []
  for (const f of Array.isArray(raw.features) ? raw.features : []) {
    if (!isRecord(f) || f.kind !== 'cylinder_hole') continue
    const origin = vec3(f.origin)
    const axis = vec3(f.axis)
    const radius = num(f.radius_mm)
    if (origin && axis && radius !== null)
      holes.push({ origin, axis, radiusMm: radius, depthMm: num(f.depth_mm) })
  }
  return {
    bboxMin: min,
    bboxMax: max,
    size: [max[0] - min[0], max[1] - min[1], max[2] - min[2]],
    volumeMm3: num(m.volume_mm3),
    solids: num(m.solids),
    watertight: typeof m.mesh_watertight === 'boolean' ? m.mesh_watertight : null,
    holes
  }
}

// --------------------------------------------------------------------------- delivery.json

export interface DeliveryFile {
  name: string
  label: string
  kind: string
  /** The artifact the file was copied from; the only handle the UI uses to ask for it. */
  artifact: string
  sizeBytes: number
}

export interface DeliveryStation {
  id: string
  status: string
  skippedReason: string | null
  waivers: readonly { check: string; reason: string }[]
  warnings: readonly { check: string; label: string; message: string | null }[]
}

/** `delivery.json` `print`: what the print stations did (core `DeliverStation._print_state`). */
export interface DeliveryPrint {
  status: 'sliced' | 'skipped'
  /** Why nothing was sliced ("Kullanıcı yalnızca model istedi"). */
  reason: string | null
  machine: string | null
  filament: string | null
  process: string | null
  bedType: string | null
  orientation: string | null
  slicerVersion: string | null
  printTimeS: number | null
  filamentMm: number | null
  filamentG: number | null
  layers: number | null
  layerHeightMm: number | null
  supportUsed: boolean | null
  nozzleC: number | null
  nozzleInitialC: number | null
  bedC: number | null
  bedInitialC: number | null
  verified: boolean | null
}

export interface Delivery {
  title: string
  files: readonly DeliveryFile[]
  volumeMeasured: number | null
  volumeExpected: number | null
  stations: readonly DeliveryStation[]
  print: DeliveryPrint | null
  ok: boolean | null
}

export function parseDelivery(text: string): Delivery | null {
  const raw = json(text)
  if (!isRecord(raw) || !Array.isArray(raw.files)) return null
  const files: DeliveryFile[] = []
  for (const f of raw.files) {
    if (!isRecord(f)) continue
    const name = str(f.name)
    const artifact = str(f.artifact)
    if (!name || !artifact) continue
    files.push({
      name,
      label: str(f.label) ?? name,
      kind: str(f.kind) ?? '',
      artifact,
      sizeBytes: num(f.size_bytes) ?? 0
    })
  }
  const stations: DeliveryStation[] = []
  for (const s of Array.isArray(raw.stations) ? raw.stations : []) {
    if (!isRecord(s) || !str(s.id)) continue
    stations.push({
      id: s.id as string,
      status: str(s.status) ?? '',
      skippedReason: str(s.skipped_reason),
      waivers: (Array.isArray(s.waivers) ? s.waivers : [])
        .filter(isRecord)
        .map((w) => ({ check: str(w.check) ?? '', reason: str(w.reason) ?? '' })),
      warnings: (Array.isArray(s.warnings) ? s.warnings : []).filter(isRecord).map((w) => ({
        check: str(w.check) ?? '',
        label: str(w.label) ?? str(w.check) ?? '',
        message: str(w.message)
      }))
    })
  }
  const volume = isRecord(raw.volume_mm3) ? raw.volume_mm3 : {}
  return {
    print: parseDeliveryPrint(raw.print),
    title: str(raw.title) ?? '',
    files,
    volumeMeasured: num(volume.measured),
    volumeExpected: num(volume.expected),
    stations,
    ok: typeof raw.ok === 'boolean' ? raw.ok : null
  }
}

function parseDeliveryPrint(raw: unknown): DeliveryPrint | null {
  if (!isRecord(raw)) return null
  const status = raw.status === 'sliced' ? 'sliced' : raw.status === 'skipped' ? 'skipped' : null
  if (!status) return null
  const t = isRecord(raw.temperatures) ? raw.temperatures : {}
  const v = isRecord(raw.verification) ? raw.verification : {}
  return {
    status,
    reason: str(raw.reason),
    machine: str(raw.machine),
    filament: str(raw.filament),
    process: str(raw.process),
    bedType: str(raw.bed_type),
    orientation: str(raw.orientation),
    slicerVersion: str(raw.slicer_version),
    printTimeS: num(raw.print_time_s),
    filamentMm: num(raw.filament_mm),
    filamentG: num(raw.filament_g),
    layers: num(raw.layers),
    layerHeightMm: num(raw.layer_height_mm),
    supportUsed: typeof raw.support_used === 'boolean' ? raw.support_used : null,
    nozzleC: num(t.nozzle_temperature),
    nozzleInitialC: num(t.nozzle_temperature_initial_layer),
    bedC: num(t.bed_temperature),
    bedInitialC: num(t.bed_temperature_initial_layer),
    verified: typeof v.ok === 'boolean' ? v.ok : null
  }
}

// --------------------------------------------------------------------------- visual verdict

export interface VerdictItem {
  item: string
  ok: boolean
  note: string
}

export interface VerdictIssue {
  what: string
  where: string
  severity: 'blocking' | 'minor'
}

export interface Verdict {
  renderId: string
  matches: boolean
  items: readonly VerdictItem[]
  issues: readonly VerdictIssue[]
}

/** Same leniency as the daemon (`parse_verdict`): a markdown fence around the JSON is tolerated. */
export function parseVerdict(text: string): Verdict | null {
  let body = text.trim()
  if (body.startsWith('```'))
    body = body
      .split('\n')
      .slice(1)
      .join('\n')
      .replace(/```\s*$/, '')
  const raw = json(body)
  if (!isRecord(raw) || typeof raw.matches !== 'boolean') return null
  const items: VerdictItem[] = []
  for (const i of Array.isArray(raw.items) ? raw.items : []) {
    if (isRecord(i) && str(i.item) && typeof i.ok === 'boolean')
      items.push({ item: i.item as string, ok: i.ok, note: typeof i.note === 'string' ? i.note : '' })
  }
  const issues: VerdictIssue[] = []
  for (const i of Array.isArray(raw.issues) ? raw.issues : []) {
    if (isRecord(i) && str(i.what))
      issues.push({
        what: i.what as string,
        where: typeof i.where === 'string' ? i.where : '',
        severity: i.severity === 'minor' ? 'minor' : 'blocking'
      })
  }
  return { renderId: str(raw.render_id) ?? '', matches: raw.matches, items, issues }
}

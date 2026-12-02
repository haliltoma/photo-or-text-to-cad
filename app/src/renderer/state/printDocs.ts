// Tolerant readers of the documents the print stations write (printability.json, slice.json,
// feedback.json, printability_heatmap.json). The TYPES are generated from pydantic; these functions only
// check the shape defensively (a damaged or older file gives null, never an exception) and fill gaps.
import type {
  FeedbackReport,
  Finding,
  Orientation,
  PrintabilityReport,
  Region,
  SliceDoc,
  Suggestion
} from '../api'

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v)
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const str = (v: unknown): string | null => (typeof v === 'string' ? v : null)
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])

function json(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

function vec3(v: unknown): [number, number, number] | null {
  if (!Array.isArray(v) || v.length !== 3) return null
  const x = num(v[0])
  const y = num(v[1])
  const z = num(v[2])
  return x === null || y === null || z === null ? null : [x, y, z]
}

const SEVERITIES = new Set(['blocking', 'needs_setting', 'warning', 'info'])

function region(raw: unknown): Region | null {
  if (!isRecord(raw)) return null
  const center = vec3(raw.center)
  const size = vec3(raw.size)
  if (!center || !size) return null
  return { center, size, measure: num(raw.measure), measure_unit: str(raw.measure_unit) }
}

function finding(raw: unknown): Finding | null {
  if (!isRecord(raw)) return null
  const id = str(raw.id)
  const message = str(raw.message)
  if (!id || message === null) return null
  const regions = arr(raw.regions)
    .map(region)
    .filter((r): r is Region => r !== null)
  return {
    id,
    kind: (str(raw.kind) ?? 'mesh') as Finding['kind'],
    severity: (SEVERITIES.has(String(raw.severity)) ? raw.severity : 'info') as Finding['severity'],
    value: num(raw.value),
    threshold: num(raw.threshold),
    unit: str(raw.unit),
    regions,
    message,
    suggestion_ids: arr(raw.suggestion_ids).filter((s): s is string => typeof s === 'string'),
    method: str(raw.method) ?? '',
    approximate: raw.approximate === true
  }
}

function orientation(raw: unknown): Orientation | null {
  if (!isRecord(raw)) return null
  const rpy = vec3(raw.rpy_deg)
  const label = str(raw.label)
  if (!rpy || !label) return null
  return {
    rpy_deg: rpy,
    label,
    support_volume_mm3: num(raw.support_volume_mm3) ?? 0,
    overhang_area_mm2: num(raw.overhang_area_mm2) ?? 0,
    bed_contact_mm2: num(raw.bed_contact_mm2) ?? 0,
    height_mm: num(raw.height_mm) ?? 0,
    fits: raw.fits !== false,
    score: num(raw.score) ?? 0,
    reason: str(raw.reason) ?? ''
  }
}

function suggestion(raw: unknown): Suggestion | null {
  if (!isRecord(raw)) return null
  const id = str(raw.id)
  const title = str(raw.title)
  if (!id || !title) return null
  return {
    id,
    kind: (str(raw.kind) ?? 'setting') as Suggestion['kind'],
    title,
    why: str(raw.why) ?? '',
    change: isRecord(raw.change) ? raw.change : {},
    effect: str(raw.effect),
    applied: raw.applied === true
  }
}

const stringMap = (v: unknown): Record<string, string> =>
  isRecord(v)
    ? Object.fromEntries(Object.entries(v).filter((e): e is [string, string] => typeof e[1] === 'string'))
    : {}

/** `printability.json`. Needs the chosen orientation; everything else degrades to empty. */
export function parsePrintability(text: string): PrintabilityReport | null {
  const raw = json(text)
  if (!isRecord(raw)) return null
  const chosen = orientation(raw.chosen)
  if (!chosen) return null
  const limits = isRecord(raw.limits) ? raw.limits : {}
  const volume = vec3(limits.build_volume_mm)
  const setup = isRecord(raw.setup) ? raw.setup : {}
  const ref = (
    r: unknown,
    kind: 'machine' | 'filament' | 'process'
  ): PrintabilityReport['setup']['machine'] => {
    const o = isRecord(r) ? r : {}
    return { kind, vendor: str(o.vendor) ?? '', name: str(o.name) ?? '' }
  }
  const cal = isRecord(raw.calibration) ? raw.calibration : {}
  return {
    schema_version: num(raw.schema_version) ?? 1,
    setup: {
      schema_version: 1,
      machine: ref(setup.machine, 'machine'),
      filament: ref(setup.filament, 'filament'),
      process: ref(setup.process, 'process'),
      bed_type: str(setup.bed_type) ?? '',
      confirmed: setup.confirmed === true,
      note: str(setup.note)
    },
    limits: {
      build_volume_mm: volume ?? [0, 0, 0],
      nozzle_diameter_mm: num(limits.nozzle_diameter_mm) ?? 0,
      line_width_mm: num(limits.line_width_mm) ?? 0,
      layer_height_mm: num(limits.layer_height_mm) ?? 0,
      bed_type: str(limits.bed_type) ?? ''
    },
    calibration: {
      machine: ref(cal.machine, 'machine'),
      filament: ref(cal.filament, 'filament'),
      max_overhang_deg: num(cal.max_overhang_deg) ?? 45,
      max_bridge_mm: num(cal.max_bridge_mm) ?? 10,
      min_clearance_mm: num(cal.min_clearance_mm) ?? 0.3,
      hole_shrink_mm: num(cal.hole_shrink_mm) ?? 0,
      measured: cal.measured === true
    },
    orientations: arr(raw.orientations)
      .map(orientation)
      .filter((o): o is Orientation => o !== null),
    chosen,
    findings: arr(raw.findings)
      .map(finding)
      .filter((f): f is Finding => f !== null),
    suggestions: arr(raw.suggestions)
      .map(suggestion)
      .filter((s): s is Suggestion => s !== null),
    overrides: isRecord(raw.overrides) ? raw.overrides : {},
    override_reasons: stringMap(raw.override_reasons)
  }
}

/** `slice.json`. */
export function parseSliceDoc(text: string): SliceDoc | null {
  const raw = json(text)
  if (!isRecord(raw) || !isRecord(raw.report)) return null
  const r = raw.report
  const time = num(r.print_time_s)
  if (time === null) return null
  return {
    schema_version: num(raw.schema_version) ?? 1,
    report: {
      print_time_s: time,
      filament_mm: num(r.filament_mm) ?? 0,
      filament_g: num(r.filament_g),
      layers: num(r.layers) ?? 0,
      support_used: r.support_used === true,
      support_filament_mm: num(r.support_filament_mm),
      warnings: arr(r.warnings).filter((w): w is string => typeof w === 'string'),
      effective: isRecord(r.effective) ? r.effective : {}
    },
    slicer_version: str(raw.slicer_version) ?? '',
    machine: str(raw.machine) ?? '',
    filament: str(raw.filament) ?? '',
    process: str(raw.process) ?? '',
    bed_type: str(raw.bed_type) ?? '',
    overrides: isRecord(raw.overrides) ? raw.overrides : {},
    override_reasons: stringMap(raw.override_reasons),
    orientation_rpy_deg: vec3(raw.orientation_rpy_deg),
    stl_sha256: str(raw.stl_sha256) ?? '',
    gcode_sha256: str(raw.gcode_sha256) ?? '',
    verified: raw.verified === true,
    mismatches: arr(raw.mismatches).filter(isRecord),
    warnings: arr(raw.warnings).filter((w): w is string => typeof w === 'string'),
    height_mm: num(raw.height_mm) ?? 0,
    layer_height_mm: num(raw.layer_height_mm) ?? 0
  }
}

/** `feedback.json`. */
export function parseFeedback(text: string): FeedbackReport | null {
  const raw = json(text)
  if (!isRecord(raw)) return null
  const time = num(raw.print_time_s)
  if (time === null) return null
  return {
    schema_version: num(raw.schema_version) ?? 1,
    print_time_s: time,
    filament_g: num(raw.filament_g),
    support_fraction: num(raw.support_fraction) ?? 0,
    suggestions: arr(raw.suggestions)
      .map(suggestion)
      .filter((s): s is Suggestion => s !== null),
    summary: str(raw.summary) ?? ''
  }
}

export interface HeatFinding {
  id: string
  kind: string
  severity: Finding['severity']
  message: string
  regions: Region[]
}

export interface Heatmap {
  orientation: { label: string; rpyDeg: [number, number, number] }
  findings: HeatFinding[]
}

/** `printability_heatmap.json`: `{orientation, findings[{id,kind,severity,message,regions[]}]}`, mm of the oriented model. */
export function parseHeatmap(text: string): Heatmap | null {
  const raw = json(text)
  if (!isRecord(raw) || !Array.isArray(raw.findings)) return null
  const o = isRecord(raw.orientation) ? raw.orientation : {}
  const findings: HeatFinding[] = []
  for (const f of raw.findings) {
    if (!isRecord(f) || !str(f.id)) continue
    const regions = arr(f.regions)
      .map(region)
      .filter((r): r is Region => r !== null)
    if (regions.length === 0) continue
    findings.push({
      id: f.id as string,
      kind: str(f.kind) ?? '',
      severity: (SEVERITIES.has(String(f.severity)) ? f.severity : 'info') as Finding['severity'],
      message: str(f.message) ?? '',
      regions
    })
  }
  return { orientation: { label: str(o.label) ?? '', rpyDeg: vec3(o.rpy_deg) ?? [0, 0, 0] }, findings }
}

// Tolerant reader of `brief.json` (core/src/cadai_core/brief.py `DesignBrief`). The file is produced by the AI
// and checked by the daemon, but the UI never trusts its shape: a missing or wrong field degrades to "not shown",
// it never throws.

export type Vec3 = readonly [number, number, number]

/** Where a number came from (`Source` in brief.py). `null` = missing or not one of the four known values. */
export type DimSource = 'user' | 'standard' | 'derived' | 'inferred'

export interface BriefDim {
  value: number
  tol: number | null
  unit: string
  source: DimSource | null
  confirmed: boolean
  critical: boolean
  note: string | null
}

export interface BriefHole {
  id: string
  diameter: BriefDim | null
  position: Vec3 | null
  axis: Vec3 | null
  through: boolean | null
  depth: BriefDim | null
}

export interface BriefParameter {
  name: string
  label: string
  dim: BriefDim
}

export interface Brief {
  title: string
  summary: string
  route: string | null
  placement: string | null
  /** X, Y, Z size expectations (an entry is null when the file has none). */
  size: readonly [BriefDim | null, BriefDim | null, BriefDim | null]
  parameters: readonly BriefParameter[]
  holes: readonly BriefHole[]
  assumptions: readonly string[]
  openQuestions: readonly string[]
  purpose: string | null
  material: string | null
  volumeMm3: number | null
}

export type BriefResult = { ok: true; brief: Brief } | { ok: false; reason: string }

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v)
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v.trim() !== '' ? v : null)
const strings = (v: unknown): string[] =>
  Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string' && x.trim() !== '') : []

export function vec3(v: unknown): Vec3 | null {
  if (!Array.isArray(v) || v.length !== 3) return null
  const x = num(v[0])
  const y = num(v[1])
  const z = num(v[2])
  return x === null || y === null || z === null ? null : [x, y, z]
}

const SOURCES: readonly string[] = ['user', 'standard', 'derived', 'inferred']

export function parseDim(v: unknown): BriefDim | null {
  if (!isRecord(v)) return null
  const value = num(v.value)
  if (value === null) return null
  const source = typeof v.source === 'string' && SOURCES.includes(v.source) ? (v.source as DimSource) : null
  return {
    value,
    tol: num(v.tol),
    unit: str(v.unit) ?? 'mm',
    source,
    // User values count as confirmed by definition (brief.py).
    confirmed: v.confirmed === true || source === 'user',
    critical: v.critical !== false,
    note: str(v.note)
  }
}

function parseHole(v: unknown, index: number): BriefHole | null {
  if (!isRecord(v)) return null
  return {
    id: str(v.id) ?? `delik ${index + 1}`,
    diameter: parseDim(v.diameter),
    position: vec3(v.position),
    axis: vec3(v.axis),
    through: typeof v.through === 'boolean' ? v.through : null,
    depth: parseDim(v.depth)
  }
}

export function parseBrief(text: string): BriefResult {
  let raw: unknown
  try {
    raw = JSON.parse(text)
  } catch {
    return { ok: false, reason: 'Tasarım özeti okunamadı (dosya geçerli JSON değil).' }
  }
  if (!isRecord(raw)) return { ok: false, reason: 'Tasarım özeti okunamadı (beklenen yapıda değil).' }
  const exp = isRecord(raw.expectations) ? raw.expectations : {}
  const intent = isRecord(raw.intent) ? raw.intent : {}
  const sizeRaw = Array.isArray(exp.size) ? exp.size : []
  const size: [BriefDim | null, BriefDim | null, BriefDim | null] = [
    parseDim(sizeRaw[0]),
    parseDim(sizeRaw[1]),
    parseDim(sizeRaw[2])
  ]
  const parameters: BriefParameter[] = []
  for (const p of Array.isArray(raw.parameters) ? raw.parameters : []) {
    if (!isRecord(p)) continue
    const dim = parseDim(p.dim)
    const name = str(p.name)
    if (dim && name) parameters.push({ name, label: str(p.label) ?? name, dim })
  }
  const holes: BriefHole[] = []
  for (const [i, h] of (Array.isArray(exp.holes) ? exp.holes : []).entries()) {
    const hole = parseHole(h, i)
    if (hole) holes.push(hole)
  }
  const placement = isRecord(raw.placement) ? str(raw.placement.description) : null
  const brief: Brief = {
    title: str(raw.title) ?? '',
    summary: str(raw.summary) ?? '',
    route: str(raw.route),
    placement,
    size,
    parameters,
    holes,
    assumptions: strings(raw.assumptions),
    openQuestions: strings(raw.open_questions),
    purpose: str(intent.purpose),
    material: str(intent.material_hint),
    volumeMm3: num(exp.volume_mm3)
  }
  const empty =
    !brief.title && !brief.summary && !size.some(Boolean) && parameters.length === 0 && holes.length === 0
  return empty
    ? { ok: false, reason: 'Tasarım özetinde gösterilecek bir şey bulunamadı.' }
    : { ok: true, brief }
}

export const SOURCE_TEXT: Record<DimSource, string> = {
  user: 'Kullanıcı',
  standard: 'Standart',
  derived: 'Hesaplandı',
  inferred: 'Tahmin'
}

/** A guess the user has not confirmed: the one case that must stand out (SPEC: never pass a guess off as a fact). */
export const isUnconfirmedGuess = (d: BriefDim): boolean => d.source === 'inferred' && !d.confirmed

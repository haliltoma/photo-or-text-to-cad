/** One shape for "what will be printed with": from a card text, from resolved profiles or from the saved setup. */
import type { PrintSetup, ProfileItem, ProfileResolve, SetupResponse } from '../api'
import { formatLayer, formatNozzle, formatTemp, formatVolume } from './printFormat'
import { type SetupCardData, rowValue } from './setupCard'

export interface SetupSummary {
  machine: string | null
  filament: string | null
  process: string | null
  plate: string | null
  nozzleMm: number | null
  volume: readonly number[] | null
  layerMm: number | null
  /** Ready-to-show lines. */
  nozzleTemp: string | null
  bedTemp: string | null
  warnings: string[]
}

export const EMPTY_SUMMARY: SetupSummary = {
  machine: null,
  filament: null,
  process: null,
  plate: null,
  nozzleMm: null,
  volume: null,
  layerMm: null,
  nozzleTemp: null,
  bedTemp: null,
  warnings: []
}

const numOr = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)

export function summaryFromResolve(
  res: ProfileResolve | null,
  chosen: { machine?: string; filament?: string; process?: string; plate?: string | null }
): SetupSummary {
  if (!res) return { ...EMPTY_SUMMARY, ...pickNames(chosen) }
  const t = res.temperatures
  const layer =
    numOr(res.limits?.layer_height_mm) ??
    numOr(res.process?.values.layer_height) ??
    layerFromName(chosen.process ?? res.process?.name ?? '')
  const volume =
    res.limits?.build_volume_mm ??
    (Array.isArray(res.machine?.values.bed_size_mm)
      ? [...(res.machine!.values.bed_size_mm as number[]), numOr(res.machine!.values.printable_height) ?? 0]
      : null)
  const plate = chosen.plate ?? t?.plate ?? res.bed?.bed_type ?? null
  return {
    ...pickNames(chosen),
    plate,
    nozzleMm: numOr(res.limits?.nozzle_diameter_mm) ?? numOr(res.machine?.values.nozzle_diameter),
    volume,
    layerMm: layer,
    nozzleTemp: t ? formatTemp(t.nozzle_c, t.nozzle_initial_c) : null,
    bedTemp: t ? (t.plate ? formatTemp(t.bed_c, t.bed_initial_c) : null) : null,
    warnings: t?.warnings.map((w) => [w.message, w.hint].filter(Boolean).join(' ')) ?? []
  }
}

function pickNames(c: {
  machine?: string
  filament?: string
  process?: string
}): Pick<SetupSummary, 'machine' | 'filament' | 'process'> {
  const strip = (s?: string): string | null => (s ? s.slice(s.indexOf('/') + 1) : null)
  return { machine: strip(c.machine), filament: strip(c.filament), process: strip(c.process) }
}

export function summaryFromCard(card: SetupCardData): SetupSummary {
  const nozzle = /([\d.,]+)/.exec(rowValue(card, 'Nozül') ?? '')
  const volume = (rowValue(card, 'Tabla hacmi') ?? '').match(/[\d.,]+/g)
  const process = rowValue(card, 'Süreç')
  const layer = /katman\s+([\d.,]+)/i.exec(process ?? '')
  const toNum = (s: string | undefined): number | null => {
    const n = Number((s ?? '').replace(',', '.'))
    return Number.isFinite(n) && s ? n : null
  }
  return {
    machine: rowValue(card, 'Yazıcı'),
    filament: rowValue(card, 'Filament'),
    process: process ? process.replace(/\s*\(katman[^)]*\)\s*$/i, '') : null,
    plate: rowValue(card, 'Tabla tipi'),
    nozzleMm: toNum(nozzle?.[1]),
    volume: volume && volume.length >= 3 ? volume.slice(0, 3).map((v) => toNum(v) ?? 0) : null,
    layerMm: toNum(layer?.[1]),
    nozzleTemp: rowValue(card, 'Nozül sıcaklığı'),
    bedTemp: rowValue(card, 'Tabla sıcaklığı'),
    warnings: card.warnings
  }
}

/** The lines of a summary, in the order a person checks them. */
export function summaryRows(s: SetupSummary): { label: string; value: string }[] {
  const rows: { label: string; value: string | null }[] = [
    { label: 'Yazıcı', value: s.machine },
    { label: 'Nozül', value: s.nozzleMm !== null ? `${formatNozzle(s.nozzleMm)} mm` : null },
    { label: 'Tabla hacmi', value: s.volume ? formatVolume(s.volume) : null },
    { label: 'Filament', value: s.filament },
    {
      label: 'Kalite',
      value: s.process
        ? `${s.process}${s.layerMm !== null ? ` (katman ${formatLayer(s.layerMm)} mm)` : ''}`
        : null
    },
    { label: 'Tabla tipi', value: s.plate },
    { label: 'Nozül sıcaklığı', value: s.nozzleTemp },
    { label: 'Tabla sıcaklığı', value: s.bedTemp }
  ]
  return rows.filter((r): r is { label: string; value: string } => r.value !== null && r.value !== '')
}

export function layerFromName(name: string): number | null {
  const m = /(\d+[.,]\d+)\s*mm/i.exec(name)
  if (!m) return null
  const n = Number(m[1]!.replace(',', '.'))
  return Number.isFinite(n) ? n : null
}

const BRANDS = [
  'Bambu Lab',
  'Prusa',
  'Creality',
  'Voron',
  'Anycubic',
  'Elegoo',
  'Flashforge',
  'Sovol',
  'Qidi',
  'Artillery',
  'Ratrig',
  'Snapmaker'
]

/** "Prusa MK4S 0.4 nozzle" -> "MK4S". */
export function machineShortName(name: string, vendor = ''): string {
  let n = name.replace(/\s*\d+(?:[.,]\d+)?\s*(?:mm\s*)?nozzle\s*$/i, '').trim()
  for (const b of [vendor, ...BRANDS]) {
    if (b && n.toLowerCase().startsWith(`${b.toLowerCase()} `)) {
      n = n.slice(b.length + 1).trim()
      break
    }
  }
  return n || name
}

const MATERIALS = ['PETG', 'PLA', 'ABS', 'ASA', 'TPU', 'PVA', 'HIPS', 'PA', 'PC', 'PET']

export function materialOf(filamentName: string, hint?: string | null): string {
  if (hint) return hint.toUpperCase()
  const upper = filamentName.toUpperCase()
  return MATERIALS.find((m) => new RegExp(`(^|[^A-Z])${m}([^A-Z]|$)`).test(upper)) ?? ''
}

/** "MK4S · PETG · 0,20" for the top bar. */
export function printerBadge(setup: SetupResponse | null): string | null {
  const s: PrintSetup | null = setup?.setup ?? null
  if (!s) return null
  const layer = layerFromName(s.process.name)
  const parts = [
    machineShortName(s.machine.name, s.machine.vendor),
    materialOf(s.filament.name, setup?.temperatures?.material ?? null),
    layer !== null ? formatLayer(layer) : ''
  ].filter(Boolean)
  return parts.join(' · ')
}

const MATERIAL_ORDER = ['PLA', 'PETG', 'ABS', 'ASA', 'TPU', 'PA', 'PC', 'PET', 'PVA', 'HIPS']

export interface FilamentGroup {
  /** Material type ("PLA") or "Diğer". */
  material: string
  items: ProfileItem[]
}

/** Compatible filaments grouped by material; the "unknown compatibility" ones come separately (and honestly). */
export function groupFilaments(items: readonly ProfileItem[]): {
  known: FilamentGroup[]
  unknown: ProfileItem[]
} {
  const unknown = items.filter((i) => i.compat === 'unknown')
  const known = new Map<string, ProfileItem[]>()
  for (const item of items) {
    if (item.compat === 'unknown' || item.compat === 'no') continue
    const m = materialOf(item.name) || 'Diğer'
    known.set(m, [...(known.get(m) ?? []), item])
  }
  const order = (m: string): number => {
    const i = MATERIAL_ORDER.indexOf(m)
    return i < 0 ? MATERIAL_ORDER.length : i
  }
  return {
    known: [...known.entries()]
      .sort((a, b) => order(a[0]) - order(b[0]) || a[0].localeCompare(b[0]))
      .map(([material, list]) => ({ material, items: list })),
    unknown
  }
}

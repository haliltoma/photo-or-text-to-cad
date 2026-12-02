/** Turkish formatting of print numbers: time, filament, temperatures, settings. Pure; never throws. */
import { formatNumber } from './format'

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)

/** 4320 -> "1 sa 12 dk", 2700 -> "45 dk", 40 -> "40 sn". Rounded to the minute from one minute on. */
export function formatPrintTime(seconds: number | null | undefined): string {
  if (!isNum(seconds) || seconds < 0) return '—'
  const total = Math.round(seconds)
  if (total < 60) return `${total} sn`
  const minutes = Math.floor((total + 30) / 60)
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  if (hours === 0) return `${rest} dk`
  return rest > 0 ? `${hours} sa ${rest} dk` : `${hours} sa`
}

/** 5200 mm, 15.5 g -> "5,2 m (15,5 g)". */
export function formatFilament(mm: number | null | undefined, grams: number | null | undefined): string {
  if (!isNum(mm)) return isNum(grams) ? `${formatNumber(grams, { maxFraction: 1 })} g` : '—'
  const metres = formatNumber(mm / 1000, { maxFraction: 2 })
  return isNum(grams) ? `${metres} m (${formatNumber(grams, { maxFraction: 1 })} g)` : `${metres} m`
}

/** 0.12 -> "%12". */
export function formatPercent(fraction: number | null | undefined): string {
  return isNum(fraction) ? `%${formatNumber(Math.round(fraction * 100))}` : '—'
}

/** 240, 245 -> "240 °C (ilk katman 245 °C)"; null -> "tanımsız". */
export function formatTemp(c: number | null | undefined, first?: number | null): string {
  if (!isNum(c)) return 'tanımsız'
  const base = `${formatNumber(c, { maxFraction: 1 })} °C`
  return isNum(first) && first !== c
    ? `${base} (ilk katman ${formatNumber(first, { maxFraction: 1 })} °C)`
    : base
}

/** 0.2 -> "0,20" (layer heights keep two decimals). */
export function formatLayer(mm: number | null | undefined): string {
  return isNum(mm) ? formatNumber(mm, { minFraction: 2, maxFraction: 2 }) : '—'
}

export function formatNozzle(mm: number | null | undefined): string {
  return isNum(mm) ? formatNumber(mm, { minFraction: 1, maxFraction: 2 }) : '—'
}

/** [250, 210, 220] -> "250 × 210 × 220 mm". */
export function formatVolume(v: readonly unknown[] | null | undefined): string {
  if (!v || v.length < 3 || !v.every(isNum)) return '—'
  return `${v.map((n) => formatNumber(n, { maxFraction: 0 })).join(' × ')} mm`
}

const SETTING_LABELS: Record<string, string> = {
  layer_height: 'katman yüksekliği',
  initial_layer_print_height: 'ilk katman yüksekliği',
  wall_loops: 'duvar sayısı',
  top_shell_layers: 'üst kabuk katmanı',
  bottom_shell_layers: 'alt kabuk katmanı',
  sparse_infill_density: 'dolgu oranı',
  sparse_infill_pattern: 'dolgu deseni',
  enable_support: 'destek',
  support_type: 'destek türü',
  brim_type: 'kenar (brim)',
  brim_width: 'kenar (brim) genişliği',
  speed_scale: 'hız çarpanı'
}

export const settingLabel = (key: string): string => SETTING_LABELS[key] ?? key

/** `enable_support: 1` -> "açık"; numbers with a decimal comma; anything else as text. */
export function settingValue(key: string, value: unknown): string {
  if (typeof value === 'boolean') return value ? 'açık' : 'kapalı'
  if (key === 'enable_support' && (value === 0 || value === 1 || value === '0' || value === '1'))
    return String(value) === '1' ? 'açık' : 'kapalı'
  if (isNum(value)) return formatNumber(value, { maxFraction: 2 })
  return value === null || value === undefined ? '—' : String(value)
}

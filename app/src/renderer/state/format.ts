/** Number parsing and Turkish formatting (SPEC §1: decimal comma, unit after a space, thin-space grouping). */

const DECIMAL = /^[+-]?(\d+([.,]\d*)?|[.,]\d+)$/

/**
 * Parses a user-typed decimal. Both "4,5" and "4.5" are accepted; anything ambiguous
 * ("1.234,5", "1,2,3", "4,5 mm", "") returns null so the form can ask again.
 */
export function parseDecimal(input: string): number | null {
  const text = input.trim()
  if (!DECIMAL.test(text)) return null
  const value = Number(text.replace(',', '.'))
  return Number.isFinite(value) ? value : null
}

const THIN_SPACE = ' '

/** `14920` -> `14 920` (thin space), decimal comma, at least `minFraction` digits. */
export function formatNumber(
  value: number,
  opts: { minFraction?: number; maxFraction?: number } = {}
): string {
  const min = opts.minFraction ?? 0
  const max = Math.max(min, opts.maxFraction ?? 3)
  const text = value.toLocaleString('en-US', {
    useGrouping: false,
    minimumFractionDigits: min,
    maximumFractionDigits: max
  })
  const [int = '', frac] = text.split('.')
  const grouped = int.replace(/^(-?)(\d+)$/, (_m, sign: string, digits: string) =>
    digits.length >= 5 ? sign + digits.replace(/\B(?=(\d{3})+(?!\d))/g, THIN_SPACE) : sign + digits
  )
  return frac === undefined ? grouped : `${grouped},${frac}`
}

/** Check values are `Any` on the wire: numbers get Turkish formatting, everything else is shown as text. */
export function formatValue(value: unknown, opts: { minFraction?: number } = {}): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'number')
    return formatNumber(value, { minFraction: opts.minFraction ?? (Number.isInteger(value) ? 0 : 2) })
  if (typeof value === 'string') return value
  return JSON.stringify(value)
}

/** Measured quantities (with a unit) show two decimals like "45,00 mm"; large values keep none ("14 920 mm³"). */
export function formatMeasured(value: unknown, unit: string | null | undefined): string {
  // A measured position or size vector reads like the texts around it: "(15; 0; 22)".
  if (
    Array.isArray(value) &&
    value.length > 0 &&
    value.every((v) => typeof v === 'number' && Number.isFinite(v))
  )
    return `(${(value as number[]).map((v) => formatNumber(Math.abs(v) < 5e-3 ? 0 : v, { maxFraction: 2 })).join('; ')})`
  if (typeof value === 'number' && unit)
    return formatNumber(value, { minFraction: Math.abs(value) < 1000 ? 2 : 0, maxFraction: 3 })
  return formatValue(value)
}

export function formatTolerance(value: unknown): string {
  if (typeof value === 'number')
    return `±${formatNumber(Math.abs(value), { minFraction: Number.isInteger(value) ? 0 : 2 })}`
  return formatValue(value)
}

/** 400 -> "0,4 sn", 38000 -> "38 sn", 72000 -> "1 dk 12 sn". */
export function formatDuration(ms: number): string {
  if (ms < 10_000) return `${formatNumber(Math.round(ms / 100) / 10, { maxFraction: 1 })} sn`
  const total = Math.round(ms / 1000)
  if (total < 60) return `${total} sn`
  const minutes = Math.floor(total / 60)
  const seconds = total % 60
  return seconds === 0 ? `${minutes} dk` : `${minutes} dk ${seconds} sn`
}

/** 125000 -> "02:05" (a running counter, minutes and seconds). */
export function formatClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const mm = String(Math.floor(total / 60)).padStart(2, '0')
  const ss = String(total % 60).padStart(2, '0')
  return `${mm}:${ss}`
}

/** 900 -> "900 B", 2048 -> "2,0 KB", 3 MiB -> "3,0 MB". */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${formatNumber(bytes / 1024, { minFraction: 1, maxFraction: 1 })} KB`
  return `${formatNumber(bytes / (1024 * 1024), { minFraction: 1, maxFraction: 1 })} MB`
}

export interface GaugeModel {
  /** All positions are percentages of the track width. */
  expected: number
  actual: number
  bandLeft: number
  bandWidth: number
  deviationLeft: number
  deviationWidth: number
  deviationLabel: string
  ticks: { at: number; label: string }[]
}

/** Layout of the expected/measured ruler; null when the values are not plain numbers. */
export function buildGauge(
  expected: unknown,
  actual: unknown,
  tolerance: unknown,
  unit: string
): GaugeModel | null {
  if (typeof expected !== 'number' || typeof actual !== 'number') return null
  const tol = typeof tolerance === 'number' ? Math.abs(tolerance) : 0
  const lo = Math.min(actual, expected - tol)
  const hi = Math.max(actual, expected + tol)
  const span = hi - lo || 1
  const min = lo - span * 0.12
  const max = hi + span * 0.12
  const pos = (v: number): number => ((v - min) / (max - min)) * 100
  const step = niceStep((max - min) / 4)
  const ticks: GaugeModel['ticks'] = []
  for (let t = Math.ceil(min / step) * step; t <= max + 1e-9; t += step) {
    ticks.push({ at: pos(t), label: formatNumber(Math.round(t / step) * step, { maxFraction: 2 }) })
  }
  const dev = actual - expected
  const left = Math.min(pos(actual), pos(expected))
  const sign = dev > 0 ? '+' : dev < 0 ? '−' : ''
  return {
    expected: pos(expected),
    actual: pos(actual),
    bandLeft: pos(expected),
    bandWidth: Math.max(0, pos(expected + tol) - pos(expected - tol)),
    deviationLeft: left,
    deviationWidth: Math.abs(pos(actual) - pos(expected)),
    deviationLabel: `${sign}${formatNumber(Math.abs(dev), { minFraction: 2 })} ${unit}`.trim(),
    ticks
  }
}

function niceStep(raw: number): number {
  const pow = 10 ** Math.floor(Math.log10(raw))
  const f = raw / pow
  return (f < 1.5 ? 1 : f < 3.5 ? 2 : f < 7.5 ? 5 : 10) * pow
}

/** 3000 -> "az önce", 45000 -> "45 sn önce", 4 min -> "4 dk önce", 3 h -> "3 sa önce" (a last-seen age). */
export function formatAgo(ms: number): string {
  const sec = Math.max(0, Math.round(ms / 1000))
  if (sec < 5) return 'az önce'
  if (sec < 60) return `${sec} sn önce`
  const min = Math.floor(sec / 60)
  if (min < 60) return `${min} dk önce`
  const hours = Math.floor(min / 60)
  if (hours < 48) return `${hours} sa önce`
  return `${Math.floor(hours / 24)} gün önce`
}

const MONTHS = [
  'Ocak',
  'Şubat',
  'Mart',
  'Nisan',
  'Mayıs',
  'Haziran',
  'Temmuz',
  'Ağustos',
  'Eylül',
  'Ekim',
  'Kasım',
  'Aralık'
]

/** "2026-12-02" -> "2 Aralık 2026" (fixed table: no dependence on the runtime's locale data). */
export function formatDateTr(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso)
  if (!m) return iso
  const month = MONTHS[Number(m[2]) - 1]
  return month ? `${Number(m[3])} ${month} ${m[1]}` : iso
}

/** Ordering, grouping and plain-language text of printability findings. Pure. */
import type { Finding, FindingKind, PrintabilityReport, Severity } from '../api'
import type { IconName } from '../components/Icon'
import { formatNumber } from './format'
import { formatNozzle } from './printFormat'

export const SEVERITY_ORDER: readonly Severity[] = ['blocking', 'needs_setting', 'warning', 'info']

export const SEVERITY_TEXT: Record<Severity, { label: string; icon: IconName; hint: string }> = {
  blocking: { label: 'Engel', icon: 'failed', hint: 'Böyle basılamaz.' },
  needs_setting: { label: 'Ayar gerekli', icon: 'gear', hint: 'Bir ayar açılırsa basılır.' },
  warning: { label: 'Uyarı', icon: 'accept', hint: 'Basılır; kalite ya da dayanım düşebilir.' },
  info: { label: 'Bilgi', icon: 'info', hint: 'Bilgi için.' }
}

/** Most serious first; findings of one severity keep the report's own order. */
export function sortFindings(findings: readonly Finding[]): Finding[] {
  const rank = (s: Severity): number => {
    const i = SEVERITY_ORDER.indexOf(s)
    return i < 0 ? SEVERITY_ORDER.length : i
  }
  return findings
    .map((f, i) => ({ f, i }))
    .sort((a, b) => rank(a.f.severity) - rank(b.f.severity) || a.i - b.i)
    .map((x) => x.f)
}

export interface FindingGroup {
  severity: Severity
  findings: Finding[]
}

/** Groups in severity order; empty groups are left out. */
export function groupFindings(findings: readonly Finding[]): FindingGroup[] {
  const sorted = sortFindings(findings)
  return SEVERITY_ORDER.map((severity) => ({
    severity,
    findings: sorted.filter((f) => f.severity === severity)
  })).filter((g) => g.findings.length > 0)
}

/** The verdict line: blocking wins, then settings, then warnings, else all clear. */
export function verdictOf(findings: readonly Finding[]): {
  tone: 'failed' | 'waiting' | 'warn' | 'passed'
  text: string
} {
  const count = (s: Severity): number => findings.filter((f) => f.severity === s).length
  const blocking = count('blocking')
  const needs = count('needs_setting')
  const warn = count('warning')
  if (blocking > 0)
    return {
      tone: 'failed',
      text: `Bu parça şimdiki haliyle basılamaz: ${blocking} engel var.`
    }
  if (needs > 0)
    return {
      tone: 'waiting',
      text: `Basılabilir; ama ${needs} ayar gerekiyor. Hat bu ayarları kendisi uygular.`
    }
  if (warn > 0) return { tone: 'warn', text: `Basılabilir; ${warn} uyarı var.` }
  return { tone: 'passed', text: 'Basılabilir; sorun bulunmadı.' }
}

/** Lengths under 10 mm keep two decimals ("0,40 mm"); big numbers and areas need none. */
function measure(value: number | null, unit: string | null): string {
  if (value === null) return '—'
  const small = unit === 'mm' && Math.abs(value) < 10
  const text = formatNumber(value, small ? { minFraction: 2, maxFraction: 2 } : { maxFraction: 1 })
  return `${text}${unit ? ` ${unit}` : ''}`
}

/** "Ölçülen: 0,40 mm" (null when the finding carries no number). */
export function measuredText(f: Finding): string | null {
  return f.value === null ? null : measure(f.value, f.unit)
}
export function thresholdText(f: Finding): string | null {
  return f.threshold === null ? null : measure(f.threshold, f.unit)
}

/** Where the threshold of a finding comes from, in the user's words. */
export function thresholdSource(f: Finding, r: PrintabilityReport | null): string | null {
  if (f.threshold === null) return null
  const kind: FindingKind = f.kind
  const lim = r?.limits
  const cal = r?.calibration
  const generic = cal && !cal.measured ? ' (genel varsayılan; ölçülmedi)' : ''
  switch (kind) {
    case 'build_volume':
      return lim
        ? `yazıcınızın tabla hacmi ${formatNumber(lim.build_volume_mm.map(Number)[0] ?? 0, { maxFraction: 0 })} mm`
        : 'yazıcınızın tabla hacmi'
    case 'thin_wall':
    case 'small_feature':
      return lim
        ? `yazıcınızın hat genişliği ${formatNumber(lim.line_width_mm, { maxFraction: 2 })} mm`
        : 'yazıcınızın hat genişliği'
    case 'overhang':
      return `kalibrasyon sınırı${generic}`
    case 'bridge':
      return `en uzun güvenli köprü${generic}`
    case 'clearance':
      return `en küçük boşluk${generic}`
    case 'small_hole':
      return lim ? `nozül çapı ${formatNozzle(lim.nozzle_diameter_mm)} mm` : 'nozül çapı'
    case 'layer_height':
      return lim ? `nozül çapı ${formatNozzle(lim.nozzle_diameter_mm)} mm` : 'nozül çapı'
    case 'bed_contact':
      return 'tabla temasının alt sınırı'
    default:
      return 'hattın kendi eşiği'
  }
}

/** Honest labels for how a number was found. */
export function methodText(f: Finding): string {
  return f.method ? `yöntem: ${f.method}` : ''
}

/** The overrides the line will apply, with the reason for each (reason falls back to a plain line). */
export function appliedSettings(
  r: PrintabilityReport
): { key: string; value: unknown; reason: string | null }[] {
  return Object.entries(r.overrides).map(([key, value]) => ({
    key,
    value,
    reason: r.override_reasons[key] ?? null
  }))
}

/** Findings that have a place on the model, for the 3D view. */
export const hasPlace = (f: Finding): boolean => f.regions.length > 0

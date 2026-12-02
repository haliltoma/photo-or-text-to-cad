/** What the slicer set-up looks like to the user, derived from `GET /v1/print/status`. Pure. */
import type { PrintStatus } from '../api'

export type SlicerStage = 'preparing' | 'downloading' | 'verifying'

export interface SlicerView {
  /**
   * - `unknown`: not asked yet; `unavailable`: this daemon has no print support
   * - `missing`: no slicer and no install running (auto-install off or not started yet)
   * - `working`: an install/update runs; `failed`: the last one failed; `ready`: a slicer is active.
   */
  phase: 'unknown' | 'unavailable' | 'missing' | 'working' | 'failed' | 'ready'
  stage: SlicerStage | null
  /** 0..1 while downloading, else null (unknown: show a calm indeterminate bar). */
  progress: number | null
  /** Seconds since the job started, or null. */
  elapsedS: number | null
  active: string | null
  previous: string | null
  failure: SlicerFailure | null
  /** An update (not the first install) is the one running: the slicer itself keeps working. */
  isUpdate: boolean
  updateAvailable: string | null
}

export type FailureKind = 'offline' | 'checksum' | 'smoke' | 'other'

export interface SlicerFailure {
  kind: FailureKind
  /** Plain Turkish, for people. */
  title: string
  /** What the user can do. */
  help: string
  /** The daemon's own sentence, for the "ayrıntı" disclosure. */
  detail: string
  /** The previous version is still in use. */
  keptPrevious: boolean
}

const OFFLINE =
  /urlerror|nodename|servname|name or service|timed? ?out|connection|network|offline|getaddrinfo|resolve|ssl|certificate|unreachable|ağ|internet/i
const CHECKSUM = /sha-?256|checksum|digest|hash|mismatch|corrupt|truncated|bozuk|eksik indir/i
const SMOKE = /smoke|duman|trial|deneme|bed_temperature_plausible|golden|güvenli|not safe/i

export function classifyFailure(detail: string, active: string | null): SlicerFailure {
  const kept = active !== null
  const keptLine = kept ? ' Önceki sürüm kullanılıyor.' : ''
  let kind: FailureKind = 'other'
  if (SMOKE.test(detail)) kind = 'smoke'
  else if (CHECKSUM.test(detail)) kind = 'checksum'
  else if (OFFLINE.test(detail)) kind = 'offline'
  switch (kind) {
    case 'offline':
      return {
        kind,
        title: 'İnternete ulaşılamadı.',
        help: `Bağlantını kontrol et, sonra yeniden dene. Model üretmek için dilimleyici gerekmez.${keptLine}`,
        detail,
        keptPrevious: kept
      }
    case 'checksum':
      return {
        kind,
        title: 'İndirilen dosya bozuk çıktı.',
        help: `Yeniden dene; dosya baştan indirilir.${keptLine}`,
        detail,
        keptPrevious: kept
      }
    case 'smoke':
      return {
        kind,
        title: 'Bu sürüm güvenli bulunmadı.',
        help: kept
          ? 'Deneme dilimi başarısız oldu; önceki sürüm kullanılıyor. Yeni bir sürüm çıkınca yeniden denenir.'
          : 'Deneme dilimi başarısız oldu. Yeniden dene; sürerse yeni bir sürüm çıkmasını bekle.',
        detail,
        keptPrevious: kept
      }
    default:
      return {
        kind,
        title: 'Dilimleyici kurulamadı.',
        help: `Yeniden dene. Sürerse ayrıntıyı destek için sakla.${keptLine}`,
        detail,
        keptPrevious: kept
      }
  }
}

export function slicerView(status: PrintStatus | null, now: number = Date.now() / 1000): SlicerView {
  if (!status) {
    return {
      phase: 'unknown',
      stage: null,
      progress: null,
      elapsedS: null,
      active: null,
      previous: null,
      failure: null,
      isUpdate: false,
      updateAvailable: null
    }
  }
  const job = status.update_job
  const active = status.slicer?.active ?? null
  const base = {
    active,
    previous: status.slicer?.previous ?? null,
    updateAvailable: status.update?.update_available && status.update.latest ? status.update.latest : null
  }
  if (job?.state === 'running') {
    const progress = typeof job.progress === 'number' ? job.progress : null
    const stage: SlicerStage = progress === null ? 'preparing' : progress < 1 ? 'downloading' : 'verifying'
    return {
      ...base,
      phase: 'working',
      stage,
      progress,
      elapsedS: typeof job.started_at === 'number' ? Math.max(0, now - job.started_at) : null,
      failure: null,
      isUpdate: active !== null
    }
  }
  if (job?.state === 'failed') {
    const detail = job.result?.error ?? job.message ?? ''
    return {
      ...base,
      phase: 'failed',
      stage: null,
      progress: null,
      elapsedS: null,
      failure: classifyFailure(`${detail} ${job.message ?? ''}`, active),
      isUpdate: active !== null
    }
  }
  return {
    ...base,
    phase: active ? 'ready' : 'missing',
    stage: null,
    progress: null,
    elapsedS: null,
    failure: null,
    isUpdate: false
  }
}

/** A short line for the status bar and Ayarlar. */
export function slicerLine(v: SlicerView): string {
  const pct = v.progress !== null ? ` %${Math.round(v.progress * 100)}` : ''
  switch (v.phase) {
    case 'working':
      if (v.stage === 'downloading') return `Dilimleyici hazırlanıyor: indiriliyor${pct}`
      if (v.stage === 'verifying') return 'Dilimleyici hazırlanıyor: doğrulanıyor ve deneme dilimi'
      return 'Dilimleyici hazırlanıyor'
    case 'failed':
      return v.failure?.keptPrevious
        ? 'Dilimleyici güncellenemedi; önceki sürüm kullanılıyor'
        : 'Dilimleyici kurulamadı'
    case 'ready':
      return `Dilimleyici hazır (${v.active})`
    case 'missing':
      return 'Dilimleyici kurulu değil'
    default:
      return ''
  }
}

/** "1 dk 05 sn" for the unknown-progress case. */
export function elapsedText(seconds: number | null): string {
  if (seconds === null) return ''
  const s = Math.floor(seconds)
  if (s < 60) return `${s} sn`
  return `${Math.floor(s / 60)} dk ${String(s % 60).padStart(2, '0')} sn`
}

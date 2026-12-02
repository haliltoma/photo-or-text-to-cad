import { AGENT_TEXT } from './agentText'
import type { CheckStatus, RunStatus, StationId, StationStatus, WorkKind } from '../api'

/** Line order and Turkish names (PRD section 6). Order must match `STATION_ORDER` in contracts.py. */
export const STATION_IDS: readonly StationId[] = [
  'intake',
  'analysis',
  'route',
  'build',
  'numeric_verify',
  'visual_verify',
  'mesh_prep',
  'printability',
  'slice',
  'feedback',
  'deliver'
]

export const STATION_NAMES: Record<StationId, string> = {
  intake: 'Kabul',
  analysis: 'Analiz',
  route: 'Yol seçimi',
  build: 'Üretim',
  numeric_verify: 'Sayısal doğrulama',
  visual_verify: 'Görsel doğrulama',
  mesh_prep: 'Mesh hazırlığı',
  printability: 'Basılabilirlik',
  slice: 'Dilimleme',
  feedback: 'Geri besleme',
  deliver: 'Teslim'
}

export const STATION_STATUS_TEXT: Record<StationStatus, string> = {
  pending: 'Bekliyor',
  running: 'Çalışıyor',
  passed: 'Geçti',
  passed_waived: 'Uyarıyla geçti',
  failed: 'Kaldı',
  waiting_user: 'Kullanıcı bekleniyor',
  waiting_agent: AGENT_TEXT.waiting,
  skipped: 'Atlandı'
}

export const CHECK_STATUS_TEXT: Record<CheckStatus, string> = {
  passed: 'Geçti',
  failed: 'Kaldı',
  not_checked: 'Kontrol edilmedi'
}

export const RUN_STATUS_TEXT: Record<RunStatus, string> = {
  idle: 'Boş',
  running: 'Hat çalışıyor',
  halted: 'Hat durdu',
  waiting_user: 'Kullanıcı bekleniyor',
  waiting_agent: AGENT_TEXT.waiting,
  completed: 'Tamamlandı',
  cancelled: 'İptal edildi'
}

/** What the station asks the AI for, in plain Turkish (the wire `kind`). */
export const WORK_KIND_TEXT: Record<WorkKind, string> = {
  design_brief: 'Tasarım özeti',
  model_source: 'Model kaynağı',
  visual_verdict: 'Görsel değerlendirme',
  other: 'Diğer iş'
}

export function workKindText(kind: string): string {
  return Object.hasOwn(WORK_KIND_TEXT, kind) ? WORK_KIND_TEXT[kind as WorkKind] : WORK_KIND_TEXT.other
}

export const ROUTE_TEXT: Record<string, string> = {
  parametric: 'Parametrik',
  image_to_3d: 'Görselden 3B',
  photogrammetry: 'Fotogrametri',
  existing_file: 'Hazır dosya'
}

/** Stations that let the line move on (contracts.py ADVANCING). */
export const isAdvancing = (s: StationStatus): boolean =>
  s === 'passed' || s === 'passed_waived' || s === 'skipped'

export function stationNumber(id: StationId): number {
  return STATION_IDS.indexOf(id) + 1
}

/** What a piece of work is called for the user: the print-setup request is "Baskı kurulumu", not "Diğer iş". */
export function workTitle(work: { id: string; kind: string }): string {
  return work.id === 'print_setup' ? 'Baskı kurulumu' : workKindText(work.kind)
}

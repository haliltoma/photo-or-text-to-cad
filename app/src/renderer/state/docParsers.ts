import { type Brief, parseBrief } from './designBrief'
import {
  type Delivery,
  type Geometry,
  type Verdict,
  parseDelivery,
  parseGeometry,
  parseVerdict
} from './runDocs'
import { type Parsed, asParsed } from './useArtifactDoc'
import { AGENT_TEXT } from './agentText'
import { type Heatmap, parseFeedback, parseHeatmap, parsePrintability, parseSliceDoc } from './printDocs'
import type { FeedbackReport, PrintabilityReport, SliceDoc } from '../api'

// Module-level so the hook dependencies stay stable.
export const parseBriefDoc = (text: string): Parsed<Brief> => {
  const r = parseBrief(text)
  return r.ok ? { ok: true, value: r.brief } : r
}
export const parseGeometryDoc = asParsed<Geometry>(parseGeometry, 'Ölçüm dosyası okunamadı.')
export const parseDeliveryDoc = asParsed<Delivery>(parseDelivery, 'Teslim raporu okunamadı.')
export const parseVerdictDoc = asParsed<Verdict>(parseVerdict, AGENT_TEXT.verdictUnreadable)
export const parsePrintabilityDoc = asParsed<PrintabilityReport>(
  parsePrintability,
  'Basılabilirlik raporu okunamadı.'
)
export const parseSliceJsonDoc = asParsed<SliceDoc>(parseSliceDoc, 'Dilimleme raporu okunamadı.')
export const parseFeedbackDoc = asParsed<FeedbackReport>(parseFeedback, 'Geri besleme raporu okunamadı.')
export const parseHeatmapDoc = asParsed<Heatmap>(parseHeatmap, 'Isı haritası okunamadı.')

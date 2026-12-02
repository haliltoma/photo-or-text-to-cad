/** The feedback question (`feedback.r<N>.<hash>`) as cards: numbered suggestions plus the three decisions. */
import type { FeedbackReport, Question } from '../api'

export interface FeedbackItem {
  /** 1-based, the number the daemon's answer format uses. */
  n: number
  title: string
  why: string | null
  effect: string | null
}

export interface FeedbackAsk {
  summary: string
  items: FeedbackItem[]
  /** After three applied rounds the daemon offers only "Böyle bas" and "Durdur". */
  canApply: boolean
  accept: string
  apply: string
  stop: string
}

const NUMBERED = /^\s*(\d+)\.\s+(.*)$/

/** Summary line(s) before "Öneriler:" and the numbered lines after it. */
function fromText(text: string): { summary: string; items: FeedbackItem[] } {
  const lines = text.split(/\r?\n/)
  const summary: string[] = []
  const items: FeedbackItem[] = []
  let inList = false
  for (const line of lines) {
    if (/^Öneriler:?\s*$/.test(line.trim())) {
      inList = true
      continue
    }
    const m = NUMBERED.exec(line)
    if (m && (inList || items.length > 0 || /^\d+\./.test(line.trim()))) {
      inList = true
      items.push({ n: Number(m[1]), title: m[2]!.trim(), why: null, effect: null })
    } else if (!inList && line.trim()) summary.push(line.trim())
  }
  return { summary: summary.join(' '), items }
}

export function feedbackAsk(question: Question, report: FeedbackReport | null): FeedbackAsk {
  const text = fromText(question.text)
  const opt = (prefix: string, fallback: string): string =>
    question.options.find((o) => o.toLowerCase().startsWith(prefix.toLowerCase())) ?? fallback
  const apply = opt('Önerileri uygula', 'Önerileri uygula')
  const canApply = question.options.some((o) => o.toLowerCase().startsWith('önerileri uygula'))
  let items = text.items
  // The report holds title, reason and effect apart; trust it only when it matches the numbered list.
  if (
    report &&
    report.suggestions.length > 0 &&
    (text.items.length === 0 || report.suggestions.length === text.items.length)
  ) {
    items = report.suggestions.map((s, i) => ({
      n: i + 1,
      title: s.title,
      why: s.why || null,
      effect: s.effect
    }))
  }
  return {
    summary: report?.summary || text.summary,
    items,
    canApply: canApply && items.length > 0,
    accept: opt('Böyle bas', 'Böyle bas'),
    apply: apply.split(':')[0]!.trim(),
    stop: opt('Durdur', 'Durdur')
  }
}

/** "Önerileri uygula: 1, 3". */
export function applyAnswer(applyLabel: string, picks: readonly number[]): string {
  return `${applyLabel}: ${[...picks].sort((a, b) => a - b).join(', ')}`
}

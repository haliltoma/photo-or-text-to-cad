/**
 * Which questions are the user's own decisions (core `daemon/decisions.py`, by id prefix: `Question` has no
 * field for it). With the default `human_decisions: app_only` only the app can answer them, so the app
 * marks them "senin kararın" and brings them forward.
 */
const DECISION_PREFIXES = [
  'brief.approve.',
  'print_setup_',
  'print_bed_',
  'feedback.',
  'visual_review'
] as const

export const isDecisionQuestion = (id: string): boolean => DECISION_PREFIXES.some((p) => id.startsWith(p))

export const isSetupQuestion = (id: string): boolean => id.startsWith('print_setup_')
export const isBedQuestion = (id: string): boolean => id.startsWith('print_bed_')
export const isFeedbackQuestion = (id: string): boolean => /^feedback\.r\d+\./.test(id)

import { DECISION_TEXT } from '../state/decisionText'
import { Icon } from './Icon'

interface Props {
  keyless: 'optional' | 'required' | null
  onRestart: () => void
  restarting: boolean
}

/**
 * Shown when the daemon was started by an AI client, so the app has no decision key for it and cannot (required)
 * or should not (optional) take the user's decisions yet. The app restarts the daemon by itself once no job runs.
 */
export function DecisionKeyBanner({ keyless, onRestart, restarting }: Props) {
  if (keyless === null) return null
  return (
    <div className="conn-banner" role="status" data-testid="decision-key-banner" data-mode={keyless}>
      <Icon name="running" className="st-running" />
      <span>{keyless === 'required' ? DECISION_TEXT.bannerRequired : DECISION_TEXT.bannerOptional}</span>
      <button
        type="button"
        className="btn btn-primary btn-sm"
        data-testid="take-over-daemon"
        aria-describedby="take-over-warn"
        disabled={restarting}
        onClick={onRestart}
      >
        {DECISION_TEXT.restartNow}
      </button>
      <span id="take-over-warn">{DECISION_TEXT.restartWarn}</span>
    </div>
  )
}

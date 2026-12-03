import { AI_TEXT } from '../state/aiText'
import { GUIDE_TEXT } from '../state/guideText'
import { Icon } from './Icon'

const T = GUIDE_TEXT.connect

/**
 * Step 2 body: one button that starts the AI inside the app. The step still ticks by itself, when the
 * app sees the AI attach to the line. Other programs are the "Gelişmiş" link to Ayarlar.
 */
export function GuideConnectStep({
  connected,
  wasConnected,
  aiRunning,
  onStartAi,
  onMoreDetails
}: {
  connected: boolean
  /** The step is ticked although nothing is attached right now. */
  wasConnected: boolean
  /** The AI session inside the app is running. */
  aiRunning: boolean
  onStartAi: () => void
  onMoreDetails: () => void
}) {
  return (
    <div className="g-connect" data-testid="guide-connect">
      <p
        className="g-status"
        role="status"
        data-testid="guide-connect-status"
        data-state={connected ? 'connected' : 'absent'}
      >
        <Icon name={connected ? 'passed' : 'pending'} className={connected ? 'st-passed' : 'st-pending'} />
        <b>{connected ? T.connected : wasConnected ? T.wasConnected : T.waiting}</b>
      </p>
      <p>{T.startLead}</p>
      <div className="g-actions">
        {aiRunning ? (
          <>
            <p data-testid="guide-ai-running">{T.running}</p>
            <button type="button" className="btn btn-sm" data-testid="guide-ai-show" onClick={onStartAi}>
              {T.showPanel}
            </button>
          </>
        ) : (
          <button type="button" className="btn btn-primary" data-testid="guide-ai-start" onClick={onStartAi}>
            {T.startButton}
          </button>
        )}
      </div>
      <p>{connected ? T.connectedLine : wasConnected ? T.wasConnectedLine : T.waitingLine}</p>
      <p>{T.mcpLine}</p>
      <p className="help" data-testid="guide-auto-warning">
        {AI_TEXT.autoModeWarning}
      </p>
      {connected ? null : (
        <details className="g-help" data-testid="guide-connect-help">
          <summary>{T.helpHeading}</summary>
          <ul className="cn-list">
            {T.helpItems.map((i) => (
              <li key={i}>{i}</li>
            ))}
          </ul>
        </details>
      )}
      <button type="button" className="btn btn-quiet btn-sm g-link" onClick={onMoreDetails}>
        {T.moreDetails}
      </button>
    </div>
  )
}

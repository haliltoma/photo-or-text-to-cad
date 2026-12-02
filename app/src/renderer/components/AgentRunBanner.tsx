import type { AgentRun } from '../state/appState'
import { Icon } from './Icon'
import { AGENT_TEXT } from '../state/agentText'

interface Props {
  offer: AgentRun | null
  onOpen: () => void
  onDismiss: () => void
}

/** An AI client (MCP) started a run while the user looks at another one: offered, never forced. */
export function AgentRunBanner({ offer, onOpen, onDismiss }: Props) {
  if (!offer) return null
  return (
    <div className="conn-banner agent-run" role="status" data-testid="agent-run-notice">
      <Icon name="running" className="st-running" />
      <span>
        {AGENT_TEXT.startedRun}
        <span className="help"> · {offer.projectName}</span>
      </span>
      <button type="button" className="btn btn-primary btn-sm" data-testid="agent-run-open" onClick={onOpen}>
        Aç
      </button>
      <button
        type="button"
        className="btn btn-quiet btn-sm"
        data-testid="agent-run-dismiss"
        onClick={onDismiss}
      >
        Kapat
      </button>
    </div>
  )
}

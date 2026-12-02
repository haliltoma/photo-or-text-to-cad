import { AGENT_TEXT } from '../state/agentText'
import type { AgentPresence } from '../state/agentPresence'
import { type ConnectionState, connectionStatus } from '../state/connection'
import type { RunState } from '../state/runState'
import { Icon } from './Icon'

const TEXT = {
  connecting: 'Daemon’a bağlanıyor',
  preparing: 'Daemon hazırlanıyor',
  connected: 'Daemon bağlı',
  lost: 'Bağlantı koptu'
} as const

export function Statusbar({
  connection,
  run,
  agent,
  slicer = null,
  onSlicer
}: {
  connection: ConnectionState
  run: RunState | null
  agent: AgentPresence
  /** The slicer's state in one short sentence (set-up progress, a problem, or "hazır"). */
  slicer?: { icon: 'running' | 'failed' | 'passed' | 'unchecked'; text: string } | null
  onSlicer?: () => void
}) {
  const status = connectionStatus(connection)
  const icon = status === 'connected' ? 'passed' : status === 'lost' ? 'failed' : 'running'
  return (
    <footer className="statusbar">
      <span data-testid="connection" data-status={status} role="status">
        <Icon
          name={icon}
          className={`st-${status === 'connected' ? 'passed' : status === 'lost' ? 'failed' : 'running'}${icon === 'running' ? ' spin' : ''}`}
        />
        {TEXT[status]}
      </span>
      {agent.connected ? (
        <span data-testid="mcp-badge" role="status">
          <Icon name="passed" className="st-passed" />
          {AGENT_TEXT.badge(agent.name)}
        </span>
      ) : null}
      {slicer ? (
        <button
          type="button"
          className="sb-chip"
          data-testid="slicer-chip"
          data-state={slicer.icon}
          title="Dilimleyici ayarlarını aç"
          onClick={onSlicer}
        >
          <Icon
            name={slicer.icon}
            className={`st-${slicer.icon === 'unchecked' ? 'not_checked' : slicer.icon}${slicer.icon === 'running' ? ' spin' : ''}`}
          />
          <span role="status">{slicer.text}</span>
        </button>
      ) : null}
      {run ? (
        <span className="mono" data-testid="run-meta">
          r-{run.runId.slice(0, 8)} · rev {run.revision} · olay {run.lastSeq}
        </span>
      ) : null}
      <span className="spacer" style={{ flex: 1 }} />
      <span>
        <kbd>F6</kbd> bölgeler
      </span>
      <span>
        <kbd>?</kbd> kısayollar
      </span>
    </footer>
  )
}

import { useContext } from 'react'
import { AGENT_TEXT } from '../state/agentText'
import { AI_TEXT } from '../state/aiText'
import { formatAgo, formatClock } from '../state/format'
import { STATION_NAMES, stationNumber, workTitle } from '../state/labels'
import { ControllerContext } from '../state/context'
import { SelfPick } from './SelfPick'
import type { Blocking } from '../state/selectors'
import { useNow } from '../state/useNow'
import type { ResumeView } from '../state/useAutoResume'
import { Icon } from './Icon'

interface Props {
  /** Station that waits, known from events even before the snapshot arrives. */
  station: Blocking['station']
  /** The snapshot's view of the stop (what is asked of the AI); null while it loads. */
  blocking: Blocking | null
  /** ISO time the station began waiting, or null when unknown. */
  since: string | null
  /** An AI client (MCP) is attached to the daemon right now. */
  agentConnected: boolean
  /** Its own name when the daemon reports one. */
  agentName: string | null
  enabled: boolean
  /** Opens Ayarlar > Yapay zekâ bağlantıları (advanced: another program). */
  onConnectAgent: () => void
  /** The AI session inside the app is running (it may not have attached to the line yet). */
  aiRunning: boolean
  /** Opens the app's own AI panel. */
  onStartAi: () => void
  onCancel: () => void
  /** The run, for per-run options shown next to the self-pick. */
  runId?: string | null
  /** What the AI session is doing (idle / working / not answering) and the manual "Devam ettir". Null: unknown. */
  resume?: ResumeView | null
  /** Starts a NEW AI session that continues this run (first message: "it is your turn on run ..."). */
  onStartResumed?: () => void
  /** A start / restart is in flight. */
  aiBusy?: boolean
}

/**
 * Waiting for the AI: the station needs work only the AI can supply. Not an error and nothing for the
 * user to fix, so it is calm: no alert role, no stop band, no action except stopping the whole line.
 * Every daemon-supplied string (instructions, work ids) is rendered as a text node only.
 */
export function DockAgent({
  station,
  blocking,
  since,
  agentConnected,
  agentName,
  enabled,
  onConnectAgent,
  aiRunning,
  onStartAi,
  onCancel,
  runId = null,
  resume = null,
  onStartResumed,
  aiBusy = false
}: Props) {
  const now = useNow()
  const work = blocking?.work ?? []
  const kinds = [...new Set(work.map((w) => workTitle(w)))]
  const controller = useContext(ControllerContext)
  const title = AGENT_TEXT.waitingFor(kinds)
  const waited = since ? formatClock(now - Date.parse(since)) : '—'
  const sessionHealth = resume?.health ?? (aiRunning ? 'working' : 'no_session')
  // A client attached from outside the app (no session of our own) is shown as working: its terminal is not ours to read.
  const health = sessionHealth === 'no_session' && agentConnected ? 'working' : sessionHealth
  const live = sessionHealth !== 'no_session'
  const startFresh = onStartResumed ?? onStartAi

  return (
    <section
      className="dock-agent"
      aria-labelledby="agentTitle"
      data-testid="dock-agent"
      data-agent={agentConnected ? 'connected' : 'absent'}
    >
      <div className="dock-head">
        <Icon name="agent" size={28} className="st-waiting_agent" />
        <div className="ttl">
          <h2 id="agentTitle" data-testid="agent-title">
            {title}
          </h2>
          <span className="where">
            İstasyon{' '}
            <b>
              {stationNumber(station)} · {STATION_NAMES[station]}
            </b>
            . Bekleme süresi{' '}
            <b data-testid="agent-elapsed" className="tnum">
              {waited}
            </b>
            {live ? (
              <>
                {' · '}
                <span data-testid="agent-last-activity" className="tnum">
                  {resume?.quietMs !== null && resume?.quietMs !== undefined
                    ? AGENT_TEXT.health.lastActivity(formatAgo(resume.quietMs))
                    : AGENT_TEXT.health.noActivity}
                </span>
              </>
            ) : null}
          </span>
        </div>
        <button type="button" className="btn" data-testid="cancel" disabled={!enabled} onClick={onCancel}>
          Hattı durdur
        </button>
      </div>

      {health === 'no_session' ? (
        <div className="agent-guide" data-testid="agent-absent">
          <p>
            <b>{AGENT_TEXT.completesStep}</b> {AGENT_TEXT.completesStepRest}
          </p>
          <p className="help">{AGENT_TEXT.startHelp}</p>
          <div className="agent-actions">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              data-testid="agent-ai-start"
              disabled={aiBusy}
              onClick={startFresh}
            >
              {AI_TEXT.dockStart}
            </button>
            <button
              type="button"
              className="btn btn-quiet btn-sm"
              data-testid="agent-connect"
              onClick={onConnectAgent}
            >
              {AGENT_TEXT.connectHint}
            </button>
          </div>
          <p className="help">{AGENT_TEXT.connectHintHelp}</p>
        </div>
      ) : health === 'asking' ? (
        <div className="agent-guide ai-asking" role="alert" data-testid="agent-asking" data-health="asking">
          <p>
            <Icon name="waiting" size={16} className="st-waiting" /> <b>{AGENT_TEXT.health.asking}</b>{' '}
            {AGENT_TEXT.health.askingRest}
            {resume?.activity?.dialog === 'trust' ? <> {AGENT_TEXT.health.askingTrust}</> : null}
          </p>
          <div className="agent-actions">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              data-testid="agent-ai-show"
              onClick={onStartAi}
            >
              {AGENT_TEXT.health.showTerminal}
            </button>
          </div>
        </div>
      ) : health === 'working' ? (
        <div
          className="agent-guide"
          data-testid={agentConnected ? 'agent-connected' : 'agent-ai-running'}
          data-health="working"
        >
          <p>
            {agentConnected ? (
              <>
                <b>{AGENT_TEXT.working(agentName)}</b> {AGENT_TEXT.workingRest}
              </>
            ) : (
              <>
                <b>{AGENT_TEXT.health.working}</b> {AGENT_TEXT.health.workingRest}
              </>
            )}
          </p>
          <div className="agent-prog" aria-hidden="true">
            <i />
          </div>
          {!agentConnected ? (
            <button type="button" className="btn btn-sm" data-testid="agent-ai-show" onClick={onStartAi}>
              {AI_TEXT.aiShow}
            </button>
          ) : null}
        </div>
      ) : health === 'resuming' ? (
        <div className="agent-guide" data-testid="agent-resuming" data-health="resuming">
          <p>
            <b>{AGENT_TEXT.health.resuming}</b> {AGENT_TEXT.health.resumingRest}
          </p>
          <div className="agent-prog" aria-hidden="true">
            <i />
          </div>
          <div className="agent-actions">
            <ResumeButton resume={resume} />
            <button
              type="button"
              className="btn btn-quiet btn-sm"
              data-testid="agent-ai-show"
              onClick={onStartAi}
            >
              {AGENT_TEXT.health.showTerminal}
            </button>
          </div>
        </div>
      ) : health === 'idle' ? (
        <div className="agent-guide" data-testid="agent-idle" data-health="idle">
          <p>
            <b>{AGENT_TEXT.health.idle}</b> {AGENT_TEXT.health.idleRest}
          </p>
          <div className="agent-actions">
            <ResumeButton resume={resume} primary />
            <button
              type="button"
              className="btn btn-quiet btn-sm"
              data-testid="agent-ai-show"
              onClick={onStartAi}
            >
              {AGENT_TEXT.health.showTerminal}
            </button>
          </div>
        </div>
      ) : (
        <div
          className="agent-guide agent-stuck"
          role="alert"
          data-testid="agent-stuck"
          data-health="unresponsive"
        >
          <p>
            <Icon name="waiting" size={16} className="st-failed" /> <b>{AGENT_TEXT.health.stuck}</b>{' '}
            {AGENT_TEXT.health.stuckRest}
          </p>
          <div className="agent-actions">
            <ResumeButton resume={resume} primary />
            <button
              type="button"
              className="btn btn-sm"
              data-testid="agent-ai-restart"
              disabled={aiBusy}
              onClick={startFresh}
            >
              {AGENT_TEXT.health.restart}
            </button>
            <button
              type="button"
              className="btn btn-quiet btn-sm"
              data-testid="agent-ai-show"
              onClick={onStartAi}
            >
              {AGENT_TEXT.health.showTerminal}
            </button>
          </div>
        </div>
      )}

      {controller && work.some((w) => w.id === 'print_setup') ? (
        <SelfPick controller={controller} runId={runId} />
      ) : null}

      {blocking === null ? (
        <div className="skeleton" aria-label="Ayrıntılar yükleniyor" />
      ) : work.length > 0 ? (
        <ul className="agent-work" aria-label={AGENT_TEXT.expectedList} data-testid="agent-work">
          {work.map((w) => (
            <li key={w.id}>
              <span className="agent-kind">{workTitle(w)}</span>
              <details className="agent-more" data-testid={`agent-instructions-${w.id}`}>
                <summary>{AGENT_TEXT.requestDetail}</summary>
                <p className="help">{AGENT_TEXT.requestAudience}</p>
                <pre className="agent-instructions mono">{w.instructions}</pre>
              </details>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}

function ResumeButton({ resume, primary = false }: { resume: ResumeView | null; primary?: boolean }) {
  if (!resume) return null
  return (
    <button
      type="button"
      className={`btn btn-sm${primary ? ' btn-primary' : ''}`}
      data-testid="agent-resume"
      disabled={resume.pending}
      onClick={resume.nudgeNow}
    >
      {resume.pending ? AGENT_TEXT.health.resumeSending : AGENT_TEXT.health.resume}
    </button>
  )
}

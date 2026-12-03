import type { StationId } from '../api'
import type { Delivery, Geometry } from '../state/runDocs'
import type { RunState } from '../state/runState'
import type { Doc } from '../state/useArtifactDoc'
import { assertNever } from '../state/exhaustive'
import { agentWaitingSince, blocking as selectBlocking, haltedStation } from '../state/selectors'
import { isAdvancing } from '../state/labels'
import { DockAgent } from './DockAgent'
import { DockDone } from './DockDone'
import { DockHalt } from './DockHalt'
import { DockRun } from './DockRun'
import { DockQuestion } from './DockQuestion'
import { DockRerun } from './DockRerun'
import { AGENT_TEXT } from '../state/agentText'
import type { ResumeView } from '../state/useAutoResume'

interface Props {
  run: RunState | null
  /** The connection to the daemon is healthy: commands may be sent. */
  enabled: boolean
  /** An AI client (MCP) is attached to the daemon. */
  agentConnected: boolean
  /** Its own name when the daemon reports one, else null. */
  agentName: string | null
  /** Opens Ayarlar > Yapay zekâ bağlantıları. */
  onConnectAgent: () => void
  /** The AI session inside the app is running. */
  aiRunning: boolean
  /** Opens the app's own AI panel. */
  onStartAi: () => void
  /** What the AI session is doing while the line waits for it (null where nobody tracks it). */
  resume?: ResumeView | null
  /** Starts a new AI session that continues this run. */
  onStartResumed?: () => void
  aiBusy?: boolean
  onRetry: () => Promise<boolean>
  onRerun: (station: StationId) => Promise<boolean>
  onWaive: (station: StationId, checkIds: string[], reason: string) => Promise<boolean>
  onAnswer: (answers: Record<string, string>) => Promise<boolean>
  /** Why the user's decisions (answers, "uyarıyı kabul et") are passive right now; `null` when they work. */
  decisionBlock?: string | null
  onCancel: () => void
  onNewRun: () => void
  onInvalid: (message: string) => void
  delivery?: Doc<Delivery>
  geometry?: Doc<Geometry>
  onReveal?: (artifactId: string) => void
  onSave?: (artifactId: string) => void
}

/** The decision area under the viewport; its face follows the run status (SPEC §3 "Dock"). */
export function Dock({
  run,
  enabled,
  agentConnected,
  agentName,
  onConnectAgent,
  aiRunning,
  onStartAi,
  resume = null,
  onStartResumed,
  aiBusy = false,
  onRetry,
  onRerun,
  onWaive,
  onAnswer,
  decisionBlock = null,
  onCancel,
  onNewRun,
  onInvalid,
  delivery,
  geometry,
  onReveal,
  onSave
}: Props) {
  let face: React.ReactNode = null
  if (run) {
    const b = selectBlocking(run)
    switch (run.status) {
      case 'running':
        face = <DockRun run={run} enabled={enabled} onCancel={onCancel} />
        break
      case 'halted': {
        const station = haltedStation(run) ?? run.stations.find((s) => !isAdvancing(s.status))?.id ?? 'intake'
        const rerunCheck = b?.checks.find((c) => c.id === 'feedback.rerun')
        face = rerunCheck ? (
          <DockRerun
            key={`${station}-${b?.attempt.attempt ?? 0}`}
            station={rerunCheck.fix_station ?? 'printability'}
            enabled={enabled}
            onRerun={onRerun}
          />
        ) : (
          <DockHalt
            key={`${station}-${b?.attempt.attempt ?? 0}`}
            blocking={b}
            station={station}
            enabled={enabled}
            onRetry={onRetry}
            onRerun={onRerun}
            decisionBlock={decisionBlock}
            onWaive={(ids, reason) => onWaive(station, ids, reason)}
          />
        )
        break
      }
      case 'waiting_user': {
        const station = haltedStation(run)
        face =
          b && station && b.questions.length > 0 ? (
            <DockQuestion
              run={run}
              station={station}
              questions={b.questions}
              enabled={enabled && decisionBlock === null}
              onSubmit={onAnswer}
              onInvalid={onInvalid}
            />
          ) : (
            <section className="dock-wait" aria-label="Soru yükleniyor">
              <div className="skeleton" />
            </section>
          )
        break
      }
      case 'waiting_agent': {
        const station = haltedStation(run)
        face = station ? (
          <DockAgent
            key={`${station}-${b?.attempt.attempt ?? 0}`}
            station={station}
            blocking={b}
            since={agentWaitingSince(run)}
            agentConnected={agentConnected}
            agentName={agentName}
            onConnectAgent={onConnectAgent}
            aiRunning={aiRunning}
            onStartAi={onStartAi}
            enabled={enabled}
            onCancel={onCancel}
            runId={run.runId}
            resume={resume}
            onStartResumed={onStartResumed}
            aiBusy={aiBusy}
          />
        ) : (
          <section className="dock-wait" aria-label={AGENT_TEXT.loadingRequest}>
            <div className="skeleton" />
          </section>
        )
        break
      }
      case 'completed':
        face = (
          <DockDone
            run={run}
            cancelled={false}
            onNewRun={onNewRun}
            delivery={delivery}
            geometry={geometry}
            onReveal={onReveal}
            onSave={onSave}
          />
        )
        break
      case 'cancelled':
        face = <DockDone run={run} cancelled onNewRun={onNewRun} />
        break
      case 'idle':
        face = null
        break
      default:
        assertNever(run.status)
    }
  }
  return (
    <div
      className={`dock${face ? ' enter' : ''}`}
      id="dock"
      tabIndex={-1}
      data-region="dock"
      hidden={!face}
      data-testid="dock"
      data-face={run?.status ?? 'none'}
    >
      {face}
    </div>
  )
}

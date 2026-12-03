import { useContext, useRef, useSyncExternalStore } from 'react'
import { connectionStatus } from '../state/connection'
import { ControllerContext } from '../state/context'
import { useDecisionBlock } from '../state/useDecisionBlock'
import type { CadaiBridge } from '../../shared/bridge'
import type { StationId } from '../api'
import type { Brief } from '../state/designBrief'
import type { Verdict } from '../state/runDocs'
import type { RunState } from '../state/runState'
import type { Doc } from '../state/useArtifactDoc'
import type { AgentPresence } from '../state/agentPresence'
import { CONNECT_TEXT } from '../state/agentText'
import { AgentConnections, type ConnectionsBridge } from './AgentConnections'
import { AiSettings, type AiSettingsBridge } from './AiSettings'
import { AllowedFolders } from './AllowedFolders'
import { PrintSettings } from './PrintSettings'
import { type PrintDocs, ReportPanel } from './ReportPanel'
import type { ImageSource } from './VisualEvidence'
import { SummaryPanel } from './SummaryPanel'

const noSubscribe = (): (() => void) => () => {}

export type SideTab = 'input' | 'report' | 'settings'

interface Props {
  run: RunState | null
  tab: SideTab
  onTab: (tab: SideTab) => void
  station: StationId | null
  /** Dot on the tab: something there needs attention. */
  attention: { input: boolean; report: boolean; settings: boolean }
  brief: Doc<Brief>
  verdict: Doc<Verdict>
  /** Daemon access for evidence images (token stays inside the controller). */
  source: ImageSource | null
  /** The AI client(s) attached to the daemon, for the Ayarlar tab. */
  presence: AgentPresence
  bridge: ConnectionsBridge & AiSettingsBridge & Partial<Pick<CadaiBridge, 'pickFolder'>>
  /** Documents of the print stations (printability, slice, feedback). */
  print?: PrintDocs | null
}

const TABS: { id: SideTab; label: string }[] = [
  { id: 'input', label: 'Girdi ve özet' },
  { id: 'report', label: 'Rapor' },
  { id: 'settings', label: CONNECT_TEXT.tab }
]

export function SidePanel({
  run,
  tab,
  onTab,
  station,
  attention,
  brief,
  verdict,
  source,
  presence,
  bridge,
  print = null
}: Props) {
  const list = useRef<HTMLDivElement>(null)
  const controller = useContext(ControllerContext)
  const blockedReason = useDecisionBlock(controller)
  const ready = useSyncExternalStore(controller ? controller.subscribe : noSubscribe, () =>
    controller ? connectionStatus(controller.getState().connection) === 'connected' : false
  )

  function onKeyDown(e: React.KeyboardEvent): void {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return
    const i = TABS.findIndex((t) => t.id === tab)
    const next =
      e.key === 'Home'
        ? 0
        : e.key === 'End'
          ? TABS.length - 1
          : (i + (e.key === 'ArrowRight' ? 1 : -1) + TABS.length) % TABS.length
    e.preventDefault()
    onTab(TABS[next]!.id)
    list.current?.querySelectorAll<HTMLButtonElement>('[role=tab]')[next]?.focus()
  }

  return (
    <aside
      className="panel panel-side"
      id="region-side"
      aria-label="Yan panel"
      tabIndex={-1}
      data-region="side"
    >
      {/* eslint-disable-next-line jsx-a11y/interactive-supports-focus -- tabs are focusable buttons; arrows rove */}
      <div className="tabs" role="tablist" aria-label="Yan panel sekmeleri" ref={list} onKeyDown={onKeyDown}>
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            className="tab"
            id={`tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls={`panel-${t.id}`}
            tabIndex={tab === t.id ? 0 : -1}
            data-testid={`tab-${t.id}`}
            onClick={() => onTab(t.id)}
          >
            {t.label}
            {attention[t.id] ? (
              <span className="dot" aria-hidden="true">
                ●
              </span>
            ) : null}
            {attention[t.id] ? <span className="sr-only"> (dikkat gerekiyor)</span> : null}
          </button>
        ))}
      </div>
      <div className="panel-body">
        <div
          className="tabpanel"
          role="tabpanel"
          id="panel-input"
          aria-labelledby="tab-input"
          tabIndex={0}
          hidden={tab !== 'input'}
        >
          <SummaryPanel run={run} brief={brief} />
        </div>
        <div
          className="tabpanel"
          role="tabpanel"
          id="panel-report"
          aria-labelledby="tab-report"
          tabIndex={0}
          hidden={tab !== 'report'}
        >
          {run ? (
            <ReportPanel run={run} station={station} source={source} verdict={verdict} print={print} />
          ) : (
            <div className="empty">Henüz bir çalıştırma yok.</div>
          )}
        </div>
        <div
          className="tabpanel"
          role="tabpanel"
          id="panel-settings"
          aria-labelledby="tab-settings"
          tabIndex={0}
          hidden={tab !== 'settings'}
        >
          {controller ? <PrintSettings controller={controller} /> : null}
          {controller && bridge.pickFolder ? (
            <AllowedFolders
              api={controller.folders}
              pickFolder={bridge.pickFolder}
              blocked={blockedReason}
              ready={ready}
            />
          ) : null}
          <AiSettings bridge={bridge} />
          <AgentConnections presence={presence} bridge={bridge} />
        </div>
      </div>
    </aside>
  )
}

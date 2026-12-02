import { useRef } from 'react'
import type { StationId } from '../api'
import { attemptStat } from '../state/artifacts'
import { STATION_NAMES, ROUTE_TEXT, isAdvancing } from '../state/labels'
import { haltedStation, latestAttempt, rerunNeeded } from '../state/selectors'
import { Icon } from './Icon'
import { formatDuration } from '../state/format'
import type { RunState } from '../state/runState'
import { StationIcon, StationStatusText } from './StatusBadge'

interface Props {
  run: RunState | null
  selected: StationId | null
  onSelect: (id: StationId) => void
  /** Stations that were just stopped by a gate: flashed once (SPEC §4). */
  flash: StationId | null
}

export function LinePanel({ run, selected, onSelect, flash }: Props) {
  const list = useRef<HTMLOListElement>(null)
  const stations = run?.stations ?? []
  // A deliberate stop after "apply": shown as waiting for the user, never as a failure.
  const calmStation = run && rerunNeeded(run) ? haltedStation(run) : null
  const done = stations.filter((s) => isAdvancing(s.status)).length
  // Roving tabindex: the selected row (or the first) is the one tab stop of the list.
  const tabStop = selected ?? stations[0]?.id ?? null

  function onKeyDown(e: React.KeyboardEvent<HTMLOListElement>): void {
    const keys = ['ArrowDown', 'ArrowUp', 'Home', 'End']
    if (!keys.includes(e.key) || e.ctrlKey || e.metaKey || e.altKey) return
    const rows = Array.from(list.current?.querySelectorAll<HTMLButtonElement>('button.station') ?? [])
    if (rows.length === 0) return
    const current = rows.findIndex((r) => r === document.activeElement)
    const next =
      e.key === 'Home'
        ? 0
        : e.key === 'End'
          ? rows.length - 1
          : Math.min(rows.length - 1, Math.max(0, current + (e.key === 'ArrowDown' ? 1 : -1)))
    e.preventDefault()
    rows[next]?.focus()
  }

  return (
    <nav
      className="panel panel-line"
      id="region-line"
      aria-label="Fabrika hattı"
      tabIndex={-1}
      data-region="line"
    >
      <div className="panel-head">
        <h2>Hat</h2>
        <span className="spacer" />
        <span className="help" data-testid="line-meta">
          {done} / 11
        </span>
      </div>
      <div className="route-note">
        <span>
          Yol: <b>{run?.route ? (ROUTE_TEXT[run.route] ?? run.route) : 'henüz seçilmedi'}</b>
        </span>
      </div>
      <div className="panel-body">
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- arrow-key navigation of the buttons inside */}
        <ol className="stations" ref={list} onKeyDown={onKeyDown} data-testid="stations">
          {stations.map((s, i) => {
            const prev = stations[i - 1]
            const stat = run ? attemptStat(run, s) : { attempts: 0, failed: 0, waits: 0 }
            // Waiting for the AI or the user is not an attempt: only evaluated gates count.
            const calm = calmStation === s.id
            const attemptsText =
              s.status !== 'skipped' && stat.attempts > 0
                ? ` · ${stat.attempts} deneme${stat.failed > 0 && !calm ? ` (kaldı: ${stat.failed})` : ''}`
                : ''
            const reason =
              s.status === 'skipped' && run ? (latestAttempt(run, s.id)?.skipped_reason ?? null) : null
            return (
              <li key={s.id}>
                <button
                  type="button"
                  className={`station${flash === s.id ? ' flash' : ''}`}
                  data-testid={`station-${s.id}`}
                  data-status={calm ? 'waiting_user' : s.status}
                  data-calm={calm ? 'rerun' : undefined}
                  data-first={i === 0 ? '' : undefined}
                  data-last={i === stations.length - 1 ? '' : undefined}
                  data-prev-ok={prev && isAdvancing(prev.status) ? '' : undefined}
                  data-prev-skipped={prev?.status === 'skipped' ? '' : undefined}
                  data-ok={isAdvancing(s.status) ? '' : undefined}
                  aria-current={selected === s.id ? 'true' : undefined}
                  tabIndex={tabStop === s.id ? 0 : -1}
                  onClick={() => onSelect(s.id)}
                >
                  <span className="rail">
                    {calm ? (
                      <Icon name="rerun" className="st-waiting_user" />
                    ) : (
                      <StationIcon status={s.status} />
                    )}
                  </span>
                  <span style={{ minWidth: 0 }}>
                    <span className="nm">
                      <span className="no">
                        <span className="sr-only">İstasyon</span> {i + 1}
                      </span>{' '}
                      <b title={STATION_NAMES[s.id]}>{STATION_NAMES[s.id]}</b>
                    </span>{' '}
                    <span className="sub" style={{ display: 'block' }}>
                      <b>{calm ? 'Yeniden çalıştırma gerekiyor' : <StationStatusText status={s.status} />}</b>
                      {attemptsText}
                    </span>
                    {s.status === 'skipped' ? (
                      <span
                        className="sub reason"
                        style={{ display: 'block' }}
                        data-testid={`skip-reason-${s.id}`}
                      >
                        {reason ?? 'Neden bildirilmedi'}
                      </span>
                    ) : null}
                  </span>{' '}
                  <span className="dur">{s.durationMs !== null ? formatDuration(s.durationMs) : ''}</span>
                </button>
              </li>
            )
          })}
        </ol>
      </div>
    </nav>
  )
}

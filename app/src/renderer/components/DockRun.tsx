import { useNow } from '../state/useNow'
import { formatClock } from '../state/format'
import { STATION_IDS, isAdvancing, STATION_NAMES } from '../state/labels'
import type { RunState } from '../state/runState'
import { Icon } from './Icon'

export function DockRun({
  run,
  enabled,
  onCancel
}: {
  run: RunState
  enabled: boolean
  onCancel: () => void
}) {
  const active = run.stations.find((s) => s.status === 'running')
  const now = useNow()
  const index = active
    ? STATION_IDS.indexOf(active.id) + 1
    : run.stations.filter((s) => isAdvancing(s.status)).length + 1
  const elapsed = active?.startedAt ? now - Date.parse(active.startedAt) : 0
  const progress = run.progress && active && run.progress.station === active.id ? run.progress : null

  return (
    <section className="dock-run" aria-label="Hat durumu" data-testid="dock-run">
      <div className="dock-head" style={{ margin: 0 }}>
        <Icon name="running" size={20} className="st-running spin" />
        <div className="ttl">
          <h2 style={{ fontSize: 'var(--text-md)' }}>
            {active ? `${index} · ${STATION_NAMES[active.id]} çalışıyor` : 'Hat çalışıyor'}
          </h2>
          <span className="where">
            {progress?.message ? `${progress.message}. ` : ''}
            {active ? (
              <>
                Geçen süre <b>{formatClock(elapsed)}</b>
              </>
            ) : null}
          </span>
        </div>
        <button type="button" className="btn" data-testid="cancel" disabled={!enabled} onClick={onCancel}>
          <Icon name="stop" />
          Hattı durdur
        </button>
      </div>
      <div
        className="prog"
        role="progressbar"
        aria-label={`Hat ilerlemesi: 11 istasyondan ${index}. istasyon çalışıyor`}
        aria-valuemin={1}
        aria-valuemax={11}
        aria-valuenow={Math.min(11, index)}
      >
        <i />
      </div>
    </section>
  )
}

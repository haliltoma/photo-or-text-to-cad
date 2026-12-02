import type { Artifact, Check } from '../api'
import { formatDuration } from '../state/format'
import type { Delivery, Geometry } from '../state/runDocs'
import type { RunState } from '../state/runState'
import { runDurationMs } from '../state/selectors'
import type { Doc } from '../state/useArtifactDoc'
import { DeliveryPanel } from './DeliveryPanel'
import { Icon } from './Icon'
import { CheckTag } from './StatusBadge'

function tally(run: RunState): Record<Check['status'], number> {
  const out = { passed: 0, failed: 0, not_checked: 0 }
  for (const station of run.detail?.stations ?? []) {
    const gate = station.attempts[station.attempts.length - 1]?.gate
    for (const c of gate?.checks ?? []) out[c.status] += 1
  }
  return out
}

const DELIVERABLE: Artifact['kind'][] = ['step', 'stl', '3mf', 'gcode', 'report']

const NO_DOC: Doc<never> = { status: 'none' }

export function DockDone({
  run,
  cancelled,
  onNewRun,
  delivery = NO_DOC,
  geometry = NO_DOC,
  onReveal = () => {},
  onSave = () => {}
}: {
  run: RunState
  cancelled: boolean
  onNewRun: () => void
  delivery?: Doc<Delivery>
  geometry?: Doc<Geometry>
  onReveal?: (artifactId: string) => void
  onSave?: (artifactId: string) => void
}) {
  const passed = run.stations.filter((s) => s.status === 'passed' || s.status === 'passed_waived').length
  const waived = run.stations.filter((s) => s.status === 'passed_waived').length
  const skipped = run.stations.filter((s) => s.status === 'skipped').length
  const t = tally(run)
  const files = run.artifacts.filter((a) => DELIVERABLE.includes(a.kind))

  if (cancelled) {
    return (
      <section
        className="dock-done"
        style={{ borderTopColor: 'var(--line-strong)' }}
        aria-labelledby="doneTitle"
        data-testid="dock-cancelled"
      >
        <div className="dock-head">
          <Icon name="skipped" size={28} className="st-skipped" />
          <div className="ttl">
            <h2 id="doneTitle">Çalıştırma iptal edildi</h2>
            <span className="where">
              İptal edilen çalıştırma devam ettirilemez; yeni bir çalıştırma başlat.
            </span>
          </div>
        </div>
        <div className="actions">
          <button type="button" className="btn btn-primary" onClick={onNewRun} data-testid="new-run">
            Yeni çalıştırma
          </button>
        </div>
      </section>
    )
  }

  return (
    <section className="dock-done" aria-labelledby="doneTitle" data-testid="dock-done">
      <div className="dock-head">
        <Icon name="passed" size={28} className="st-passed" />
        <div className="ttl">
          <h2 id="doneTitle">Teslime hazır</h2>
          <span className="where">
            Hat {formatDuration(runDurationMs(run))} sürdü · {passed} istasyon geçti
            {waived > 0 ? ` (${waived} tanesi uyarıyla)` : ''}
            {skipped > 0 ? `, ${skipped} atlandı` : ''}
          </span>
        </div>
        <div className="tally" aria-label="Kontrol özeti">
          <CheckTag status="passed" label={`${t.passed} geçti`} />
          {t.failed > 0 ? <CheckTag status="failed" label={`${t.failed} kaldı`} /> : null}
          {t.not_checked > 0 ? (
            <CheckTag status="not_checked" label={`${t.not_checked} kontrol edilmedi`} />
          ) : null}
        </div>
        <button type="button" className="btn" onClick={onNewRun} data-testid="new-run">
          Yeni çalıştırma
        </button>
      </div>
      {delivery.status === 'none' ? (
        // No delivery report (an older daemon or a scripted one): the plain artifact list is all there is.
        files.length > 0 ? (
          <ul className="files" aria-label="Teslim dosyaları">
            {files.map((f) => (
              <li key={f.id} className="file">
                <b>{f.path.split('/').pop()}</b>
                <span className="row">
                  <span>{f.kind}</span>
                  <span>{`${Math.max(1, Math.round(f.size_bytes / 1024))} KB`}</span>
                </span>
              </li>
            ))}
          </ul>
        ) : null
      ) : (
        <DeliveryPanel
          run={run}
          delivery={delivery}
          geometry={geometry}
          onReveal={onReveal}
          onSave={onSave}
        />
      )}
    </section>
  )
}

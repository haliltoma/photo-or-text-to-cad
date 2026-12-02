import type { StationId } from '../api'
import { formatBytes, formatNumber } from '../state/format'
import { STATION_NAMES } from '../state/labels'
import type { RunState } from '../state/runState'
import { latestAttempt } from '../state/selectors'
import type { Delivery, Geometry } from '../state/runDocs'
import type { Doc } from '../state/useArtifactDoc'
import { formatFilament, formatLayer, formatPrintTime, formatTemp } from '../state/printFormat'
import { PRINT_TEXT as T } from '../state/printText'
import { Icon } from './Icon'

interface Props {
  run: RunState
  delivery: Doc<Delivery>
  geometry: Doc<Geometry>
  onReveal: (artifactId: string) => void
  onSave: (artifactId: string) => void
}

const stationName = (id: string): string => STATION_NAMES[id as StationId] ?? id

const KIND_TEXT: Record<string, string> = {
  cad_source: 'CAD kaynağı',
  step: 'STEP',
  stl: 'STL',
  glb: 'GLB önizleme',
  '3mf': '3MF',
  gcode: 'G-code'
}

interface Skipped {
  id: string
  reason: string | null
}
interface Accepted {
  station: string
  check: string
  reason: string
}
interface Warning {
  station: string
  label: string
  message: string | null
}

/** Skipped stations and passed-with-warning checks, from the delivery report or (until it loads) from the run. */
function notes(
  run: RunState,
  delivery: Delivery | null
): { skipped: Skipped[]; accepted: Accepted[]; warnings: Warning[] } {
  if (delivery && delivery.stations.length > 0) {
    return {
      skipped: delivery.stations
        .filter((s) => s.status === 'skipped')
        .map((s) => ({ id: s.id, reason: s.skippedReason })),
      accepted: delivery.stations.flatMap((s) =>
        s.waivers.map((w) => ({ station: s.id, check: w.check, reason: w.reason }))
      ),
      warnings: delivery.stations.flatMap((s) =>
        s.warnings.map((w) => ({ station: s.id, label: w.label, message: w.message }))
      )
    }
  }
  const skipped: Skipped[] = []
  const accepted: Accepted[] = []
  for (const s of run.stations) {
    const attempt = latestAttempt(run, s.id)
    if (s.status === 'skipped') skipped.push({ id: s.id, reason: attempt?.skipped_reason ?? null })
    for (const w of attempt?.waivers ?? [])
      accepted.push({ station: s.id, check: w.check_id, reason: w.reason })
  }
  return { skipped, accepted, warnings: [] }
}

/**
 * Hand-over details of a completed run: the delivered files (with "Klasörde göster" / "Farklı kaydet…"),
 * the measured model, and everything the user should not overlook: skipped stations and why, and checks that
 * passed only because the user accepted them. All strings from the files are shown as plain text.
 */
export function DeliveryPanel({ run, delivery, geometry, onReveal, onSave }: Props) {
  const d = delivery.status === 'ready' ? delivery.value : null
  const g = geometry.status === 'ready' ? geometry.value : null
  const { skipped, accepted, warnings } = notes(run, d)
  const measuredVolume = d?.volumeMeasured ?? g?.volumeMm3 ?? null
  const expectedVolume = d?.volumeExpected ?? null

  return (
    <div className="delivery" data-testid="delivery">
      {delivery.status === 'loading' ? (
        <div className="skeleton" role="status" aria-label="Teslim raporu yükleniyor" />
      ) : d && d.files.length > 0 ? (
        <ul className="files" aria-label="Teslim dosyaları" data-testid="delivery-files">
          {d.files.map((f) => (
            <li key={f.artifact} className="file" data-testid={`delivery-file-${f.name}`}>
              <b>{f.name}</b>
              <span className="row">
                <span>{KIND_TEXT[f.kind] ?? (f.label || f.kind)}</span>
                <span>{formatBytes(f.sizeBytes)}</span>
              </span>
              <span className="file-actions">
                <button
                  type="button"
                  className="btn btn-sm"
                  aria-label={`${f.name} dosyasını klasörde göster`}
                  data-testid="file-reveal"
                  onClick={() => onReveal(f.artifact)}
                >
                  <Icon name="folder" size={16} />
                  Klasörde göster
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  aria-label={`${f.name} dosyasını farklı kaydet`}
                  data-testid="file-save"
                  onClick={() => onSave(f.artifact)}
                >
                  Farklı kaydet…
                </button>
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p
          className="help"
          data-testid="delivery-nofiles"
          role={delivery.status === 'error' ? 'alert' : undefined}
        >
          {delivery.status === 'error'
            ? `Teslim dosyaları listelenemedi: ${delivery.reason}`
            : 'Teslim raporunda dosya görünmüyor.'}
        </p>
      )}

      {d?.print ? <PrintSummary print={d.print} hasGcode={d.files.some((f) => f.kind === 'gcode')} /> : null}

      <div className="delivery-grid">
        <section aria-labelledby="dl-model" className="delivery-sec">
          <h3 id="dl-model">Ölçülen model</h3>
          <dl className="stats" data-testid="delivery-measured">
            <div>
              <dt>Boyut</dt>
              <dd data-testid="delivery-size">
                {g ? `${g.size.map((v) => formatNumber(v, { maxFraction: 2 })).join(' × ')} mm` : '—'}
              </dd>
            </div>
            <div>
              <dt>Hacim</dt>
              <dd data-testid="delivery-volume">
                {measuredVolume !== null ? `${formatNumber(measuredVolume, { maxFraction: 2 })} mm³` : '—'}
              </dd>
            </div>
            {expectedVolume !== null ? (
              <div>
                <dt>Beklenen hacim</dt>
                <dd>{formatNumber(expectedVolume, { maxFraction: 2 })} mm³</dd>
              </div>
            ) : null}
          </dl>
        </section>

        <section aria-labelledby="dl-skipped" className="delivery-sec">
          <h3 id="dl-skipped">Atlanan istasyonlar{skipped.length > 0 ? ` (${skipped.length})` : ''}</h3>
          {skipped.length === 0 ? (
            <p className="help">Atlanan istasyon yok.</p>
          ) : (
            <ul className="delivery-list" data-testid="delivery-skipped">
              {skipped.map((s) => (
                <li key={s.id} data-testid={`skipped-${s.id}`}>
                  <Icon name="skipped" size={16} className="st-skipped" />
                  <span>
                    <b>{stationName(s.id)}:</b> atlandı{s.reason ? ` — ${s.reason}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="dl-accepted" className="delivery-sec">
          <h3 id="dl-accepted">
            Uyarıyla geçenler
            {accepted.length + warnings.length > 0 ? ` (${accepted.length + warnings.length})` : ''}
          </h3>
          {accepted.length + warnings.length === 0 ? (
            <p className="help" data-testid="delivery-no-waivers">
              Senin kabul ettiğin ya da uyarıyla geçen kontrol yok.
            </p>
          ) : (
            <ul className="delivery-list" data-testid="delivery-accepted">
              {accepted.map((a, i) => (
                <li key={`a${i}`}>
                  <Icon name="waived" size={16} className="st-passed_waived" />
                  <span>
                    <b>{stationName(a.station)}</b> · <span className="mono">{a.check}</span> kabul edildi.
                    Gerekçe: {a.reason}
                  </span>
                </li>
              ))}
              {warnings.map((w, i) => (
                <li key={`w${i}`}>
                  <Icon name="unchecked" size={16} className="st-not_checked" />
                  <span>
                    <b>{stationName(w.station)}</b> · {w.label}
                    {w.message ? `: ${w.message}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  )
}

function PrintSummary({ print, hasGcode }: { print: NonNullable<Delivery['print']>; hasGcode: boolean }) {
  if (print.status === 'skipped') {
    return (
      <section
        className="delivery-sec"
        aria-labelledby="dl-print"
        data-testid="delivery-print"
        data-status="skipped"
      >
        <h3 id="dl-print">{T.delivery.heading}</h3>
        <p data-testid="delivery-print-skipped">
          <Icon name="skipped" size={16} className="st-skipped" /> {T.delivery.modelOnly}
          {print.reason ? <span className="help"> ({print.reason})</span> : null}
        </p>
      </section>
    )
  }
  return (
    <section
      className="delivery-sec"
      aria-labelledby="dl-print"
      data-testid="delivery-print"
      data-status="sliced"
    >
      <h3 id="dl-print">{T.delivery.heading}</h3>
      <dl className="stats" data-testid="delivery-print-stats">
        <div>
          <dt>{T.delivery.printer}</dt>
          <dd data-testid="delivery-printer">{print.machine ?? '—'}</dd>
        </div>
        <div>
          <dt>{T.delivery.material}</dt>
          <dd data-testid="delivery-material">{print.filament ?? '—'}</dd>
        </div>
        <div>
          <dt>{T.delivery.quality}</dt>
          <dd>
            {print.process ?? '—'}
            {print.layerHeightMm !== null ? ` (${formatLayer(print.layerHeightMm)} mm)` : ''}
          </dd>
        </div>
        <div>
          <dt>{T.delivery.time}</dt>
          <dd data-testid="delivery-time">{formatPrintTime(print.printTimeS)}</dd>
        </div>
        <div>
          <dt>{T.delivery.filament}</dt>
          <dd data-testid="delivery-filament">{formatFilament(print.filamentMm, print.filamentG)}</dd>
        </div>
        <div>
          <dt>Nozül / tabla</dt>
          <dd data-testid="delivery-temps">
            {formatTemp(print.nozzleC, print.nozzleInitialC)} / {formatTemp(print.bedC, print.bedInitialC)}
          </dd>
        </div>
      </dl>
      {hasGcode ? (
        <p className="help" data-testid="gcode-help">
          {T.delivery.gcodeHelp}
        </p>
      ) : null}
    </section>
  )
}

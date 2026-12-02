import type { FeedbackReport, Finding, PrintabilityReport, SliceDoc } from '../api'
import { formatNumber } from '../state/format'
import {
  SEVERITY_TEXT,
  appliedSettings,
  groupFindings,
  hasPlace,
  measuredText,
  methodText,
  thresholdSource,
  thresholdText,
  verdictOf
} from '../state/printFindings'
import {
  formatFilament,
  formatLayer,
  formatPercent,
  formatPrintTime,
  formatTemp,
  settingLabel,
  settingValue
} from '../state/printFormat'
import { PRINT_TEXT as T } from '../state/printText'
import type { Doc } from '../state/useArtifactDoc'
import { Icon } from './Icon'

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)

function Unreadable({ doc, text }: { doc: Doc<unknown>; text: string }) {
  if (doc.status === 'loading')
    return <div className="skeleton" role="status" aria-label="Rapor yükleniyor" />
  if (doc.status === 'error')
    return (
      <p className="help" role="alert" data-testid="print-doc-error">
        {text}
      </p>
    )
  return null
}

// --------------------------------------------------------------------------- printability

function FindingCard({
  f,
  report,
  focused,
  onFocus
}: {
  f: Finding
  report: PrintabilityReport
  focused: boolean
  onFocus: (id: string | null) => void
}) {
  const sev = SEVERITY_TEXT[f.severity]
  const measured = measuredText(f)
  const threshold = thresholdText(f)
  const source = thresholdSource(f, report)
  const notMeasuredCal =
    !report.calibration.measured &&
    ['overhang', 'bridge', 'clearance', 'small_hole', 'warping'].includes(f.kind)
  return (
    <li
      className="pf"
      data-testid={`finding-${f.id}`}
      data-severity={f.severity}
      data-focused={focused ? 'true' : undefined}
    >
      <div className="pf-head">
        <Icon name={sev.icon} size={16} className={`sev-${f.severity}`} />
        <span className="pf-sev" data-testid="finding-severity">
          {sev.label}
        </span>
        <span className="pf-msg">{f.message}</span>
      </div>
      {measured || threshold ? (
        <p className="pf-vals" data-testid="finding-values">
          {measured ? (
            <span>
              <span className="fb-k">{T.printability.measured}:</span> <b>{measured}</b>
            </span>
          ) : null}
          {threshold ? (
            <span>
              <span className="fb-k">{T.printability.threshold}:</span> <b>{threshold}</b>
              {source ? <span className="help"> ({source})</span> : null}
            </span>
          ) : null}
        </p>
      ) : null}
      <p className="help pf-method">
        {f.approximate ? <b data-testid="finding-approx">{T.printability.approx}</b> : <span>Ölçüldü</span>}
        {methodText(f) ? ` (${methodText(f)})` : ''}
        {notMeasuredCal ? ` · ${T.printability.calibrationGeneric}` : ''}
      </p>
      {hasPlace(f) ? (
        <button
          type="button"
          className="btn btn-sm"
          aria-pressed={focused}
          data-testid={`finding-focus-${f.id}`}
          onClick={() => onFocus(focused ? null : f.id)}
        >
          <Icon name="section" size={16} />
          {T.printability.showOnModel}
        </button>
      ) : null}
    </li>
  )
}

export function PrintabilityView({
  doc,
  focusId,
  onFocus
}: {
  doc: Doc<PrintabilityReport>
  focusId: string | null
  onFocus: (id: string | null) => void
}) {
  if (doc.status !== 'ready') return <Unreadable doc={doc} text={T.printability.unreadable} />
  const r = doc.value
  const verdict = verdictOf(r.findings)
  const groups = groupFindings(r.findings)
  const applied = appliedSettings(r)
  const approx = r.findings.filter((f) => f.approximate).length
  const icon =
    verdict.tone === 'failed'
      ? 'failed'
      : verdict.tone === 'waiting'
        ? 'gear'
        : verdict.tone === 'warn'
          ? 'accept'
          : 'passed'
  return (
    <div className="pr" data-testid="printability-view">
      <p className="pr-verdict" data-tone={verdict.tone} data-testid="printability-verdict">
        <Icon
          name={icon}
          size={16}
          className={
            verdict.tone === 'failed' ? 'st-failed' : verdict.tone === 'passed' ? 'st-passed' : 'st-waiting'
          }
        />
        <b>{verdict.text}</b>
      </p>
      <p className="help">
        {r.setup.machine.name} · {r.setup.filament.name} · katman {formatLayer(r.limits.layer_height_mm)} mm ·
        hat genişliği {formatNumber(r.limits.line_width_mm, { maxFraction: 2 })} mm
      </p>

      {groups.length === 0 ? <p className="help">Bulgu yok.</p> : null}
      {groups.map((g) => (
        <section key={g.severity} aria-labelledby={`pg-${g.severity}`} data-testid={`findings-${g.severity}`}>
          <h3 className="grp" id={`pg-${g.severity}`}>
            {SEVERITY_TEXT[g.severity].label} ({g.findings.length})
          </h3>
          <ul className="pf-list" style={{ listStyle: 'none' }}>
            {g.findings.map((f) => (
              <FindingCard key={f.id} f={f} report={r} focused={focusId === f.id} onFocus={onFocus} />
            ))}
          </ul>
        </section>
      ))}

      <section aria-labelledby="po-h" data-testid="orientation-section">
        <h3 className="grp" id="po-h">
          {T.printability.orientation}
        </h3>
        <p data-testid="orientation-chosen">
          <b>{r.chosen.label}</b>
          {r.chosen.reason ? ` — ${r.chosen.reason}` : ''}
        </p>
        {r.orientations.length > 1 ? (
          <table className="po-table" data-testid="orientation-table">
            <caption className="sr-only">{T.printability.candidates}</caption>
            <thead>
              <tr>
                <th scope="col">Yön</th>
                <th scope="col">Destek hacmi</th>
                <th scope="col">Temas alanı</th>
                <th scope="col">Yükseklik</th>
              </tr>
            </thead>
            <tbody>
              {r.orientations.map((o) => (
                <tr
                  key={`${o.label}-${o.rpy_deg.join()}`}
                  data-chosen={o.label === r.chosen.label ? 'true' : undefined}
                >
                  <th scope="row">
                    {o.label}
                    {o.label === r.chosen.label ? <span className="po-pick"> (seçilen)</span> : null}
                    {!o.fits ? <span className="po-pick"> (sığmıyor)</span> : null}
                  </th>
                  <td>{formatNumber(Number(o.support_volume_mm3) / 1000, { maxFraction: 1 })} cm³</td>
                  <td>{formatNumber(Number(o.bed_contact_mm2), { maxFraction: 0 })} mm²</td>
                  <td>{formatNumber(Number(o.height_mm), { maxFraction: 1 })} mm</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </section>

      <section aria-labelledby="ps-h" data-testid="applied-settings">
        <h3 className="grp" id="ps-h">
          {T.printability.settings}
        </h3>
        {applied.length === 0 ? (
          <p className="help">{T.printability.noSettings}</p>
        ) : (
          <ul className="pa-list">
            {applied.map((a) => (
              <li key={a.key}>
                <b>
                  {settingLabel(a.key)}: {settingValue(a.key, a.value)}
                </b>
                {a.reason ? <span className="help"> — {a.reason}</span> : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      <details className="agent-more" data-testid="not-measured">
        <summary>{T.printability.notMeasured}</summary>
        <p className="help">
          {T.printability.notMeasuredNote}
          {approx > 0 ? ` Bu raporda ${approx} bulgu yaklaşık ölçüm.` : ''}
          {!r.calibration.measured ? ` ${T.printability.calibrationGeneric}` : ''}
        </p>
      </details>
    </div>
  )
}

// --------------------------------------------------------------------------- slice

function effectiveTemp(eff: Record<string, unknown>, a: string, b: string): string {
  const v = eff[a]
  return isNum(v) ? formatTemp(v, isNum(eff[b]) ? (eff[b] as number) : null) : 'okunamadı'
}

export function SliceView({ doc }: { doc: Doc<SliceDoc> }) {
  if (doc.status !== 'ready') return <Unreadable doc={doc} text={T.slice.unreadable} />
  const d = doc.value
  const r = d.report
  const fraction = r.filament_mm > 0 ? (r.support_filament_mm ?? 0) / r.filament_mm : 0
  const overrides = Object.entries(d.overrides)
  return (
    <div className="pr" data-testid="slice-view">
      <dl className="stats ps-rows" data-testid="slice-stats">
        <div>
          <dt>{T.slice.time}</dt>
          <dd data-testid="slice-time">{formatPrintTime(r.print_time_s)}</dd>
        </div>
        <div>
          <dt>{T.slice.filament}</dt>
          <dd data-testid="slice-filament">{formatFilament(r.filament_mm, r.filament_g)}</dd>
        </div>
        <div>
          <dt>{T.slice.layers}</dt>
          <dd data-testid="slice-layers">
            {formatNumber(r.layers)} ({formatLayer(d.layer_height_mm)} mm)
          </dd>
        </div>
        <div>
          <dt>{T.slice.support}</dt>
          <dd data-testid="slice-support">
            {r.support_used ? `var, filamentin ${formatPercent(fraction)}'si` : 'yok'}
          </dd>
        </div>
        <div>
          <dt>{T.slice.nozzle}</dt>
          <dd data-testid="slice-nozzle">
            {effectiveTemp(r.effective, 'nozzle_temperature', 'nozzle_temperature_initial_layer')}
          </dd>
        </div>
        <div>
          <dt>{T.slice.bed}</dt>
          <dd data-testid="slice-bed">
            {effectiveTemp(r.effective, 'bed_temperature', 'bed_temperature_initial_layer')}
            {d.bed_type ? ` (${d.bed_type})` : ''}
          </dd>
        </div>
        <div>
          <dt>{T.slice.slicer}</dt>
          <dd data-testid="slice-version">OrcaSlicer {d.slicer_version}</dd>
        </div>
      </dl>
      <p className="help">
        {d.machine} · {d.filament} · {d.process}
      </p>

      <section
        aria-labelledby="sv-h"
        data-testid="slice-verify"
        data-verified={d.verified ? 'true' : 'false'}
      >
        <h3 className="grp" id="sv-h">
          {T.slice.verify}
        </h3>
        <p>
          <Icon
            name={d.verified ? 'passed' : 'failed'}
            size={16}
            className={d.verified ? 'st-passed' : 'st-failed'}
          />{' '}
          <b>{d.verified ? T.slice.verifyOk : T.slice.verifyBad}</b>
        </p>
        {!d.verified && d.mismatches.length > 0 ? (
          <table className="po-table" data-testid="verify-table">
            <thead>
              <tr>
                <th scope="col">Ayar</th>
                <th scope="col">{T.slice.expected}</th>
                <th scope="col">{T.slice.actual}</th>
              </tr>
            </thead>
            <tbody>
              {d.mismatches.map((m, i) => (
                <tr key={`${String(m.key)}-${i}`}>
                  <th scope="row">{settingLabel(String(m.key ?? ''))}</th>
                  <td>{String(m.expected ?? '—')}</td>
                  <td>{String(m.actual ?? '—')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </section>

      <section aria-labelledby="sa-h" data-testid="slice-applied">
        <h3 className="grp" id="sa-h">
          {T.slice.settings}
        </h3>
        {overrides.length === 0 ? (
          <p className="help">{T.printability.noSettings}</p>
        ) : (
          <ul className="pa-list">
            {overrides.map(([k, v]) => (
              <li key={k}>
                <b>
                  {settingLabel(k)}: {settingValue(k, v)}
                </b>
                {d.override_reasons[k] ? <span className="help"> — {d.override_reasons[k]}</span> : null}
              </li>
            ))}
          </ul>
        )}
      </section>
      {r.warnings.length > 0 || d.warnings.length > 0 ? (
        <ul className="pa-list help" aria-label="Dilimleyici uyarıları">
          {[...new Set([...r.warnings, ...d.warnings])].map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      ) : null}
    </div>
  )
}

// --------------------------------------------------------------------------- feedback (read-only list in the report)

export function FeedbackView({ doc }: { doc: Doc<FeedbackReport> }) {
  if (doc.status !== 'ready') return <Unreadable doc={doc} text="Geri besleme raporu okunamadı." />
  const f = doc.value
  return (
    <div className="pr" data-testid="feedback-view">
      <p>{f.summary}</p>
      {f.suggestions.length === 0 ? (
        <p className="help">{T.feedback.none}</p>
      ) : (
        <ol className="fb-list">
          {f.suggestions.map((s, i) => (
            <li key={s.id} className="fb-item">
              <span className="fb-body">
                <b className="fb-title">
                  <span className="fb-n">{i + 1}.</span> {s.title}
                </b>
                {s.why ? <span className="fb-line">{s.why}</span> : null}
                {s.effect ? <span className="fb-line fb-effect">{s.effect}</span> : null}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

import type { Check, StationId } from '../api'
import { STATION_NAMES, stationNumber, workTitle } from '../state/labels'
import type { RunState } from '../state/runState'
import { groupChecks, latestAttempt } from '../state/selectors'
import { Icon } from './Icon'
import { Measure } from './Measure'
import type { Verdict } from '../state/runDocs'
import type { Doc } from '../state/useArtifactDoc'
import { SubmissionList } from './SubmissionList'
import { type ImageSource, VisualEvidence } from './VisualEvidence'
import { CheckTag, StationIcon } from './StatusBadge'
import { AGENT_TEXT } from '../state/agentText'
import type { FeedbackReport, PrintabilityReport, SliceDoc } from '../api'
import { PRINT_TEXT as T_PRINT } from '../state/printText'
import { FeedbackView, PrintabilityView, SliceView } from './PrintReports'

function CheckCard({ check }: { check: Check }) {
  const showValues = check.status !== 'not_checked' && (check.expected !== null || check.actual !== null)
  return (
    <li className="check" data-status={check.status} data-testid={`check-${check.id}`}>
      <div className="check-title">
        <span className="lbl">{check.label}</span>
        {!check.required ? <span className="opt">isteğe bağlı</span> : null}
        <CheckTag status={check.status} />
      </div>
      {check.status === 'not_checked' ? (
        <p className="help" style={{ marginTop: 4 }}>
          <b>Ölçülmedi.</b> Bu kontrol geçti sayılmaz.
        </p>
      ) : null}
      {showValues ? <Measure check={check} /> : null}
      {check.message || check.fix_hint ? (
        <div className="check-more">
          {check.message ? <p>{check.message}</p> : null}
          {check.fix_hint ? (
            <p className="fix">
              <Icon name="bulb" size={16} />
              <span>
                <b>Öneri:</b> {check.fix_hint}
              </span>
            </p>
          ) : null}
        </div>
      ) : null}
      <p className="help" style={{ marginTop: 4 }}>
        Kimlik: <span className="mono">{check.id}</span>
      </p>
    </li>
  )
}

function Group({ id, title, checks }: { id: string; title: string; checks: Check[] }) {
  if (checks.length === 0) return null
  return (
    <section aria-labelledby={`grp-${id}`} data-testid={`group-${id}`}>
      <h3 className="grp" id={`grp-${id}`}>
        {title} ({checks.length})
      </h3>
      <ul className="checks" style={{ listStyle: 'none' }}>
        {checks.map((c) => (
          <CheckCard key={c.id} check={c} />
        ))}
      </ul>
    </section>
  )
}

/** Gate report of one station: remaining, not-checked and passed checks in separate groups. */
const NO_VERDICT: Doc<Verdict> = { status: 'none' }

/** The documents of the print stations and the 3D view's focus on one finding. */
export interface PrintDocs {
  printability: Doc<PrintabilityReport>
  slice: Doc<SliceDoc>
  feedback: Doc<FeedbackReport>
  focusId: string | null
  onFocus: (id: string | null) => void
}

export function ReportPanel({
  run,
  station,
  source = null,
  verdict = NO_VERDICT,
  print = null
}: {
  run: RunState
  station: StationId | null
  /** Where evidence images are fetched from (the daemon, with the token). */
  source?: ImageSource | null
  verdict?: Doc<Verdict>
  print?: PrintDocs | null
}) {
  if (!station) return <div className="empty">Raporu görmek için hat panelinden bir istasyon seç.</div>
  const view = run.stations.find((s) => s.id === station)!
  const attempt = latestAttempt(run, station)
  const header = (
    <div className="rep-head">
      <div className="crumb">
        <StationIcon status={view.status} />
        <span>
          {stationNumber(station)} · {STATION_NAMES[station]}
        </span>
      </div>
    </div>
  )

  let body: React.ReactNode
  if (view.status === 'pending') body = <div className="empty">Bu istasyon henüz çalışmadı.</div>
  else if (view.status === 'running')
    body = <div className="skeleton" role="status" aria-label="İstasyon çalışıyor" />
  else if (!attempt) body = <div className="skeleton" role="status" aria-label="Rapor yükleniyor" />
  else if (attempt.status === 'skipped') {
    body = <div className="empty">Atlandı{attempt.skipped_reason ? `: ${attempt.skipped_reason}` : '.'}</div>
  } else if (attempt.status === 'waiting_user') {
    body = <div className="empty">Bu istasyon senden yanıt bekliyor. Soru ekranın altındaki alanda.</div>
  } else if (attempt.status === 'waiting_agent') {
    const kinds = [...new Set(attempt.work.map((w) => workTitle(w)))]
    body = (
      <div className="empty" data-testid="report-agent">
        {AGENT_TEXT.reportWaiting}
        {kinds.length > 0 ? `: ${kinds.join(', ')}` : ''}. Senden bir şey gerekmiyor; ayrıntı ekranın
        altındaki alanda.
      </div>
    )
  } else if (!attempt.gate) {
    body = (
      <div className="empty">
        <b>Kontrol ayrıntısı yok.</b>
        {attempt.error ? <span>{attempt.error}</span> : null}
      </div>
    )
  } else if (attempt.gate.checks.some((c) => c.id === 'feedback.rerun') && station === 'feedback') {
    // A deliberate stop after "apply": say what happens next instead of listing a failure.
    const next = attempt.gate.checks.find((c) => c.id === 'feedback.rerun')?.fix_station ?? 'printability'
    body = (
      <p className="pr-verdict" data-tone="waiting" data-testid="report-rerun">
        <Icon name="rerun" size={16} className="st-waiting" />
        <b>
          {T_PRINT.feedback.rerunHeading}:{' '}
          {T_PRINT.feedback.rerunWhat(`${stationNumber(next)}. ${STATION_NAMES[next]}`)}{' '}
          {T_PRINT.feedback.rerunInfo[next] ?? ''}
        </b>
      </p>
    )
  } else {
    const groups = groupChecks(attempt.gate.checks)
    const total = attempt.gate.checks.length
    body = (
      <>
        <p data-testid="report-summary">
          {
            // The real stations already open their summary with the counts ("24 kontrolden 4'i kaldı: ..."); saying it twice reads badly.
            /^\d+ kontrol/.test(attempt.gate.summary)
              ? attempt.gate.summary
              : `${total} kontrolden ${groups.failed.length} tanesi kaldı${
                  groups.notChecked.length > 0 ? `, ${groups.notChecked.length} tanesi ölçülemedi` : ''
                }. ${attempt.gate.summary}`
          }
        </p>
        <div className="tally" aria-label="Kontrol özeti">
          <CheckTag status="passed" label={`${groups.passed.length} geçti`} />
          <CheckTag status="failed" label={`${groups.failed.length} kaldı`} />
          <CheckTag status="not_checked" label={`${groups.notChecked.length} kontrol edilmedi`} />
        </div>
        {attempt.waivers.length > 0 ? (
          <section aria-labelledby="grp-waived" data-testid="group-waived">
            <h3 className="grp" id="grp-waived">
              Kabul edilenler ({attempt.waivers.length})
            </h3>
            <ul className="checks" style={{ listStyle: 'none' }}>
              {attempt.waivers.map((w) => (
                <li key={w.check_id} className="check">
                  <span className="mono">{w.check_id}</span>: {w.reason}
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        <Group id="failed" title="Kalan" checks={groups.failed} />
        <Group id="not-checked" title="Kontrol edilmedi" checks={groups.notChecked} />
        <Group id="passed" title="Geçen" checks={groups.passed} />
      </>
    )
  }

  return (
    <div data-testid="report">
      {header}
      {/* The evidence comes first: the user judges a visual-verification warning by looking at the pictures. */}
      {station === 'visual_verify' && view.status !== 'pending' ? (
        <VisualEvidence run={run} source={source} verdict={verdict} />
      ) : null}
      {print && station === 'printability' && print.printability.status !== 'none' ? (
        <PrintabilityView doc={print.printability} focusId={print.focusId} onFocus={print.onFocus} />
      ) : null}
      {print && station === 'slice' && print.slice.status !== 'none' ? <SliceView doc={print.slice} /> : null}
      {print && station === 'feedback' && print.feedback.status !== 'none' ? (
        <FeedbackView doc={print.feedback} />
      ) : null}
      {body}
      <SubmissionList run={run} station={station} />
    </div>
  )
}

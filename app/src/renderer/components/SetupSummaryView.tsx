import { type SetupSummary, summaryRows } from '../state/setupSummary'
import { Icon } from './Icon'

/**
 * The facts of a print setup as a short list, with plausibility warnings first and loud (icon + text, not
 * only colour). All strings can come from the daemon: they are rendered as text only.
 */
export function SetupSummaryView({
  summary,
  testId = 'setup-summary'
}: {
  summary: SetupSummary
  testId?: string
}) {
  const rows = summaryRows(summary)
  return (
    <div className="ps" data-testid={testId}>
      {summary.warnings.length > 0 ? (
        <ul className="ps-warn" aria-label="Kurulum uyarıları" data-testid={`${testId}-warnings`}>
          {summary.warnings.map((w) => (
            <li key={w}>
              <Icon name="accept" size={16} className="st-waiting" />
              <span>
                <b>Uyarı:</b> {w}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      <dl className="ps-rows">
        {rows.map((r) => (
          <div key={r.label}>
            <dt>{r.label}</dt>
            <dd>{r.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

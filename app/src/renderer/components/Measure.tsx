import type { Check } from '../api'
import { formatMeasured, formatTolerance } from '../state/format'

/** Beklenen / Ölçülen / Tolerans block (numbers get Turkish formatting; text is shown as-is). */
export function Measure({ check, big }: { check: Check; big?: boolean }) {
  const unit = check.unit ?? ''
  const cell = (label: string, value: string, measured = false) => (
    <div className={measured ? (big ? 'bad' : 'act') : undefined}>
      <dt>{label}</dt>
      <dd>
        {value}
        {unit && value !== '—' ? <small> {unit}</small> : null}
      </dd>
    </div>
  )
  const body = (
    <>
      {cell('Beklenen', formatMeasured(check.expected, check.unit))}
      {cell('Ölçülen', formatMeasured(check.actual, check.unit), true)}
      {cell('Tolerans', formatTolerance(check.tolerance))}
    </>
  )
  return big ? (
    <dl className="measure" aria-label="Beklenen, ölçülen ve tolerans" data-testid="measure">
      {body}
    </dl>
  ) : (
    <dl className="check-vals" aria-label="Beklenen, ölçülen ve tolerans">
      {body}
    </dl>
  )
}

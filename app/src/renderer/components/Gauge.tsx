import { buildGauge, formatMeasured, formatTolerance } from '../state/format'

interface Props {
  expected: unknown
  actual: unknown
  tolerance: unknown
  unit: string
}

/** Ruler with the tolerance band, expected and measured marks. Numeric values only. */
export function Gauge({ expected, actual, tolerance, unit }: Props) {
  const g = buildGauge(expected, actual, tolerance, unit)
  if (!g) return null
  const label =
    `Ölçülen ${formatMeasured(actual, unit)} ${unit}, beklenen ${formatMeasured(expected, unit)} ${unit}, ` +
    `tolerans ${formatTolerance(tolerance)} ${unit}. Sapma ${g.deviationLabel}.`
  return (
    <div className="gauge" role="img" aria-label={label} data-testid="gauge">
      <div className="track" />
      <div className="band" style={{ left: `${g.bandLeft}%`, width: `${g.bandWidth}%` }} />
      <div className="dev" style={{ left: `${g.deviationLeft}%`, width: `${g.deviationWidth}%` }} />
      <div className="mk act" style={{ left: `${g.actual}%` }}>
        <b>{formatMeasured(actual, unit)}</b>
      </div>
      <div className="mk exp" style={{ left: `${g.expected}%` }}>
        <b>{formatMeasured(expected, unit)}</b>
      </div>
      <div className="devl" style={{ left: `${(g.deviationLeft + g.deviationWidth / 2).toFixed(2)}%` }}>
        {g.deviationLabel}
      </div>
      {g.ticks.map((t) => (
        <span key={t.label} className="tick" style={{ left: `${t.at}%` }}>
          {t.label}
        </span>
      ))}
    </div>
  )
}

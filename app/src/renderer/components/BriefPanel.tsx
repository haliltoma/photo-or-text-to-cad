import {
  type Brief,
  type BriefDim,
  type BriefHole,
  type DimSource,
  SOURCE_TEXT,
  isUnconfirmedGuess
} from '../state/designBrief'
import { formatNumber } from '../state/format'
import { ROUTE_TEXT } from '../state/labels'
import type { Doc } from '../state/useArtifactDoc'
import { pointText } from '../viewer/annotations'
import { Icon, type IconName } from './Icon'
import { AGENT_TEXT } from '../state/agentText'

const SOURCE_ICON: Record<DimSource, IconName> = {
  user: 'src-user',
  standard: 'src-standard',
  derived: 'src-derived',
  inferred: 'src-inferred'
}

/**
 * Where a number came from. Icon and text, never colour alone. A guess nobody has confirmed is the one case
 * that stands out: it must not read like a fact.
 */
export function SourceTag({ dim }: { dim: BriefDim }) {
  if (dim.source === null) {
    return (
      <span className="src src-unknown" data-source="unknown">
        <Icon name="src-inferred" size={16} />
        Kaynak belirtilmemiş
      </span>
    )
  }
  const guess = isUnconfirmedGuess(dim)
  const suffix = dim.source === 'inferred' ? (dim.confirmed ? ' · onaylandı' : ' · onaysız') : ''
  return (
    <span
      className={`src src-${dim.source}${guess ? ' src-guess' : ''}`}
      data-source={dim.source}
      data-guess={guess ? 'true' : undefined}
    >
      <Icon name={SOURCE_ICON[dim.source]} size={16} />
      {SOURCE_TEXT[dim.source]}
      {suffix}
      {guess ? <span className="sr-only"> (tahmin ve henüz onaylanmadı)</span> : null}
    </span>
  )
}

const unitText = (unit: string): string => (unit === 'deg' ? '°' : ` ${unit}`)

export function dimText(d: BriefDim): string {
  const value = `${formatNumber(d.value, { maxFraction: 3 })}${unitText(d.unit)}`
  return d.tol !== null && d.tol > 0 ? `${value} ± ${formatNumber(d.tol, { maxFraction: 3 })}` : value
}

const AXIS_NAMES: [number[], string][] = [
  [[1, 0, 0], '+X'],
  [[-1, 0, 0], '−X'],
  [[0, 1, 0], '+Y'],
  [[0, -1, 0], '−Y'],
  [[0, 0, 1], '+Z'],
  [[0, 0, -1], '−Z']
]

function axisText(axis: BriefHole['axis']): string | null {
  if (!axis) return null
  const hit = AXIS_NAMES.find(([v]) => v.every((x, i) => Math.abs(x - axis[i]!) < 1e-6))
  return hit ? hit[1] : pointText(axis)
}

function Row({ label, dim, children }: { label: string; dim?: BriefDim | null; children?: React.ReactNode }) {
  return (
    <div className="brief-row">
      <dt>{label}</dt>
      <dd>
        <span className="num">{dim ? dimText(dim) : children}</span>
        {dim ? <SourceTag dim={dim} /> : null}
        {dim?.note ? <span className="help brief-note">{dim.note}</span> : null}
      </dd>
    </div>
  )
}

function HoleItem({ hole }: { hole: BriefHole }) {
  const axis = axisText(hole.axis)
  const kind =
    hole.through === true
      ? 'boydan boya'
      : hole.through === false
        ? hole.depth
          ? `kör, derinlik ${dimText(hole.depth)}`
          : 'kör'
        : null
  return (
    <li className="brief-hole" data-testid={`brief-hole-${hole.id}`}>
      <b className="mono">{hole.id}</b>
      <dl className="brief-hole-dl">
        {hole.diameter ? (
          <div className="brief-row">
            <dt>Çap</dt>
            <dd>
              <span className="num">Ø{dimText(hole.diameter)}</span>
              <SourceTag dim={hole.diameter} />
              {hole.diameter.note ? <span className="help brief-note">{hole.diameter.note}</span> : null}
            </dd>
          </div>
        ) : null}
        {hole.position ? (
          <div className="brief-row">
            <dt>Konum</dt>
            <dd>
              <span className="num">{pointText(hole.position)} mm</span>
            </dd>
          </div>
        ) : null}
        {axis || kind ? (
          <div className="brief-row">
            <dt>Eksen</dt>
            <dd>
              <span className="num">{[axis, kind].filter(Boolean).join(' · ')}</span>
            </dd>
          </div>
        ) : null}
      </dl>
    </li>
  )
}

const AXES = ['X', 'Y', 'Z'] as const

function BriefBody({ brief }: { brief: Brief }) {
  const sizes = brief.size.map((d, i) => ({ axis: AXES[i]!, dim: d })).filter((s) => s.dim !== null)
  return (
    <div data-testid="brief">
      {brief.title ? (
        <h4 className="brief-title" data-testid="brief-title">
          {brief.title}
        </h4>
      ) : null}
      {brief.summary ? <p data-testid="brief-summary">{brief.summary}</p> : null}
      {brief.route ? (
        <p className="help">
          Yol: <b>{ROUTE_TEXT[brief.route] ?? brief.route}</b>
        </p>
      ) : null}
      {brief.placement ? (
        <section className="brief-sec" aria-labelledby="brief-h-placement">
          <h5 id="brief-h-placement">Yerleşim</h5>
          <p data-testid="brief-placement">{brief.placement}</p>
        </section>
      ) : null}
      {sizes.length > 0 ? (
        <section className="brief-sec" aria-labelledby="brief-h-size">
          <h5 id="brief-h-size">Ana ölçüler</h5>
          <dl className="brief-dl" data-testid="brief-size">
            {sizes.map((s) => (
              <Row key={s.axis} label={`${s.axis} boyutu`} dim={s.dim} />
            ))}
            {brief.volumeMm3 !== null ? (
              <Row label="Beklenen hacim">{formatNumber(brief.volumeMm3, { maxFraction: 2 })} mm³</Row>
            ) : null}
          </dl>
        </section>
      ) : null}
      {brief.parameters.length > 0 ? (
        <section className="brief-sec" aria-labelledby="brief-h-params">
          <h5 id="brief-h-params">Parametreler</h5>
          <dl className="brief-dl" data-testid="brief-params">
            {brief.parameters.map((p) => (
              <Row key={p.name} label={p.label} dim={p.dim} />
            ))}
          </dl>
        </section>
      ) : null}
      {brief.holes.length > 0 ? (
        <section className="brief-sec" aria-labelledby="brief-h-holes">
          <h5 id="brief-h-holes">Delikler ({brief.holes.length})</h5>
          <ul className="brief-holes" style={{ listStyle: 'none' }} data-testid="brief-holes">
            {brief.holes.map((h) => (
              <HoleItem key={h.id} hole={h} />
            ))}
          </ul>
        </section>
      ) : null}
      {brief.assumptions.length > 0 ? (
        <section className="brief-sec" aria-labelledby="brief-h-assume">
          <h5 id="brief-h-assume">Varsayımlar</h5>
          <ul className="brief-list" data-testid="brief-assumptions">
            {brief.assumptions.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </section>
      ) : null}
      {brief.purpose || brief.material ? (
        <section className="brief-sec" aria-labelledby="brief-h-purpose">
          <h5 id="brief-h-purpose">Amaç</h5>
          {brief.purpose ? <p data-testid="brief-purpose">{brief.purpose}</p> : null}
          {brief.material ? <p className="help">Malzeme: {brief.material}</p> : null}
        </section>
      ) : null}
      {brief.openQuestions.length > 0 ? (
        <section className="brief-sec" aria-labelledby="brief-h-open">
          <h5 id="brief-h-open">Açık sorular</h5>
          <ul className="brief-list">
            {brief.openQuestions.map((q, i) => (
              <li key={i}>{q}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  )
}

/** "Tasarım özeti": every number with its source; empty, waiting and broken-file states never throw. */
export function BriefPanel({
  doc,
  analysis
}: {
  doc: Doc<Brief>
  analysis: 'idle' | 'working' | 'waiting_agent' | 'waiting_user' | 'done'
}) {
  if (doc.status === 'ready') return <BriefBody brief={doc.value} />
  if (doc.status === 'loading')
    return (
      <div
        className="skeleton"
        role="status"
        aria-label="Tasarım özeti yükleniyor"
        data-testid="brief-loading"
      />
    )
  if (doc.status === 'error')
    return (
      <div className="empty" data-testid="brief-error">
        <b>Tasarım özeti gösterilemiyor</b>
        <span>{doc.reason}</span>
      </div>
    )
  const waiting =
    analysis === 'working'
      ? ['Analiz sürüyor', 'Özet, analiz bitince burada görünür.']
      : analysis === 'waiting_agent'
        ? [AGENT_TEXT.briefPreparing, 'Özet gönderilince ve onaylanınca burada görünür.']
        : analysis === 'waiting_user'
          ? ['Özet senden yanıt bekliyor', 'Soruyu yanıtla; onaylanan özet burada görünür.']
          : null
  if (analysis === 'done')
    return (
      <div className="empty" data-testid="brief-empty">
        <b>Özet bulunamadı</b>
        <span>Analiz bitti ama özet dosyası görünmüyor.</span>
      </div>
    )
  return waiting ? (
    <div className="empty" role="status" data-testid="brief-waiting">
      <b>{waiting[0]}</b>
      <span>{waiting[1]}</span>
    </div>
  ) : (
    <div className="empty" data-testid="brief-empty">
      <b>Özet henüz yok</b>
      <span>Girdi verince Analiz istasyonu ölçüleri ve yolu buraya yazar.</span>
    </div>
  )
}

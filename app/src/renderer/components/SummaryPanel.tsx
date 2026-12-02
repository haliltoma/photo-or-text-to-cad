import type { Brief } from '../state/designBrief'
import { ROUTE_TEXT, RUN_STATUS_TEXT } from '../state/labels'
import type { RunState } from '../state/runState'
import type { Doc } from '../state/useArtifactDoc'
import { BriefPanel } from './BriefPanel'

const INPUT_KINDS = new Set(['input_text', 'input_image', 'input_file'])
const KIND_TEXT: Record<string, string> = {
  input_text: 'metin',
  input_image: 'fotoğraf',
  input_file: 'dosya'
}

/** "Girdi ve özet": what went into the run and its current summary. */
const NO_BRIEF: Doc<Brief> = { status: 'none' }

export function SummaryPanel({ run, brief = NO_BRIEF }: { run: RunState | null; brief?: Doc<Brief> }) {
  if (!run) return <div className="empty">Henüz bir çalıştırma yok.</div>
  const analysis = run.stations.find((s) => s.id === 'analysis')
  const analysisState =
    analysis?.status === 'running'
      ? 'working'
      : analysis?.status === 'waiting_agent'
        ? 'waiting_agent'
        : analysis?.status === 'waiting_user'
          ? 'waiting_user'
          : analysis?.status === 'passed' || analysis?.status === 'passed_waived'
            ? 'done'
            : 'idle'
  const inputs = run.artifacts.filter((a) => INPUT_KINDS.has(a.kind))
  return (
    <>
      <section className="sec">
        <h3>Girdi</h3>
        {inputs.length === 0 ? (
          <p className="help">
            {run.status === 'idle'
              ? 'Girdi, hat başlatılırken eklenir.'
              : 'Bu çalıştırmada kayıtlı girdi görünmüyor.'}
          </p>
        ) : (
          <ul className="attach" style={{ listStyle: 'none' }} data-testid="inputs">
            {inputs.map((a) => (
              <li key={a.id} className="att">
                <i aria-hidden="true" />
                <span>
                  {a.path.split('/').pop()} · {KIND_TEXT[a.kind]}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="sec" aria-labelledby="brief-h">
        <h3 id="brief-h">Tasarım özeti</h3>
        <BriefPanel doc={brief} analysis={analysisState} />
      </section>
      <section className="sec">
        <h3>Çalıştırma özeti</h3>
        <dl className="params">
          <dt>Durum</dt>
          <dd>{RUN_STATUS_TEXT[run.status]}</dd>
          <dt>Yol</dt>
          <dd>{run.route ? (ROUTE_TEXT[run.route] ?? run.route) : 'Henüz seçilmedi'}</dd>
          <dt>Revizyon</dt>
          <dd>{run.revision}</dd>
        </dl>
      </section>
    </>
  )
}

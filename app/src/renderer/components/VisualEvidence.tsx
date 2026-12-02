import { useEffect, useRef, useState } from 'react'
import type { Artifact, Check } from '../api'
import { renderSheets } from '../state/artifacts'
import type { RunState } from '../state/runState'
import { latestAttempt } from '../state/selectors'
import type { Verdict } from '../state/runDocs'
import { type Doc, useArtifactImageUrl } from '../state/useArtifactDoc'
import { Icon } from './Icon'
import { AGENT_TEXT } from '../state/agentText'

export interface ImageSource {
  artifactContent(artifactId: string): Promise<ArrayBuffer>
}

const SHEET_TEXT = {
  overview: {
    title: 'Kontak sayfası',
    alt: 'Modelin kontak sayfası: izometrik, ön, üst ve sağ görünüm'
  },
  section: {
    title: 'Kesit sayfası',
    alt: 'Modelin kesit sayfası: iç boşlukları gösteren dört kesit görünümü'
  }
} as const

const CHECK_PREFIX = 'visual.items.'
const LABEL_PREFIX = 'Görsel denetim: '

function Zoomable({
  artifact,
  source,
  kind
}: {
  artifact: Artifact
  source: ImageSource
  kind: 'overview' | 'section'
}) {
  const image = useArtifactImageUrl(source, artifact)
  const dialog = useRef<HTMLDialogElement>(null)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const d = dialog.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])
  const text = SHEET_TEXT[kind]
  return (
    <figure className="shot" data-testid={`render-${kind}`} data-state={image.status}>
      <figcaption>{text.title}</figcaption>
      {image.status === 'ready' && image.url ? (
        <>
          <button
            type="button"
            className="shot-btn"
            aria-label={`${text.title}: büyüt`}
            data-testid={`render-${kind}-open`}
            onClick={() => setOpen(true)}
          >
            <img src={image.url} alt={text.alt} />
          </button>
          <dialog
            ref={dialog}
            className="shot-dialog"
            aria-label={text.title}
            onClose={() => setOpen(false)}
            data-testid={`render-${kind}-dialog`}
          >
            <img src={image.url} alt={text.alt} />
            <div className="actions">
              <button type="button" className="btn btn-primary" onClick={() => setOpen(false)}>
                Kapat
              </button>
            </div>
          </dialog>
        </>
      ) : image.status === 'error' ? (
        <p className="help" role="alert">
          Görsel yüklenemedi.
        </p>
      ) : (
        <div className="skeleton shot-skeleton" role="status" aria-label="Görsel yükleniyor" />
      )}
    </figure>
  )
}

interface ChecklistRow {
  id: string
  label: string
  verdict: 'ok' | 'not_ok' | 'missing'
  note: string
}

function checklist(checks: readonly Check[], verdict: Verdict | null): ChecklistRow[] {
  const rows: ChecklistRow[] = []
  const seen = new Set<string>()
  for (const c of checks) {
    if (!c.id.startsWith(CHECK_PREFIX)) continue
    const id = c.id.slice(CHECK_PREFIX.length)
    const given = verdict?.items.find((i) => i.item === id)
    seen.add(id)
    rows.push({
      id,
      label: c.label.startsWith(LABEL_PREFIX) ? c.label.slice(LABEL_PREFIX.length) : c.label,
      verdict: given ? (given.ok ? 'ok' : 'not_ok') : 'missing',
      note: given?.note ?? ''
    })
  }
  for (const i of verdict?.items ?? []) {
    if (!seen.has(i.item))
      rows.push({ id: i.item, label: i.item, verdict: i.ok ? 'ok' : 'not_ok', note: i.note })
  }
  return rows
}

const VERDICT_TEXT = { ok: 'Uygun', not_ok: 'Uygun değil', missing: AGENT_TEXT.verdictMissing } as const

/**
 * What the user needs to see before accepting a visual-verification warning: the renders the AI looked at and
 * its verdict item by item. Notes and issues are the AI's own words, shown as plain text.
 */
export function VisualEvidence({
  run,
  source,
  verdict
}: {
  run: RunState
  source: ImageSource | null
  verdict: Doc<Verdict>
}) {
  const parsed = verdict.status === 'ready' ? verdict.value : null
  const sheets = renderSheets(run, parsed?.renderId || null)
  const gate = latestAttempt(run, 'visual_verify')?.gate
  const rows = checklist(gate?.checks ?? [], parsed)
  const hasRender = sheets.overview !== null || sheets.section !== null

  return (
    <section aria-labelledby="grp-visual" data-testid="visual-evidence" className="visual-evidence">
      <h3 className="grp" id="grp-visual">
        Görsel kanıt
      </h3>
      {hasRender && source ? (
        <div className="shots">
          {sheets.overview ? <Zoomable artifact={sheets.overview} source={source} kind="overview" /> : null}
          {sheets.section ? <Zoomable artifact={sheets.section} source={source} kind="section" /> : null}
        </div>
      ) : (
        <p className="help" data-testid="render-none">
          Bu istasyon için henüz görsel üretilmedi.
        </p>
      )}
      {sheets.renderId ? (
        <p className="help">
          Görsel kimliği: <span className="mono">{sheets.renderId}</span>
        </p>
      ) : null}

      <h3 className="grp" id="grp-verdict">
        {AGENT_TEXT.verdictHeading}
      </h3>
      {verdict.status === 'loading' ? (
        <div className="skeleton" role="status" aria-label="Hüküm yükleniyor" />
      ) : verdict.status === 'error' ? (
        <p className="help" role="alert" data-testid="verdict-error">
          {verdict.reason}
        </p>
      ) : parsed === null ? (
        <p className="help" data-testid="verdict-none">
          {AGENT_TEXT.verdictNone}
        </p>
      ) : (
        <>
          {hasRender && !sheets.matchesVerdict ? (
            <p className="help verdict-stale" role="status" data-testid="verdict-stale">
              Bu hüküm, burada gösterilenden başka bir görsel için verilmiş (
              <span className="mono">{parsed.renderId}</span>).
            </p>
          ) : null}
          <p data-testid="verdict-matches">
            <Icon
              name={parsed.matches ? 'passed' : 'failed'}
              size={16}
              className={parsed.matches ? 'st-passed' : 'st-failed'}
            />{' '}
            Model isteğe {parsed.matches ? 'benziyor' : 'benzemiyor'}.
          </p>
        </>
      )}
      {rows.length > 0 ? (
        <ul className="checks verdict-items" style={{ listStyle: 'none' }} data-testid="verdict-items">
          {rows.map((r) => (
            <li
              key={r.id}
              className="check verdict-item"
              data-verdict={r.verdict}
              data-testid={`verdict-item-${r.id}`}
            >
              <div className="check-title">
                <span className="lbl">{r.label}</span>
                <span
                  className={`tag tag-${r.verdict === 'ok' ? 'passed' : r.verdict === 'not_ok' ? 'failed' : 'not_checked'}`}
                >
                  <Icon
                    name={r.verdict === 'ok' ? 'passed' : r.verdict === 'not_ok' ? 'failed' : 'unchecked'}
                    className={`st-${r.verdict === 'ok' ? 'passed' : r.verdict === 'not_ok' ? 'failed' : 'not_checked'}`}
                  />
                  {VERDICT_TEXT[r.verdict]}
                </span>
              </div>
              {r.note ? <p className="check-more verdict-note">{r.note}</p> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {parsed && parsed.issues.length > 0 ? (
        <>
          <h3 className="grp" id="grp-issues">
            {AGENT_TEXT.issues(parsed.issues.length)}
          </h3>
          <ul className="checks" style={{ listStyle: 'none' }} data-testid="verdict-issues">
            {parsed.issues.map((i, n) => (
              <li key={n} className="check" data-severity={i.severity}>
                <div className="check-title">
                  <span className="lbl">{i.what}</span>
                  <span className={`tag tag-${i.severity === 'blocking' ? 'failed' : 'waiting'}`}>
                    {i.severity === 'blocking' ? 'Engelleyici' : 'Küçük'}
                  </span>
                </div>
                {i.where ? <p className="help">Yeri: {i.where}</p> : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  )
}

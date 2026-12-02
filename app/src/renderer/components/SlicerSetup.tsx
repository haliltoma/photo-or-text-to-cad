import { useState } from 'react'
import type { SlicerView } from '../state/slicerFlow'
import { elapsedText, slicerLine } from '../state/slicerFlow'
import { formatNumber } from '../state/format'
import { PRINT_TEXT as T } from '../state/printText'
import type { PrintState } from '../state/printService'
import { Icon } from './Icon'

const STAGE_INDEX = { preparing: 0, downloading: 0, verifying: 1 } as const

/** Calm progress of the automatic slicer install: stage list, a bar (indeterminate when no number is known) and elapsed time. */
export function SlicerProgress({ view, now }: { view: SlicerView; now: number }) {
  const stage = view.stage ?? 'preparing'
  const current = STAGE_INDEX[stage]
  const pct = view.progress !== null ? Math.round(view.progress * 100) : null
  const elapsed = view.elapsedS !== null ? elapsedText(Math.max(view.elapsedS, 0)) : ''
  void now
  return (
    <div className="sl-progress" data-testid="slicer-progress" data-stage={stage}>
      <p className="sl-now" role="status">
        <Icon name="running" className="st-running spin" />
        <b data-testid="slicer-stage-text">
          {stage === 'downloading' && pct !== null
            ? T.slicer.downloading(`%${formatNumber(pct)}`)
            : stage === 'verifying'
              ? T.slicer.verifying
              : T.slicer.preparing}
        </b>
      </p>
      <progress
        className="sl-bar"
        aria-label="Dilimleyici kurulumu"
        {...(stage === 'downloading' && pct !== null ? { value: pct, max: 100 } : {})}
        data-testid="slicer-bar"
      />
      <ol className="sl-stages" aria-label="Kurulum adımları">
        {T.slicer.stages.map((name, i) => (
          <li
            key={name}
            aria-current={i === current ? 'step' : undefined}
            data-done={i < current ? 'true' : undefined}
          >
            {i < current ? <Icon name="passed" size={16} className="st-passed" /> : null}
            {name}
          </li>
        ))}
      </ol>
      <p className="help">
        {T.slicer.workingHelp}
        {elapsed ? ` ${T.slicer.elapsed(elapsed)}.` : ''}
      </p>
    </div>
  )
}

function lastTest(print: PrintState): string {
  const smoke = print.status?.slicer.last_smoke
  if (!smoke) return T.slicer.noTest
  const when = smoke.at ? new Date(smoke.at) : null
  const date =
    when && !Number.isNaN(when.getTime())
      ? when.toLocaleString('tr-TR', {
          day: 'numeric',
          month: 'long',
          year: 'numeric',
          hour: '2-digit',
          minute: '2-digit'
        })
      : ''
  return T.slicer.lastTest(smoke.ok, date)
}

/** Ayarlar > Dilimleyici. */
export function SlicerSection({
  view,
  print,
  now,
  onInstall,
  onCheck,
  onAuto
}: {
  view: SlicerView
  print: PrintState
  now: number
  onInstall: () => void
  onCheck: () => void
  onAuto: (on: boolean) => void
}) {
  const [detail, setDetail] = useState(false)
  const working = view.phase === 'working'
  return (
    <section
      className="cn-sec sl"
      aria-labelledby="sl-title"
      data-testid="slicer-section"
      data-phase={view.phase}
    >
      <h3 id="sl-title">{T.slicer.heading}</h3>
      <p className="help">{T.slicer.what}</p>

      {view.phase === 'unavailable' ? (
        <p className="help">{T.slicer.unavailable}</p>
      ) : view.phase === 'unknown' ? (
        <div className="skeleton" role="status" aria-label="Dilimleyici durumu yükleniyor" />
      ) : working ? (
        <SlicerProgress view={view} now={now} />
      ) : null}

      {view.phase === 'failed' && view.failure ? (
        <div className="sl-fail" role="alert" data-testid="slicer-failure" data-kind={view.failure.kind}>
          <p>
            <Icon name="failed" size={16} className="st-failed" /> <b>{view.failure.title}</b>
          </p>
          <p>{view.failure.help}</p>
          <div className="actions">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              data-testid="slicer-retry"
              onClick={onInstall}
            >
              {T.slicer.retry}
            </button>
            <button
              type="button"
              className="btn btn-quiet btn-sm"
              aria-expanded={detail}
              onClick={() => setDetail((d) => !d)}
            >
              {T.slicer.detail}
            </button>
          </div>
          {detail ? <pre className="agent-instructions mono">{view.failure.detail}</pre> : null}
        </div>
      ) : null}

      {view.phase === 'missing' ? (
        <div className="sl-missing">
          <p>
            <Icon name="download" size={16} /> {T.slicer.missing}
          </p>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            data-testid="slicer-install"
            onClick={onInstall}
          >
            {T.slicer.install}
          </button>
        </div>
      ) : null}

      {view.active ? (
        <dl className="ps-rows" data-testid="slicer-facts">
          <div>
            <dt>Etkin sürüm</dt>
            <dd data-testid="slicer-active">{view.active}</dd>
          </div>
          {view.previous ? (
            <div>
              <dt>Önceki sürüm</dt>
              <dd data-testid="slicer-previous">{view.previous}</dd>
            </div>
          ) : null}
          <div>
            <dt>Deneme dilimi</dt>
            <dd data-testid="slicer-smoke">{lastTest(print).replace('Son deneme dilimi: ', '')}</dd>
          </div>
        </dl>
      ) : null}

      {view.phase === 'ready' || view.phase === 'failed' ? (
        <div className="actions sl-actions">
          <button
            type="button"
            className="btn btn-sm"
            data-testid="slicer-check"
            disabled={working || print.checking}
            onClick={onCheck}
          >
            {print.checking ? T.slicer.checking : T.slicer.checkNow}
          </button>
          {view.previous ? (
            <>
              <button
                type="button"
                className="btn btn-sm"
                data-testid="slicer-rollback"
                disabled
                aria-describedby="sl-rb"
              >
                {T.slicer.rollback}
              </button>
              <span className="help" id="sl-rb">
                {T.slicer.rollbackMissing}
              </span>
            </>
          ) : null}
        </div>
      ) : null}
      {print.upToDate ? (
        <p className="help" role="status" data-testid="slicer-uptodate">
          {T.slicer.upToDate}
        </p>
      ) : null}

      {view.phase !== 'unavailable' ? (
        <label className="sl-auto">
          <input
            type="checkbox"
            checked={print.autoUpdate}
            data-testid="slicer-auto"
            onChange={(e) => onAuto(e.target.checked)}
          />
          <span>
            {T.slicer.auto}
            <span className="help sl-auto-help">{T.slicer.autoHelp}</span>
          </span>
        </label>
      ) : null}
    </section>
  )
}

/** The status-bar chip: only while something is happening or wrong (or just done), always a short sentence. */
export function slicerChip(
  view: SlicerView
): { icon: 'running' | 'failed' | 'passed' | 'unchecked'; text: string } | null {
  switch (view.phase) {
    case 'working':
      return { icon: 'running', text: slicerLine(view) }
    case 'failed':
      return { icon: 'failed', text: slicerLine(view) }
    case 'missing':
      return { icon: 'unchecked', text: slicerLine(view) }
    case 'ready':
      return { icon: 'passed', text: slicerLine(view) }
    default:
      return null
  }
}

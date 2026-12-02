import { useEffect, useId, useRef, useState } from 'react'
import type { FeedbackReport, Question, StationId } from '../api'
import { applyAnswer, feedbackAsk } from '../state/feedbackAsk'
import { STATION_NAMES, stationNumber } from '../state/labels'
import { PRINT_TEXT as T } from '../state/printText'
import { DecisionTag } from './DecisionTag'
import { Icon } from './Icon'

interface Props {
  station: StationId
  question: Question
  report: FeedbackReport | null
  enabled: boolean
  onAnswer: (answers: Record<string, string>) => Promise<boolean>
}

/**
 * The feedback decision after slicing: every suggestion is a card with a checkbox (what, why, expected effect),
 * and three buttons: print as is, apply the ticked ones, stop. Suggestion texts come from the daemon: text only.
 */
export function FeedbackQuestion({ station, question, report, enabled, onAnswer }: Props) {
  const ask = feedbackAsk(question, report)
  const uid = useId()
  const [picked, setPicked] = useState<number[]>([])
  const [sent, setSent] = useState(false)
  const [hint, setHint] = useState(false)
  const head = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    const a = document.activeElement
    const typing = a instanceof HTMLElement && a.matches('input, textarea, select, [contenteditable]')
    if (!typing) head.current?.focus()
  }, [question.id])

  const send = (value: string): void => {
    setSent(true)
    void onAnswer({ [question.id]: value }).then((ok) => !ok && setSent(false))
  }
  const toggle = (n: number): void => {
    setHint(false)
    setPicked((p) => (p.includes(n) ? p.filter((x) => x !== n) : [...p, n]))
  }

  return (
    <section
      className="dock-wait fb"
      aria-labelledby={`${uid}-t`}
      data-testid="feedback-card"
      data-decision="true"
    >
      <div className="dock-head" style={{ marginBottom: 'var(--space-2)' }}>
        <Icon name="waiting" size={28} className="st-waiting" />
        <div className="ttl">
          <span className="where">
            <b>Seni bekliyorum</b> · İstasyon {stationNumber(station)} · {STATION_NAMES[station]}
          </span>
          <h2 id={`${uid}-t`} tabIndex={-1} ref={head} data-testid="question-text">
            {T.feedback.heading}
          </h2>
        </div>
        <DecisionTag />
      </div>
      <p className="qctx" data-testid="feedback-summary">
        {ask.summary || T.feedback.intro}
      </p>
      {ask.items.length === 0 ? (
        <p className="help">{T.feedback.none}</p>
      ) : (
        <ol className="fb-list" aria-label="Öneriler">
          {ask.items.map((it) => (
            <li
              key={it.n}
              className="fb-item"
              data-testid="feedback-item"
              data-picked={picked.includes(it.n) ? 'true' : undefined}
            >
              <label>
                {ask.canApply ? (
                  <input
                    type="checkbox"
                    checked={picked.includes(it.n)}
                    disabled={!enabled || sent}
                    data-testid={`feedback-pick-${it.n}`}
                    onChange={() => toggle(it.n)}
                  />
                ) : null}
                <span className="fb-body">
                  <b className="fb-title">
                    <span className="fb-n">{it.n}.</span> {it.title}
                  </b>
                  {it.why ? (
                    <span className="fb-line">
                      <span className="fb-k">{T.feedback.why}:</span> {it.why}
                    </span>
                  ) : null}
                  {it.effect ? (
                    <span className="fb-line fb-effect" data-testid="feedback-effect">
                      <span className="fb-k">{T.feedback.expected}:</span> {it.effect}
                    </span>
                  ) : null}
                </span>
              </label>
            </li>
          ))}
        </ol>
      )}
      <div className="actions" role="group" aria-label="Geri besleme kararı">
        <button
          type="button"
          className="btn btn-primary"
          data-testid="feedback-accept"
          disabled={!enabled || sent}
          onClick={() => send(ask.accept)}
        >
          {T.feedback.accept}
        </button>
        {ask.canApply ? (
          <button
            type="button"
            className="btn"
            data-testid="feedback-apply"
            disabled={!enabled || sent}
            aria-describedby={hint ? `${uid}-h` : undefined}
            onClick={() => (picked.length === 0 ? setHint(true) : send(applyAnswer(ask.apply, picked)))}
          >
            {T.feedback.apply}
            {picked.length > 0 ? ` (${picked.length})` : ''}
          </button>
        ) : null}
        <button
          type="button"
          className="btn btn-quiet"
          data-testid="feedback-stop"
          disabled={!enabled || sent}
          onClick={() => send(ask.stop)}
        >
          {T.feedback.stop}
        </button>
        {hint ? (
          <span className="help" id={`${uid}-h`} role="alert" data-testid="feedback-hint">
            {T.feedback.selectOne}
          </span>
        ) : null}
      </div>
    </section>
  )
}

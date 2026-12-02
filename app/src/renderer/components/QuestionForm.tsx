import { useEffect, useRef, useState } from 'react'
import type { Question } from '../api'
import { STATION_NAMES, stationNumber } from '../state/labels'
import type { StationId } from '../api'
import { parseDecimal } from '../state/format'
import { isDecisionQuestion } from '../state/decisions'
import { DecisionTag } from './DecisionTag'
import { Icon } from './Icon'

interface Props {
  station: StationId
  questions: readonly Question[]
  enabled: boolean
  /** Receives all answers at once (question id -> text; numbers use a dot decimal). */
  onSubmit: (answers: Record<string, string>) => Promise<boolean>
  onInvalid: (message: string) => void
}

/** Leading number of an option such as "4,5 · M4 geçiş". */
function optionValue(option: string, numeric: boolean): string {
  if (!numeric) return option
  const m = /^\s*([+-]?\d+(?:[.,]\d+)?)/.exec(option)
  return m ? m[1]! : option
}

/** Asks the open questions one at a time (SPEC §4); the answers are posted together after the last. */
/** Remounts per question set, so drafts never leak between attempts. */
export function QuestionForm(props: Props) {
  return <QuestionFormBody key={props.questions.map((q) => q.id).join('|')} {...props} />
}

function QuestionFormBody({ station, questions, enabled, onSubmit, onInvalid }: Props) {
  const [index, setIndex] = useState(0)
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [draft, setDraft] = useState('')
  const [invalid, setInvalid] = useState<string | null>(null)
  const [sent, setSent] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  const question = questions[Math.min(index, questions.length - 1)]

  // Take focus unless the user is typing somewhere else (SPEC §4).
  useEffect(() => {
    const active = document.activeElement
    const typing =
      active instanceof HTMLElement &&
      active !== input.current &&
      active.matches('input, textarea, select, [contenteditable]')
    if (!typing) input.current?.focus()
  }, [question?.id])

  if (!question) return null
  const numeric = question.unit !== null && question.unit !== undefined && question.unit !== ''
  const last = index >= questions.length - 1

  function submit(e?: React.FormEvent): void {
    e?.preventDefault()
    if (!question || sent) return
    const text = draft.trim()
    let value = text
    if (numeric) {
      const n = parseDecimal(text)
      if (n === null) {
        const msg =
          text === ''
            ? 'Bir sayı gir.'
            : 'Geçerli bir sayı gir; ondalık için virgül ya da nokta kullanabilirsin.'
        setInvalid(msg)
        onInvalid(msg)
        input.current?.focus()
        return
      }
      value = String(n)
    } else if (text === '') {
      setInvalid('Bir yanıt yaz.')
      onInvalid('Bir yanıt yaz.')
      input.current?.focus()
      return
    }
    const next = { ...answers, [question.id]: value }
    setInvalid(null)
    if (!last) {
      setAnswers(next)
      setIndex(index + 1)
      setDraft('')
      return
    }
    setSent(true)
    void onSubmit(next).then((ok) => !ok && setSent(false))
  }

  return (
    <section className="dock-wait" aria-labelledby="qText" data-testid="dock-wait">
      <div className="dock-head" style={{ marginBottom: 'var(--space-2)' }}>
        <Icon name="waiting" size={28} className="st-waiting" />
        <div className="ttl">
          <span className="where" data-testid="question-where">
            <b>Seni bekliyorum</b> · İstasyon {stationNumber(station)} · {STATION_NAMES[station]} · Soru{' '}
            {index + 1} / {questions.length}
          </span>
        </div>
        {isDecisionQuestion(question.id) ? <DecisionTag /> : null}
      </div>
      <h2 className="qtext" id="qText" data-testid="question-text">
        {question.text}
      </h2>
      <form
        className="qform"
        id="qForm"
        noValidate
        onSubmit={submit}
        style={question.options.length === 0 ? { gridTemplateColumns: 'minmax(9rem,22rem)' } : undefined}
      >
        <div>
          <label className="fl" htmlFor="qInput">
            Yanıtın
          </label>
          <div className="suffix">
            <input
              ref={input}
              id="qInput"
              className="field mono"
              data-testid="question-input"
              inputMode={numeric ? 'decimal' : 'text'}
              autoComplete="off"
              value={draft}
              aria-invalid={invalid ? true : undefined}
              aria-describedby={invalid ? 'qHelp qError' : 'qHelp'}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) submit()
              }}
            />
            {numeric ? <span>{question.unit}</span> : null}
          </div>
          {invalid ? (
            <p
              className="help"
              id="qError"
              role="alert"
              style={{ color: 'var(--status-failed)', fontWeight: 'var(--weight-medium)' }}
            >
              {invalid}
            </p>
          ) : null}
        </div>
        {question.options.length > 0 ? (
          <div>
            <span className="fl" id="qOptLbl">
              Sık kullanılanlar
            </span>
            <div className="chips" role="group" aria-labelledby="qOptLbl">
              {question.options.map((option) => {
                const value = optionValue(option, numeric)
                return (
                  <button
                    key={option}
                    type="button"
                    className="chip"
                    aria-pressed={draft === value}
                    onClick={() => {
                      setDraft(value)
                      setInvalid(null)
                      document.getElementById('qSubmit')?.focus()
                    }}
                  >
                    {option}
                  </button>
                )
              })}
            </div>
          </div>
        ) : null}
      </form>
      <div className="actions" style={{ marginTop: 'var(--space-3)' }}>
        <button
          type="submit"
          form="qForm"
          id="qSubmit"
          className="btn btn-primary"
          data-testid="question-submit"
          disabled={!enabled || sent}
        >
          {last ? 'Yanıtla' : 'Sonraki soru'}{' '}
          <span className="kbd-hint">
            <kbd>↵</kbd>
          </span>
        </button>
        <span className="help" id="qHelp" style={{ alignSelf: 'center' }}>
          {numeric ? 'Sayıyı virgülle ya da noktayla yazabilirsin.' : 'Serbest metin yazabilirsin.'}
          {last ? '' : ' Yanıtlar son sorudan sonra birlikte gönderilir.'}
        </span>
      </div>
    </section>
  )
}

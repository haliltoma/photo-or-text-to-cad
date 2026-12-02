import { useEffect, useRef, useState } from 'react'
import type { Question, StationId } from '../api'
import type { AppController } from '../state/controller'
import { STATION_NAMES, stationNumber } from '../state/labels'
import { PRINT_TEXT as T } from '../state/printText'
import { parseSetupCard } from '../state/setupCard'
import { summaryFromCard } from '../state/setupSummary'
import { usePrint } from '../state/usePrint'
import { DecisionTag } from './DecisionTag'
import { Icon } from './Icon'
import { PrinterPicker } from './PrinterPicker'
import { SetupSummaryView } from './SetupSummaryView'

interface Props {
  station: StationId
  question: Question
  enabled: boolean
  controller: AppController
  onAnswer: (answers: Record<string, string>) => Promise<boolean>
}

/**
 * The print-setup confirmation (`print_setup_*`): the card text as a structured summary, with the plausibility
 * warnings in front. "Onayla" answers it; "Değiştir" opens the picker, saves the new default and asks the line
 * to look again (a changed setup is a new question).
 */
export function SetupQuestion({ station, question, enabled, controller, onAnswer }: Props) {
  const card = parseSetupCard(question.text)
  const print = usePrint(controller)
  const [changing, setChanging] = useState(false)
  const [sent, setSent] = useState(false)
  const head = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    const a = document.activeElement
    const typing = a instanceof HTMLElement && a.matches('input, textarea, select, [contenteditable]')
    if (!typing) head.current?.focus()
  }, [question.id])
  if (!card) return null
  const ready = (print.status?.slicer.active ?? null) !== null
  const approve = question.options[0] ?? T.setupCard.approve

  return (
    <section
      className="dock-wait setup-card"
      aria-labelledby="scTitle"
      data-testid="setup-card"
      data-decision="true"
    >
      <div className="dock-head" style={{ marginBottom: 'var(--space-2)' }}>
        <Icon name="printer" size={28} className="st-waiting" />
        <div className="ttl">
          <span className="where">
            <b>Seni bekliyorum</b> · İstasyon {stationNumber(station)} · {STATION_NAMES[station]}
          </span>
          <h2 id="scTitle" tabIndex={-1} ref={head} data-testid="question-text">
            {T.setupCard.heading}
          </h2>
        </div>
        <DecisionTag />
      </div>
      <p className="help" data-testid="setup-card-title">
        {card.title}
      </p>
      {changing ? (
        <PrinterPicker
          service={controller.print}
          initial={print.setup?.setup ?? null}
          slicerReady={ready}
          idPrefix="sc"
          saveLabel="Bu kurulumu kaydet ve kullan"
          onCancel={() => setChanging(false)}
          onSaved={() => {
            setChanging(false)
            controller.inform('Yeni kurulum kaydedildi. Hat onayını yeniden istiyor.')
            void controller.rerun('printability')
          }}
        />
      ) : (
        <>
          <SetupSummaryView summary={summaryFromCard(card)} testId="setup-card-summary" />
          <p className="qctx">{card.closing}</p>
          <div className="actions">
            <button
              type="button"
              className="btn btn-primary"
              data-testid="setup-approve"
              disabled={!enabled || sent}
              onClick={() => {
                setSent(true)
                void onAnswer({ [question.id]: approve }).then((ok) => !ok && setSent(false))
              }}
            >
              {T.setupCard.approve}
            </button>
            <button
              type="button"
              className="btn"
              data-testid="setup-change"
              disabled={!enabled || sent}
              onClick={() => setChanging(true)}
            >
              {T.setupCard.change}
            </button>
          </div>
        </>
      )}
    </section>
  )
}

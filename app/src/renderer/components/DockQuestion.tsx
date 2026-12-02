import { useContext } from 'react'
import type { Question, StationId } from '../api'
import { ControllerContext } from '../state/context'
import { isFeedbackQuestion, isSetupQuestion } from '../state/decisions'
import { feedbackArtifact } from '../state/artifacts'
import { parseFeedback } from '../state/printDocs'
import { parseSetupCard } from '../state/setupCard'
import type { RunState } from '../state/runState'
import { type Parsed, useArtifactDoc } from '../state/useArtifactDoc'
import { FeedbackQuestion } from './FeedbackQuestion'
import { QuestionForm } from './QuestionForm'
import { SetupQuestion } from './SetupQuestion'

interface Props {
  run: RunState
  station: StationId
  questions: readonly Question[]
  enabled: boolean
  onSubmit: (answers: Record<string, string>) => Promise<boolean>
  onInvalid: (message: string) => void
}

const parseFeedbackDoc = (text: string): Parsed<ReturnType<typeof parseFeedback> & object> => {
  const v = parseFeedback(text)
  return v ? { ok: true, value: v } : { ok: false, reason: 'Geri besleme dosyası okunamadı.' }
}

/** Picks the face of a question: print-setup card, feedback cards, or the plain form (which tags decisions). */
export function DockQuestion(props: Props) {
  const { run, station, questions, enabled, onSubmit } = props
  const controller = useContext(ControllerContext)
  const only = questions.length === 1 ? questions[0]! : null
  const feedback = useArtifactDoc(
    controller && only && isFeedbackQuestion(only.id) ? controller : null,
    run.runId,
    only && isFeedbackQuestion(only.id) ? feedbackArtifact(run) : null,
    parseFeedbackDoc
  )
  if (controller && only && isSetupQuestion(only.id) && parseSetupCard(only.text)) {
    return (
      <SetupQuestion
        station={station}
        question={only}
        enabled={enabled}
        controller={controller}
        onAnswer={onSubmit}
      />
    )
  }
  if (only && isFeedbackQuestion(only.id) && feedback.status !== 'loading') {
    return (
      <FeedbackQuestion
        station={station}
        question={only}
        report={feedback.status === 'ready' ? feedback.value : null}
        enabled={enabled}
        onAnswer={onSubmit}
      />
    )
  }
  if (only && isFeedbackQuestion(only.id))
    return (
      <section className="dock-wait">
        <div className="skeleton" role="status" aria-label="Öneriler yükleniyor" />
      </section>
    )
  return (
    <QuestionForm
      station={station}
      questions={questions}
      enabled={enabled}
      onSubmit={onSubmit}
      onInvalid={props.onInvalid}
    />
  )
}

import { GUIDE_TEXT } from '../state/guideText'
import type { StepId } from '../state/guideText'

/** Empty main area ("Başlamak için"): the guide's next step and the button that opens it. */
export function GuideStartCard({ step, onOpen }: { step: StepId; onOpen: () => void }) {
  return (
    <section className="g-start" aria-labelledby="g-start-title" data-testid="guide-start">
      <h3 id="g-start-title">{GUIDE_TEXT.start.title}</h3>
      <p>{GUIDE_TEXT.start.next(GUIDE_TEXT.steps[step].title)}</p>
      <button type="button" className="btn btn-primary" data-testid="guide-start-open" onClick={onOpen}>
        {GUIDE_TEXT.start.openStep}
      </button>
    </section>
  )
}

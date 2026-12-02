import { useState } from 'react'
import { GUIDE_TEXT } from '../state/guideText'

const T = GUIDE_TEXT.ask

/** Step 3 body: a ready-made first request that goes into the AI panel's "Başlat" box with one click. */
export function GuideAskStep({ onUseExample }: { onUseExample: (text: string) => void }) {
  const [used, setUsed] = useState(false)
  return (
    <div className="g-ask" data-testid="guide-ask">
      <p>{T.intro}</p>
      <figure className="cn-block" data-testid="guide-prompt">
        <figcaption>
          <span>{T.promptLabel}</span>
          <button
            type="button"
            className="btn btn-sm btn-primary"
            data-testid="guide-use-example"
            onClick={() => {
              onUseExample(T.prompt)
              setUsed(true)
            }}
          >
            {T.useExample}
          </button>
        </figcaption>
        <pre className="cn-code mono" data-testid="guide-prompt-text">
          <code>{T.prompt}</code>
        </pre>
        <p className="help cn-copy-status" role="status" data-testid="guide-prompt-status">
          {used ? T.transferred : ''}
        </p>
      </figure>
      <h4 className="cn-sub">{T.tipsHeading}</h4>
      <ul className="cn-list">
        {T.tips.map((tip) => (
          <li key={tip}>{tip}</li>
        ))}
      </ul>
      <p className="help">{T.doneWhen}</p>
    </div>
  )
}

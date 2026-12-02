import { useEffect, useRef, useState } from 'react'
import { Icon } from './Icon'

const COPIED_MS = 2600

/** A block of text with a "Kopyala" button; the result is announced politely (status line below). */
export function CopyBlock({
  label,
  text,
  copyText,
  texts,
  testId
}: {
  label: string
  text: string
  copyText: (text: string) => Promise<boolean>
  texts: { copy: string; copied: string; copiedStatus: string; copyFailed: string }
  testId: string
}) {
  const [result, setResult] = useState<boolean | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])
  // New text is a different block: forget the "copied" mark.
  const [shownFor, setShownFor] = useState(text)
  if (shownFor !== text) {
    setShownFor(text)
    setResult(null)
  }
  const copy = async (): Promise<void> => {
    let ok = false
    try {
      ok = await copyText(text)
    } catch {
      ok = false
    }
    clearTimeout(timer.current)
    setResult(ok)
    timer.current = setTimeout(() => setResult(null), COPIED_MS)
  }
  return (
    <figure className="cn-block" data-testid={testId}>
      <figcaption>
        <span>{label}</span>
        <button
          type="button"
          className="btn btn-sm"
          data-testid={`${testId}-copy`}
          aria-label={`${result ? texts.copied : texts.copy}: ${label}`}
          onClick={() => void copy()}
        >
          {result ? <Icon name="passed" className="st-passed" /> : null}
          {result ? texts.copied : texts.copy}
        </button>
      </figcaption>
      <pre className="cn-code mono" data-testid={`${testId}-text`}>
        <code>{text}</code>
      </pre>
      <p className="help cn-copy-status" role="status" data-testid={`${testId}-status`}>
        {result === null ? '' : result ? texts.copiedStatus : texts.copyFailed}
      </p>
    </figure>
  )
}

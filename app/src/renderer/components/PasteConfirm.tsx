import { useEffect, useRef } from 'react'
import { AI_TEXT } from '../state/aiText'
import { countLines } from '../state/aiPaste'

const PREVIEW_LINES = 4
const PREVIEW_CHARS = 200

interface Props {
  /** The text waiting to be pasted, or null when nothing is asked. */
  text: string | null
  onAnswer: (ok: boolean) => void
}

/** "Çok satırlı metin yapıştırılsın mı?" The preview is a text node inside <pre>; nothing is interpreted. */
export function PasteConfirm({ text, onAnswer }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (text !== null && !d.open) d.showModal()
    if (text === null && d.open) d.close()
  }, [text])
  const preview = text
    ? text
        .split('\n')
        .slice(0, PREVIEW_LINES)
        .map((l) => (l.length > PREVIEW_CHARS ? `${l.slice(0, PREVIEW_CHARS)}…` : l))
        .join('\n')
    : ''
  return (
    <dialog
      ref={ref}
      aria-labelledby="pasteTitle"
      onClose={() => text !== null && onAnswer(false)}
      data-testid="paste-confirm"
    >
      <h2 id="pasteTitle">{AI_TEXT.pasteTitle}</h2>
      <p style={{ maxWidth: '62ch' }}>{AI_TEXT.pasteBody(text ? countLines(text) : 0)}</p>
      <h3>{AI_TEXT.pastePreview}</h3>
      <pre className="cn-code mono" data-testid="paste-preview">
        {preview}
      </pre>
      <div className="actions">
        <button
          type="button"
          className="btn btn-primary"
          data-testid="paste-confirm-yes"
          onClick={() => onAnswer(true)}
        >
          {AI_TEXT.pasteConfirm}
        </button>
        <button
          type="button"
          className="btn btn-quiet"
          data-testid="paste-confirm-no"
          onClick={() => onAnswer(false)}
        >
          {AI_TEXT.pasteCancel}
        </button>
      </div>
    </dialog>
  )
}

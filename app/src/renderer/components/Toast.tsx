import { useEffect, useRef } from 'react'
import type { Notice } from '../state/appState'

export function Toast({ notice, onDismiss }: { notice: Notice | null; onDismiss: () => void }) {
  // The timer belongs to the notice, not to the callback: the parent passes a new function on every render
  // (and renders on every health poll), which used to restart the countdown so a toast never went away.
  const dismiss = useRef(onDismiss)
  useEffect(() => {
    dismiss.current = onDismiss
  })
  useEffect(() => {
    if (!notice) return
    const t = setTimeout(() => dismiss.current(), notice.kind === 'error' ? 8000 : 3000)
    return () => clearTimeout(t)
  }, [notice])
  if (!notice) return null
  return (
    <div
      className="toast"
      role="status"
      data-testid="toast"
      data-kind={notice.kind}
      style={{ opacity: 1, pointerEvents: 'auto' }}
    >
      {notice.text}{' '}
      <button
        type="button"
        className="btn btn-quiet btn-sm"
        onClick={onDismiss}
        aria-label="Bildirimi kapat"
        style={{ color: 'inherit' }}
      >
        ×
      </button>
    </div>
  )
}

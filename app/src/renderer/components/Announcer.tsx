import { useState } from 'react'
import type { RunStatus } from '../api'
import { assertNever } from '../state/exhaustive'
import { STATION_NAMES, stationNumber, workKindText } from '../state/labels'
import type { Blocking } from '../state/selectors'
import { AGENT_TEXT } from '../state/agentText'

interface Props {
  status: RunStatus | null
  blocking: Blocking | null
  connectionLost: boolean
  /** Transient messages (toasts) that should also be spoken. */
  notice: string | null
}

function describe(status: RunStatus | null, blocking: Blocking | null, lost: boolean): string {
  if (lost) return 'Daemon bağlantısı koptu.'
  switch (status) {
    case 'halted': {
      if (!blocking) return 'Hat durdu.'
      const first = blocking.checks[0]
      if (first?.id === 'feedback.rerun')
        return 'Seçtiğin öneriler kaydedildi. Uygulanması için hattı yeniden çalıştırman gerekiyor.'
      const where = `İstasyon ${stationNumber(blocking.station)}, ${STATION_NAMES[blocking.station]}.`
      return `Hat durdu. ${where} ${first ? `${first.label} tutmadı.` : (blocking.error ?? '')}`.trim()
    }
    case 'waiting_user':
      return 'Hat senden yanıt bekliyor.'
    case 'completed':
      return 'Hat tamamlandı. Teslime hazır.'
    case 'cancelled':
      return 'Çalıştırma iptal edildi.'
    case 'waiting_agent':
    case 'running':
    case 'idle':
    case null:
      return ''
    default:
      assertNever(status)
      return ''
  }
}

/** Calm announcement for the AI wait: polite, never interrupts, not an error. */
export function describeAgentWait(status: RunStatus | null, blocking: Blocking | null): string {
  if (status !== 'waiting_agent') return ''
  const kinds = [...new Set((blocking?.work ?? []).map((w) => workKindText(w.kind)))]
  return AGENT_TEXT.waitingFor(kinds)
}

/** Hidden assertive live region: announces halts, questions, completion, link loss and errors. */
export function Announcer({ status, blocking, connectionLost, notice }: Props) {
  const [text, setText] = useState('')
  const [seen, setSeen] = useState({ message: '', notice: '' })
  const message = describe(status, blocking, connectionLost)
  // Adjust state while rendering (instead of in an effect): speak each new message once.
  if (message && message !== seen.message) {
    setSeen({ ...seen, message })
    setText(message)
  } else if (notice && notice !== seen.notice) {
    setSeen({ ...seen, notice })
    setText(notice)
  }
  // The calm "waiting for the AI" goes to its own polite region (it is neither an error nor a question).
  return (
    <>
      <div className="sr-only" aria-live="assertive" aria-atomic="true" role="log" data-testid="live-region">
        {text}
      </div>
      <div
        className="sr-only"
        aria-live="polite"
        aria-atomic="true"
        role="status"
        data-testid="live-region-polite"
      >
        {describeAgentWait(status, blocking)}
      </div>
    </>
  )
}

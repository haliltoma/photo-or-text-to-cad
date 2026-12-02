import { PRINT_TEXT as T } from '../state/printText'
import { Icon } from './Icon'

/** "Senin kararın": the mark of a question only the user may answer (icon + text, never colour alone). */
export function DecisionTag({ id }: { id?: string }) {
  return (
    <span className="decision-tag" data-testid="decision-tag" title={T.decision.help}>
      <Icon name="waiting" size={16} className="st-waiting" />
      <b>{T.decision.badge}</b>
      <span className="sr-only">{`. ${T.decision.help}`}</span>
      {id ? <span className="sr-only"> ({id})</span> : null}
    </span>
  )
}

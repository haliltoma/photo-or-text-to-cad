import { useState } from 'react'
import type { StationId } from '../api'
import { STATION_NAMES, stationNumber } from '../state/labels'
import { PRINT_TEXT as T } from '../state/printText'
import { Icon } from './Icon'

/**
 * After "Seçilenleri uygula" the line stops ON PURPOSE until the right station runs again. That is not a
 * fault: no alert, no red band. One button restarts from the station the suggestion belongs to.
 */
export function DockRerun({
  station,
  enabled,
  onRerun
}: {
  station: StationId
  enabled: boolean
  onRerun: (s: StationId) => Promise<boolean>
}) {
  const [sent, setSent] = useState(false)
  const name = STATION_NAMES[station]
  return (
    <section
      className="dock-wait dock-rerun"
      aria-labelledby="rrTitle"
      data-testid="dock-rerun"
      data-station={station}
    >
      <div className="dock-head">
        <Icon name="rerun" size={28} className="st-waiting" />
        <div className="ttl">
          <h2 id="rrTitle">{T.feedback.rerunHeading}</h2>
          <span className="where">{T.feedback.rerunWhat(`${stationNumber(station)}. ${name}`)}</span>
        </div>
      </div>
      <p className="qctx" data-testid="rerun-info">
        {T.feedback.rerunInfo[station] ?? ''}
      </p>
      <div className="actions">
        <button
          type="button"
          className="btn btn-primary"
          data-testid="feedback-rerun"
          disabled={!enabled || sent}
          onClick={() => {
            setSent(true)
            void onRerun(station).then((ok) => !ok && setSent(false))
          }}
        >
          <Icon name="rerun" />
          {T.feedback.rerunButton(name)}
        </button>
      </div>
    </section>
  )
}

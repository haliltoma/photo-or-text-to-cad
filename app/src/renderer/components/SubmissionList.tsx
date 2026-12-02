import type { StationId, WorkKind } from '../api'
import { formatBytes } from '../state/format'
import { workKindText } from '../state/labels'
import type { RunState, SubmissionView } from '../state/runState'
import { Icon } from './Icon'
import { AGENT_TEXT } from '../state/agentText'

function timeText(iso: string): string | null {
  const t = Date.parse(iso)
  return Number.isNaN(t) ? null : new Date(t).toLocaleTimeString('tr-TR')
}

/** Kind of a submission: from the event, else from the request it answers. */
function kindOf(run: RunState, station: StationId, s: SubmissionView): WorkKind {
  if (s.kind) return s.kind
  const attempts = run.detail?.stations.find((x) => x.id === station)?.attempts ?? []
  for (const a of attempts) {
    const hit = a.work.find((w) => w.id === s.workId)
    if (hit) return hit.kind
  }
  return 'other'
}

/**
 * What the AI handed in for a station: kind, time and size. The content is not shown yet (next phase);
 * every string here comes from the daemon and is rendered as a text node only.
 */
export function SubmissionList({ run, station }: { run: RunState; station: StationId }) {
  const items = run.submissions.filter((s) => s.station === station)
  if (items.length === 0) return null
  return (
    <section aria-labelledby="grp-submissions" data-testid="submissions">
      <h3 className="grp" id="grp-submissions">
        {AGENT_TEXT.submissions(items.length)}
      </h3>
      <ul className="checks submissions" style={{ listStyle: 'none' }}>
        {items.map((s) => {
          const time = timeText(s.at)
          return (
            <li key={s.seq} className="check submission" data-testid="submission">
              <Icon name="file" size={16} />
              <span className="sub-kind">{workKindText(kindOf(run, station, s))}</span>
              <span className="help">
                {time ? <time dateTime={s.at}>{time}</time> : '—'} ·{' '}
                {s.sizeBytes === null ? 'boyut bilinmiyor' : formatBytes(s.sizeBytes)}
              </span>
              {s.workId ? <span className="mono help sub-id">{s.workId}</span> : null}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

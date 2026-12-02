import type { CheckStatus, StationStatus } from '../api'
import { CHECK_STATUS_TEXT, STATION_STATUS_TEXT } from '../state/labels'
import { Icon, type IconName } from './Icon'

const STATION_ICON: Record<StationStatus, IconName> = {
  passed: 'passed',
  passed_waived: 'waived',
  failed: 'failed',
  waiting_user: 'waiting',
  waiting_agent: 'agent',
  running: 'running',
  skipped: 'skipped',
  pending: 'pending'
}

const CHECK_ICON: Record<CheckStatus, IconName> = {
  passed: 'passed',
  failed: 'failed',
  not_checked: 'unchecked'
}

/** Status is never shown by colour alone: every status has its own silhouette and a text label. */
export function StationIcon({ status, size }: { status: StationStatus; size?: 16 | 20 | 28 }) {
  return (
    <Icon
      name={STATION_ICON[status]}
      size={size}
      className={`st-${status}${status === 'running' ? ' spin' : ''}`}
    />
  )
}

export function CheckIcon({ status }: { status: CheckStatus }) {
  return <Icon name={CHECK_ICON[status]} className={`st-${status}`} />
}

/** Icon + text, the single source of status display for checks. */
export function CheckTag({ status, label }: { status: CheckStatus; label?: string }) {
  return (
    <span className={`tag tag-${status}`}>
      <CheckIcon status={status} />
      {label ?? CHECK_STATUS_TEXT[status]}
    </span>
  )
}

export function StationStatusText({ status }: { status: StationStatus }) {
  return <>{STATION_STATUS_TEXT[status]}</>
}

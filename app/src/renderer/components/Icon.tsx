import { ICON_SPRITE } from './iconSprite'

export type IconName =
  | 'passed'
  | 'waived'
  | 'failed'
  | 'waiting'
  | 'agent'
  | 'running'
  | 'unchecked'
  | 'skipped'
  | 'pending'
  | 'retry'
  | 'rerun'
  | 'accept'
  | 'bulb'
  | 'section'
  | 'dim'
  | 'overhang'
  | 'layers'
  | 'file'
  | 'gear'
  | 'chev'
  | 'stop'
  | 'upload'
  | 'folder'
  | 'info'
  | 'printer'
  | 'download'
  | 'src-user'
  | 'src-standard'
  | 'src-derived'
  | 'src-inferred'

/** Renders the shared symbol sprite once, at the top of the app. */
export function IconSprite() {
  return (
    <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden="true" focusable="false">
      <defs dangerouslySetInnerHTML={{ __html: ICON_SPRITE }} />
    </svg>
  )
}

export function Icon({ name, size, className }: { name: IconName; size?: 16 | 20 | 28; className?: string }) {
  const cls = ['ic', size === 16 ? 'ic-16' : size === 20 ? 'ic-20' : '', className ?? '']
    .filter(Boolean)
    .join(' ')
  return (
    <svg
      className={cls}
      style={size === 28 ? { width: 28, height: 28 } : undefined}
      aria-hidden="true"
      focusable="false"
    >
      <use href={`#i-${name}`} />
    </svg>
  )
}

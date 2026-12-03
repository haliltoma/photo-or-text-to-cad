import type { RunStatus } from '../api'
import { RUN_STATUS_TEXT } from '../state/labels'
import type { ThemePref } from '../state/theme'
import { AI_TEXT } from '../state/aiText'
import { GUIDE_TEXT } from '../state/guideText'
import { Icon, type IconName } from './Icon'

const PILL: Record<RunStatus, { icon: IconName | null; text: string; cls: string }> = {
  idle: { icon: null, text: 'Hat boşta', cls: '' },
  running: { icon: 'running', text: RUN_STATUS_TEXT.running, cls: 'running' },
  halted: { icon: 'failed', text: RUN_STATUS_TEXT.halted, cls: 'failed' },
  waiting_user: { icon: 'waiting', text: RUN_STATUS_TEXT.waiting_user, cls: 'waiting' },
  waiting_agent: { icon: 'agent', text: RUN_STATUS_TEXT.waiting_agent, cls: 'agent' },
  completed: { icon: 'passed', text: RUN_STATUS_TEXT.completed, cls: 'passed' },
  cancelled: { icon: 'skipped', text: RUN_STATUS_TEXT.cancelled, cls: 'skipped' }
}

const THEMES: { id: ThemePref; label: string }[] = [
  { id: 'light', label: 'Açık' },
  { id: 'dark', label: 'Koyu' },
  { id: 'system', label: 'Sistem' }
]

interface Props {
  projectName: string | null
  status: RunStatus | null
  theme: ThemePref
  onTheme: (t: ThemePref) => void
  onProjects: () => void
  onHelp: () => void
  guide: { done: number; total: number; open: boolean; onToggle: () => void }
  ai: { open: boolean; running: boolean; asking?: boolean; onToggle: () => void }
  /** The saved default printer as a short badge ("MK4S · PETG · 0,20"), or null. */
  printer?: { text: string; onOpen: () => void } | null
  /** A deliberate stop (the user chose suggestions to apply): the pill is calm, not red. */
  rerunNeeded?: boolean
}

export function Topbar({
  projectName,
  status,
  theme,
  onTheme,
  onProjects,
  onHelp,
  guide,
  ai,
  printer = null,
  rerunNeeded = false
}: Props) {
  const pill = rerunNeeded
    ? { icon: 'rerun' as IconName, text: 'Yeniden çalıştırma gerekiyor', cls: 'waiting' }
    : status
      ? PILL[status]
      : null
  return (
    <header className="topbar">
      <h1 className="brand">
        <svg className="ic-20" viewBox="0 0 20 20" aria-hidden="true">
          <path
            d="M3 2.5v15h14v-4.5h-9.5v-10.5z"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinejoin="round"
          />
          <circle cx="12.5" cy="15" r="1.2" fill="currentColor" />
        </svg>
        cadai-maker
      </h1>
      <button
        type="button"
        className="project"
        data-testid="project-button"
        aria-haspopup="dialog"
        onClick={onProjects}
        aria-label={`Proje: ${projectName ?? 'seçilmedi'}. Projeleri aç`}
      >
        <b>{projectName ?? 'Proje seç'}</b>
        <Icon name="chev" />
      </button>
      <span className="spacer" />
      {printer ? (
        <button
          type="button"
          className="printer-badge"
          data-testid="printer-badge"
          aria-label={`Varsayılan yazıcı: ${printer.text}. Ayarları aç`}
          title="Varsayılan yazıcı (Ayarlar)"
          onClick={printer.onOpen}
        >
          <Icon name="printer" size={16} />
          <span>{printer.text}</span>
        </button>
      ) : null}
      <span
        className="pill"
        data-testid="run-pill"
        role="status"
        style={
          pill && pill.cls
            ? ({
                '--pill-fg': `var(--status-${pill.cls})`,
                '--pill-bg': `var(--status-${pill.cls}-bg)`,
                '--pill-edge': `var(--status-${pill.cls}-edge)`
              } as React.CSSProperties)
            : undefined
        }
      >
        {pill?.icon ? <Icon name={pill.icon} className={pill.icon === 'running' ? 'spin' : ''} /> : null}
        {pill?.text ?? 'Çalıştırma yok'}
      </span>
      <button
        type="button"
        className="btn btn-sm guide-toggle"
        id="ai-toggle"
        data-testid="ai-toggle"
        aria-expanded={ai.open}
        aria-controls="ai-panel"
        title={AI_TEXT.topbarTitle}
        onClick={ai.onToggle}
      >
        <Icon name="agent" />
        <span>{AI_TEXT.topbarLabel}</span>
        {ai.running ? (
          <>
            <span className="ai-dot" aria-hidden="true" data-testid="ai-toggle-running" />
            <span className="sr-only">{AI_TEXT.topbarRunningSr}</span>
          </>
        ) : null}
        {ai.asking && !ai.open ? (
          <>
            <span className="ai-asking-mark" data-testid="ai-toggle-asking">
              {AI_TEXT.askingTopbar}
            </span>
            <span className="sr-only">{AI_TEXT.askingTopbarSr}</span>
          </>
        ) : null}
      </button>
      <button
        type="button"
        className="btn btn-sm guide-toggle"
        id="guide-toggle"
        data-testid="guide-toggle"
        aria-expanded={guide.open}
        aria-controls="guide"
        title={GUIDE_TEXT.topbarTitle}
        onClick={guide.onToggle}
      >
        <Icon name="bulb" />
        <span>{GUIDE_TEXT.topbarLabel}</span>
        {!guide.open && guide.done < guide.total ? (
          <>
            <span className="guide-badge" data-testid="guide-badge">
              {guide.done}/{guide.total}
            </span>
            <span className="sr-only">{GUIDE_TEXT.topbarProgressSr}</span>
          </>
        ) : null}
        {guide.done >= guide.total ? <span className="sr-only">{GUIDE_TEXT.topbarAllDone}</span> : null}
      </button>
      <div className="seg" role="radiogroup" aria-label="Tema" data-testid="theme">
        {THEMES.map((t) => (
          <label key={t.id}>
            <input
              type="radio"
              name="theme"
              value={t.id}
              checked={theme === t.id}
              onChange={() => onTheme(t.id)}
            />
            <span>{t.label}</span>
          </label>
        ))}
      </div>
      <button
        type="button"
        className="btn btn-icon btn-quiet"
        onClick={onHelp}
        aria-label="Klavye kısayolları"
        title="Kısayollar (?)"
      >
        <span aria-hidden="true">?</span>
      </button>
    </header>
  )
}

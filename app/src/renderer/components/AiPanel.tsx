import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { EMBEDDED_IDS, type EmbeddedId } from '../../shared/aiClients'
import { AI_LIMITS, type AiClientStatus, type AiSessionInfo } from '../../shared/aiSession'
import type { CadaiBridge } from '../../shared/bridge'
import type { AiActivity, AiResume } from '../../shared/aiNudge'
import type { AgentPresence } from '../state/agentPresence'
import { formatAgo, formatClock } from '../state/format'
import { useNow } from '../state/useNow'
import { AI_TEXT } from '../state/aiText'
import { PRINT_TEXT } from '../state/printText'
import type { AiApi } from '../state/useAiSession'
import { AiTerminal } from './AiTerminal'
import { Icon } from './Icon'
import { PasteConfirm } from './PasteConfirm'

export type AiPanelBridge = Pick<
  CadaiBridge,
  'aiWrite' | 'aiResize' | 'aiOpenLink' | 'copyText' | 'openSource'
>

export const AI_MIN_HEIGHT = 200
const GRIP_STEP = 24

/** What to focus when the panel opens: its title (keyboard user), the prompt box, or nothing. */
export type AiFocusTarget = 'title' | 'prompt' | null

interface Props {
  api: AiApi
  open: boolean
  height: number
  maxHeight: number
  onHeight: (h: number) => void
  onClose: () => void
  /** The client attached to the daemon (from /v1/clients). */
  agent: AgentPresence
  bridge: AiPanelBridge
  draft: string
  onDraft: (text: string) => void
  focus: { target: AiFocusTarget; seq: number }
  /** Leave the terminal (F6 / Ctrl+Shift+Esc): focus goes to the panel title. */
  onEscape: () => void
  /** A question only the user may answer is open: a small marker points at the decision area above. */
  decisionPending?: boolean
  /** The open, unfinished run (if any): a first message then continues it instead of starting a new run. */
  resume?: AiResume | null
  /** What the live session is doing, for the activity summary in the bar. */
  activity?: AiActivity | null
}

/**
 * "Yapay zekâ": a drawer under the main area (same family as the start guide). Before a session: a big
 * "Ne yapmak istiyorsun?" box. During one: status bar, the terminal and an optional quick-input line.
 */
export function AiPanel({
  api,
  open,
  height,
  maxHeight,
  onHeight,
  onClose,
  agent,
  bridge,
  draft,
  onDraft,
  focus,
  onEscape,
  decisionPending = false,
  resume = null,
  activity = null
}: Props) {
  const { session } = api
  const title = useRef<HTMLHeadingElement>(null)
  const prompt = useRef<HTMLTextAreaElement>(null)
  const [pasteAsk, setPasteAsk] = useState<{ text: string; resolve: (ok: boolean) => void } | null>(null)
  const [focusNowTerm, setAutoFocusTerm] = useState(false)

  // Focus requests (from the top bar, the guide, the dock). Never from a timer: the target is on screen
  // when the effect runs, because `open` and `seq` change in the same render.
  useEffect(() => {
    if (!open || focus.seq === 0) return
    if (focus.target === 'prompt') prompt.current?.focus()
    else if (focus.target === 'title') title.current?.focus()
  }, [open, focus.seq, focus.target])

  // Back to the start view on its own when the session was dismissed; refresh the program check on open.
  const { refresh } = api
  useEffect(() => {
    if (open) void refresh()
  }, [open, refresh])

  const confirmPaste = useCallback(
    (text: string) =>
      new Promise<boolean>((resolve) => {
        setPasteAsk({ text, resolve })
      }),
    []
  )
  const answerPaste = (ok: boolean): void => {
    pasteAsk?.resolve(ok)
    setPasteAsk(null)
  }

  const running = session?.state === 'running'

  return (
    <section
      className="ai"
      id="ai-panel"
      data-region="ai"
      data-testid="ai-panel"
      data-state={session ? session.state : 'none'}
      aria-labelledby="ai-title"
      tabIndex={-1}
      hidden={!open}
      style={{ height }}
    >
      <Grip height={height} maxHeight={maxHeight} onHeight={onHeight} />
      <header className="ai-head">
        <h2 id="ai-title" tabIndex={-1} ref={title}>
          {AI_TEXT.title}
        </h2>
        {session ? <SessionBar api={api} session={session} agent={agent} activity={activity} /> : null}
        <span className="spacer" />
        {decisionPending ? (
          <button
            type="button"
            className="ai-decision"
            data-testid="ai-decision"
            title={PRINT_TEXT.decision.markerHelp}
            onClick={() => document.getElementById('dock')?.focus()}
          >
            <Icon name="waiting" size={16} className="st-waiting" />
            <span>{PRINT_TEXT.decision.marker}</span>
          </button>
        ) : null}
        <button
          type="button"
          className="btn btn-sm"
          data-testid="ai-close"
          aria-label={AI_TEXT.closeLabel}
          onClick={onClose}
        >
          {AI_TEXT.close}
        </button>
      </header>
      {running && activity?.running ? (
        <AskingNotice activity={activity} clientName={session.clientName} />
      ) : null}
      <div className="ai-body">
        {session ? (
          <TerminalView
            api={api}
            session={session}
            bridge={bridge}
            focusNow={focusNowTerm}
            confirmPaste={confirmPaste}
            onEscape={onEscape}
          />
        ) : (
          <StartView
            api={api}
            bridge={bridge}
            draft={draft}
            onDraft={onDraft}
            promptRef={prompt}
            resume={resume}
            onStarted={() => setAutoFocusTerm(true)}
          />
        )}
      </div>
      <PasteConfirm text={pasteAsk?.text ?? null} onAnswer={answerPaste} />
      <p className="sr-only" role="status" data-testid="ai-live">
        {running ? AI_TEXT.running : ''}
      </p>
    </section>
  )
}

/* eslint-disable jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex --
   a focusable separator with aria-value* is the keyboard handle of a resizable pane (WAI-ARIA window splitter) */
/** Drag (pointer) or arrow keys (keyboard) to change the drawer's height. */
function Grip({
  height,
  maxHeight,
  onHeight
}: {
  height: number
  maxHeight: number
  onHeight: (h: number) => void
}) {
  const clamp = (h: number): number => Math.max(AI_MIN_HEIGHT, Math.min(maxHeight, Math.round(h)))
  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>): void => {
    e.preventDefault()
    const startY = e.clientY
    const startH = height
    const move = (ev: PointerEvent): void => onHeight(clamp(startH + (startY - ev.clientY)))
    const up = (): void => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }
  const onKeyDown = (e: React.KeyboardEvent): void => {
    const delta =
      e.key === 'ArrowUp'
        ? GRIP_STEP
        : e.key === 'ArrowDown'
          ? -GRIP_STEP
          : e.key === 'Home'
            ? -9999
            : e.key === 'End'
              ? 9999
              : 0
    if (delta === 0) return
    e.preventDefault()
    onHeight(clamp(height + delta))
  }
  return (
    <div
      className="ai-grip"
      role="separator"
      aria-orientation="horizontal"
      aria-label="Yapay zekâ panelinin yüksekliği"
      aria-valuemin={AI_MIN_HEIGHT}
      aria-valuemax={maxHeight}
      aria-valuenow={height}
      tabIndex={0}
      data-testid="ai-grip"
      onPointerDown={onPointerDown}
      onKeyDown={onKeyDown}
    />
  )
}

/* eslint-enable jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex */

/** A question waits for the user in the terminal (the app never answers it), and the "no questions asked" note. */
function AskingNotice({ activity, clientName }: { activity: AiActivity; clientName: string }) {
  if (activity.state !== 'dialog' && !activity.autoMode) return null
  return (
    <div className="ai-notices">
      {activity.state === 'dialog' ? (
        <div className="ai-asking" role="alert" data-testid="ai-asking">
          <Icon name="waiting" size={16} className="st-waiting" />
          <p>
            <b>{AI_TEXT.asking}</b> {AI_TEXT.askingHelp}
            {activity.dialog === 'trust' ? (
              <>
                {' '}
                <span data-testid="ai-asking-trust">{AI_TEXT.askingTrust(clientName)}</span>
              </>
            ) : null}
          </p>
        </div>
      ) : null}
      {activity.autoMode ? (
        <p className="ai-automode help" data-testid="ai-automode">
          {AI_TEXT.autoModeNote(clientName)}
        </p>
      ) : null}
    </div>
  )
}

function SessionBar({
  api,
  session,
  agent,
  activity
}: {
  api: AiApi
  session: AiSessionInfo
  agent: AgentPresence
  activity: AiActivity | null
}) {
  const running = session.state === 'running'
  const now = useNow()
  return (
    <div className="ai-bar" data-testid="ai-bar">
      {running ? (
        <>
          <span className="ai-chip ai-chip-run" data-testid="ai-running">
            <Icon name="running" className="spin" />
            {AI_TEXT.running}
          </span>
          <span className="ai-client">{AI_TEXT.sessionOf(session.clientName)}</span>
          <span className="ai-client tnum" data-testid="ai-activity">
            {AI_TEXT.activity(
              formatClock(now - session.startedAt),
              activity?.running && activity.quietMs !== null ? formatAgo(activity.quietMs) : null
            )}
          </span>
          <span
            className={`ai-chip ${agent.connected ? 'ai-chip-ok' : ''}`}
            data-testid="ai-connection"
            data-connected={agent.connected ? 'true' : 'false'}
          >
            <Icon
              name={agent.connected ? 'passed' : 'pending'}
              className={agent.connected ? 'st-passed' : 'st-pending'}
            />
            {agent.connected ? AI_TEXT.connected(agent.name) : AI_TEXT.connecting}
          </span>
        </>
      ) : (
        <span
          className={`ai-chip ${session.endReason === 'crash' ? 'ai-chip-bad' : ''}`}
          data-testid="ai-ended"
          role="status"
        >
          <Icon
            name={session.endReason === 'crash' ? 'failed' : 'skipped'}
            className={session.endReason === 'crash' ? 'st-failed' : 'st-skipped'}
          />
          {endedText(session)}
        </span>
      )}
      <span className="spacer" />
      {running ? (
        <button
          type="button"
          className="btn btn-sm"
          data-testid="ai-stop"
          disabled={api.busy}
          onClick={() => void api.stop()}
        >
          {api.busy ? AI_TEXT.stopping : AI_TEXT.stop}
        </button>
      ) : null}
      <button
        type="button"
        className="btn btn-sm"
        data-testid="ai-restart"
        disabled={api.busy}
        onClick={() => void api.restart()}
      >
        {AI_TEXT.restart}
      </button>
      {!running ? (
        <button type="button" className="btn btn-quiet btn-sm" data-testid="ai-dismiss" onClick={api.dismiss}>
          {AI_TEXT.startHeading}
        </button>
      ) : null}
    </div>
  )
}

function endedText(s: AiSessionInfo): string {
  switch (s.endReason) {
    case 'crash':
      return AI_TEXT.ended.crash(s.exitCode, s.signal)
    case 'user':
      return AI_TEXT.ended.user
    case 'app-quit':
      return AI_TEXT.ended.appQuit
    default:
      return AI_TEXT.ended.exit
  }
}

function TerminalView({
  api,
  session,
  bridge,
  focusNow,
  confirmPaste,
  onEscape
}: {
  api: AiApi
  session: AiSessionInfo
  bridge: AiPanelBridge
  focusNow: boolean
  confirmPaste: (text: string) => Promise<boolean>
  onEscape: () => void
}) {
  const running = session.state === 'running'
  const [quick, setQuick] = useState('')
  const quickId = useId()
  const send = (): void => {
    const text = quick.trim()
    if (!running || text === '') return
    setQuick('')
    // The text first, then Enter as its own write: a TUI treats text+Enter in one burst as a paste.
    void bridge.aiWrite(session.id, text.replace(/[\r\n]+/g, ' ')).then(() => {
      setTimeout(() => void bridge.aiWrite(session.id, '\r'), 80)
    })
  }
  return (
    <div className="ai-term-wrap">
      {session.warnings.length > 0 ? (
        <ul className="ai-warn" data-testid="ai-warnings" aria-label={AI_TEXT.warningsHeading}>
          {session.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      ) : null}
      <AiTerminal
        key={session.id}
        sessionId={session.id}
        live={running}
        buffer={api.buffer}
        bridge={bridge}
        focusNow={focusNow}
        confirmPaste={confirmPaste}
        onEscape={onEscape}
      />
      <div className="ai-foot">
        <form
          className="ai-quick"
          onSubmit={(e) => {
            e.preventDefault()
            send()
          }}
        >
          <label htmlFor={quickId} className="sr-only">
            {AI_TEXT.quickLabel}
          </label>
          <input
            id={quickId}
            className="field"
            data-testid="ai-quick"
            value={quick}
            maxLength={500}
            disabled={!running}
            onChange={(e) => setQuick(e.target.value)}
            placeholder={running ? AI_TEXT.quickPlaceholder : AI_TEXT.quickDisabled}
            autoComplete="off"
          />
          <button
            type="submit"
            className="btn btn-sm"
            data-testid="ai-quick-send"
            disabled={!running || quick.trim() === ''}
          >
            {AI_TEXT.quickSend}
          </button>
        </form>
        <p className="help ai-hint" data-testid="ai-escape-hint">
          {AI_TEXT.escapeHint}
        </p>
      </div>
      {!running ? <p className="help ai-ended-help">{AI_TEXT.endedHelp}</p> : null}
    </div>
  )
}

function StartView({
  api,
  bridge,
  draft,
  onDraft,
  promptRef,
  resume,
  onStarted
}: {
  api: AiApi
  bridge: AiPanelBridge
  draft: string
  onDraft: (text: string) => void
  promptRef: React.RefObject<HTMLTextAreaElement | null>
  resume: AiResume | null
  onStarted: () => void
}) {
  const clients = api.status?.clients ?? []
  const firstAvailable = clients.find((c) => c.available)?.id ?? EMBEDDED_IDS[0]
  const [picked, setPicked] = useState<EmbeddedId | null>(null)
  const client = picked ?? firstAvailable
  const current = clients.find((c) => c.id === client) ?? null
  const canStart = current?.available === true && !api.busy
  const promptId = useId()

  const go = async (withPrompt: boolean): Promise<void> => {
    if (!canStart) return
    const text = withPrompt ? draft.trim() : ''
    onStarted()
    // With a message and an open run: the message goes out with "continue this run" in front of it.
    const ok = await api.start(
      client,
      text === '' ? undefined : text,
      text !== '' && resume && client !== 'custom'
        ? {
            runId: resume.runId,
            projectId: resume.projectId,
            ...(resume.inputs ? { inputs: resume.inputs } : {})
          }
        : undefined
    )
    if (ok && withPrompt) onDraft('')
  }

  return (
    <div className="ai-start" data-testid="ai-start">
      <div className="ai-ask">
        <label htmlFor={promptId} className="ai-ask-label">
          {AI_TEXT.startHeading}
        </label>
        <textarea
          id={promptId}
          ref={promptRef}
          className="field ai-prompt"
          data-testid="ai-prompt"
          rows={3}
          maxLength={AI_LIMITS.initialPromptChars}
          value={draft}
          placeholder={AI_TEXT.promptPlaceholder}
          aria-describedby={`${promptId}-help`}
          onChange={(e) => onDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
              e.preventDefault()
              void go(true)
            }
          }}
        />
        <p className="help" id={`${promptId}-help`}>
          {AI_TEXT.promptHelp} {AI_TEXT.promptLimit(AI_LIMITS.initialPromptChars)}
        </p>
        <div className="ai-actions">
          <button
            type="button"
            className="btn btn-primary"
            data-testid="ai-start-btn"
            disabled={!canStart}
            onClick={() => void go(true)}
          >
            {api.busy ? AI_TEXT.starting : AI_TEXT.start}
          </button>
          <button
            type="button"
            className="btn btn-quiet btn-sm"
            data-testid="ai-terminal-only"
            disabled={!canStart}
            onClick={() => void go(false)}
          >
            {AI_TEXT.terminalOnly}
          </button>
        </div>
        {api.error ? (
          <p className="ai-error" role="alert" data-testid="ai-error">
            {api.error}
          </p>
        ) : null}
      </div>
      <ClientList api={api} bridge={bridge} value={client} onChange={setPicked} />
    </div>
  )
}

function ClientList({
  api,
  bridge,
  value,
  onChange
}: {
  api: AiApi
  bridge: AiPanelBridge
  value: EmbeddedId
  onChange: (id: EmbeddedId) => void
}) {
  const { status, statusError } = api
  if (!status) {
    return (
      <div className="ai-clients">
        {statusError ? (
          <p className="ai-error" data-testid="ai-status-error">
            {AI_TEXT.statusFailed}{' '}
            <button type="button" className="btn btn-sm" onClick={() => void api.refresh()}>
              {AI_TEXT.recheck}
            </button>
          </p>
        ) : (
          <div className="skeleton" role="status" aria-label={AI_TEXT.checking} />
        )}
      </div>
    )
  }
  const current = status.clients.find((c) => c.id === value)
  return (
    <fieldset className="ai-clients" data-testid="ai-clients">
      <legend>{AI_TEXT.clientLegend}</legend>
      {status.clients.map((c) => (
        <label
          key={c.id}
          className="ai-client-opt"
          data-testid={`ai-client-${c.id}`}
          data-available={c.available}
        >
          <input
            type="radio"
            name="ai-client"
            value={c.id}
            checked={value === c.id}
            onChange={() => onChange(c.id)}
          />
          <span className="ai-client-name">{c.name}</span>
          <span className="ai-client-state" data-testid={`ai-client-${c.id}-state`}>
            {c.id === 'custom'
              ? c.available
                ? AI_TEXT.statusFound(null)
                : AI_TEXT.customNone
              : c.available
                ? AI_TEXT.statusFound(c.detail)
                : AI_TEXT.statusMissing}
          </span>
        </label>
      ))}
      {current && current.id !== 'custom' && !current.available ? (
        <div className="ai-missing" data-testid="ai-missing">
          <p>
            <b>{AI_TEXT.notFound(current.name)}</b> <span className="help">{AI_TEXT.notFoundHelp}</span>
          </p>
          <div className="ai-actions">
            {current.installSourceId ? (
              <button
                type="button"
                className="btn btn-sm"
                data-testid="ai-install"
                onClick={() => void bridge.openSource(current.installSourceId!)}
              >
                {AI_TEXT.howToInstall}
              </button>
            ) : null}
            <button type="button" className="btn btn-sm" onClick={() => void api.refresh()}>
              {AI_TEXT.recheck}
            </button>
          </div>
        </div>
      ) : null}
      {current && current.warnings.length > 0 ? <Warnings client={current} /> : null}
      {value === 'custom' ? <CustomCommand api={api} current={current ?? null} /> : null}
      <details className="ai-others">
        <summary>{AI_TEXT.others}</summary>
        <p className="help">{AI_TEXT.othersHelp}</p>
      </details>
    </fieldset>
  )
}

function Warnings({ client }: { client: AiClientStatus }) {
  return (
    <ul className="ai-warn" data-testid="ai-client-warnings" aria-label={AI_TEXT.warningsHeading}>
      {client.warnings.map((w) => (
        <li key={w}>{w}</li>
      ))}
    </ul>
  )
}

function CustomCommand({ api, current }: { api: AiApi; current: AiClientStatus | null }) {
  const [line, setLine] = useState('')
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const id = useId()
  const save = async (): Promise<void> => {
    setBusy(true)
    setNote(null)
    try {
      const res = await api.saveCustom(line)
      setNote(res.ok ? AI_TEXT.customSavedToast : res.cancelled ? AI_TEXT.customCancelled : res.message)
      if (res.ok) setLine('')
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="ai-custom" data-testid="ai-custom">
      <p className="help">{AI_TEXT.customHelp}</p>
      {current?.detail ? (
        <p data-testid="ai-custom-saved" className="ai-custom-saved mono">
          {AI_TEXT.customSaved(current.detail)}
        </p>
      ) : null}
      <label htmlFor={id} className="fl">
        {AI_TEXT.customLabel}
      </label>
      <input
        id={id}
        className="field mono"
        data-testid="ai-custom-input"
        value={line}
        maxLength={AI_LIMITS.commandChars}
        onChange={(e) => setLine(e.target.value)}
        autoComplete="off"
        spellCheck={false}
      />
      <div className="ai-actions">
        <button
          type="button"
          className="btn btn-sm"
          data-testid="ai-custom-save"
          disabled={busy || line.trim() === ''}
          onClick={() => void save()}
        >
          {busy ? AI_TEXT.customSaving : AI_TEXT.customSave}
        </button>
      </div>
      {note ? (
        <p className="help" role="status" data-testid="ai-custom-note">
          {note}
        </p>
      ) : null}
    </div>
  )
}

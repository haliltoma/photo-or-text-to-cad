import { useCallback, useEffect, useId, useRef, useState } from 'react'
import type { CadaiBridge } from '../../shared/bridge'
import {
  ALT_MODEL_NOTE,
  CAPABILITY_NOTE,
  CLIENT_IDS,
  CLIENT_NAMES,
  type ClientId,
  type GuideBlock,
  type McpLaunch,
  SOURCES,
  UNVERIFIED_CLIENTS,
  buildGuide,
  isClientId
} from '../../shared/aiClients'
import type { AgentPresence } from '../state/agentPresence'
import { AGENT_TEXT, CONNECT_TEXT } from '../state/agentText'
import { formatAgo, formatDateTr } from '../state/format'
import { useNow } from '../state/useNow'
import { Icon } from './Icon'

export type ConnectionsBridge = Pick<CadaiBridge, 'getMcpLaunch' | 'openSource' | 'copyText'>

export type LaunchState = { status: 'loading' } | { status: 'ready'; launch: McpLaunch } | { status: 'error' }

/** Reads the machine-specific launch command from the main process (renderer never computes paths). */
export function useMcpLaunch(bridge: ConnectionsBridge): [LaunchState, () => void] {
  const [state, setState] = useState<LaunchState>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let cancelled = false
    bridge
      .getMcpLaunch()
      .then((launch) => !cancelled && setState({ status: 'ready', launch }))
      .catch(() => !cancelled && setState({ status: 'error' }))
    return () => {
      cancelled = true
    }
  }, [bridge, attempt])
  const retry = useCallback(() => {
    setState({ status: 'loading' })
    setAttempt((n) => n + 1)
  }, [])
  return [state, retry]
}

const COPIED_MS = 2600

/** Ayarlar > "Yapay zekâ bağlantıları": status, client picker, ready-to-copy blocks, honest model note. */
export function AgentConnections({
  presence,
  bridge
}: {
  presence: AgentPresence
  bridge: ConnectionsBridge
}) {
  const [launchState, retryLaunch] = useMcpLaunch(bridge)
  const [clientId, setClientId] = useState<ClientId>(CLIENT_IDS[0])

  return (
    <div className="cn" data-testid="agent-connections">
      <h2 className="cn-title" id="cn-title">
        {CONNECT_TEXT.title}
      </h2>
      <p className="help cn-intro">{CONNECT_TEXT.intro}</p>

      <ConnectionStatus presence={presence} />

      <ClientPicker legend={CONNECT_TEXT.pickerLegend} value={clientId} onChange={setClientId} />

      {launchState.status === 'loading' ? (
        <div className="skeleton" role="status" aria-label={CONNECT_TEXT.launchLoading} />
      ) : launchState.status === 'error' ? (
        <div className="cn-error" data-testid="launch-error">
          <p>{CONNECT_TEXT.launchFailed}</p>
          <button type="button" className="btn btn-sm" onClick={retryLaunch}>
            {CONNECT_TEXT.retry}
          </button>
        </div>
      ) : (
        <ClientGuideView clientId={clientId} launch={launchState.launch} bridge={bridge} />
      )}

      <AltModelNote bridge={bridge} />
      <CapabilityNote />

      <section className="cn-sec" aria-labelledby="cn-unverified">
        <h3 id="cn-unverified">{CONNECT_TEXT.unverifiedHeading}</h3>
        <ul className="cn-list help">
          {UNVERIFIED_CLIENTS.map((c) => (
            <li key={c.name}>
              <b>{c.name}.</b> {c.reason}
            </li>
          ))}
        </ul>
        <p className="help">{CONNECT_TEXT.readOnly}</p>
      </section>
    </div>
  )
}

/** The client chooser (radio chips). Shared by Ayarlar and the start guide; `testScope` keeps test ids apart. */
export function ClientPicker({
  legend,
  value,
  onChange,
  testScope = ''
}: {
  legend: string
  value: ClientId
  onChange: (id: ClientId) => void
  testScope?: string
}) {
  const groupName = useId()
  return (
    <fieldset className="cn-picker" data-testid={`${testScope}client-picker`}>
      <legend>{legend}</legend>
      <div className="cn-chips">
        {CLIENT_IDS.map((id) => (
          <label key={id} className="cn-chip">
            <input
              type="radio"
              name={groupName}
              value={id}
              checked={value === id}
              data-testid={`${testScope}client-${id}`}
              onChange={(e) => isClientId(e.target.value) && onChange(e.target.value)}
            />
            <span>{CLIENT_NAMES[id]}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

function ConnectionStatus({ presence }: { presence: AgentPresence }) {
  const now = useNow()
  const seen = presence.lastSeenAt ? formatAgo(now - Date.parse(presence.lastSeenAt)) : null
  const title = presence.connected ? AGENT_TEXT.badge(presence.name) : CONNECT_TEXT.statusNone
  return (
    <section
      className="cn-status"
      data-testid="agent-status"
      data-state={presence.connected ? 'connected' : 'absent'}
      aria-label="Bağlantı durumu"
    >
      {/* Only the headline is live: the age below ticks every second and must not be announced. */}
      <p className="cn-status-title" role="status" data-testid="agent-status-title">
        <Icon
          name={presence.connected ? 'passed' : 'pending'}
          className={presence.connected ? 'st-passed' : 'st-pending'}
        />
        {title}
      </p>
      <p className="help" data-testid="agent-status-detail">
        {presence.connected
          ? seen
            ? CONNECT_TEXT.lastSeenConnected(seen)
            : ''
          : seen
            ? CONNECT_TEXT.lastSeen(seen)
            : CONNECT_TEXT.neverSeen}
      </p>
      {presence.connected ? null : (
        <div className="cn-waiting" data-testid="agent-waiting">
          <p className="cn-waiting-title">
            <Icon name="running" className="st-running spin" />
            {CONNECT_TEXT.waiting}
          </p>
          <p className="help">{CONNECT_TEXT.waitingHelp}</p>
        </div>
      )}
    </section>
  )
}

function ClientGuideView({
  clientId,
  launch,
  bridge
}: {
  clientId: ClientId
  launch: McpLaunch
  bridge: ConnectionsBridge
}) {
  const guide = buildGuide(clientId, launch)
  const [copied, setCopied] = useState<{ blockId: string; ok: boolean } | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])
  // Another client's blocks are different text: forget the "copied" mark.
  const [shownFor, setShownFor] = useState(clientId)
  if (shownFor !== clientId) {
    setShownFor(clientId)
    setCopied(null)
  }

  const copy = async (block: GuideBlock): Promise<void> => {
    let ok = false
    try {
      ok = await bridge.copyText(block.text)
    } catch {
      ok = false
    }
    clearTimeout(timer.current)
    setCopied({ blockId: block.id, ok })
    timer.current = setTimeout(() => setCopied(null), COPIED_MS)
  }

  const copiedBlock = copied ? guide.blocks.find((b) => b.id === copied.blockId) : undefined
  return (
    <section className="cn-guide" aria-labelledby="cn-guide-title" data-testid="client-guide">
      <h3 id="cn-guide-title" data-testid="client-name">
        {guide.name}
      </h3>
      <p className="help">{guide.summary}</p>

      <h4 className="cn-sub">{CONNECT_TEXT.stepsHeading}</h4>
      <ol className="cn-steps" data-testid="client-steps">
        {guide.steps.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>

      {guide.blocks.map((block) => {
        const isCopied = copied?.blockId === block.id && copied.ok
        return (
          <figure className="cn-block" key={block.id} data-testid={`block-${block.id}`}>
            <figcaption>
              <span>{block.label}</span>
              <button
                type="button"
                className="btn btn-sm"
                data-testid={`copy-${block.id}`}
                aria-label={`${isCopied ? CONNECT_TEXT.copied : CONNECT_TEXT.copy}: ${block.label}`}
                onClick={() => void copy(block)}
              >
                {isCopied ? <Icon name="passed" className="st-passed" /> : null}
                {isCopied ? CONNECT_TEXT.copied : CONNECT_TEXT.copy}
              </button>
            </figcaption>
            <pre className="cn-code mono" data-testid={`code-${block.id}`}>
              <code>{block.text}</code>
            </pre>
          </figure>
        )
      })}
      <p className="help cn-copy-status" role="status" data-testid="copy-status">
        {copied
          ? copied.ok
            ? CONNECT_TEXT.copiedStatus(copiedBlock?.label ?? '')
            : CONNECT_TEXT.copyFailed
          : ''}
      </p>

      <p className="cn-same-core" data-testid="same-core">
        {CONNECT_TEXT.sameCore}
      </p>
      <p className="help mono cn-datadir" data-testid="data-dir">
        {CONNECT_TEXT.dataDir(launch.dataDir)}
      </p>
      {launch.coreFound ? null : (
        <p className="cn-warn" role="alert" data-testid="core-missing">
          {CONNECT_TEXT.coreMissing(launch.coreDir)}
        </p>
      )}

      {guide.notes.length > 0 ? (
        <>
          <h4 className="cn-sub">{CONNECT_TEXT.notesHeading}</h4>
          <ul className="cn-list help" data-testid="client-notes">
            {guide.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </>
      ) : null}

      <SourceLink sourceId={clientId} bridge={bridge} />
    </section>
  )
}

function SourceLink({
  sourceId,
  bridge,
  testId = `source-${sourceId}`
}: {
  sourceId: string
  bridge: ConnectionsBridge
  testId?: string
}) {
  const source = SOURCES[sourceId]
  if (!source) return null
  const visible = CONNECT_TEXT.source(new URL(source.url).host, formatDateTr(source.checkedAt))
  return (
    <button
      type="button"
      className="btn btn-quiet btn-sm cn-source"
      data-testid={testId}
      aria-label={CONNECT_TEXT.sourceLabel(visible, source.title)}
      onClick={() => void bridge.openSource(sourceId).catch(() => {})}
    >
      {visible}
    </button>
  )
}

function AltModelNote({ bridge }: { bridge: ConnectionsBridge }) {
  return (
    <section className="cn-sec" aria-labelledby="cn-alt" data-testid="alt-model-note">
      <h3 id="cn-alt">{ALT_MODEL_NOTE.title}</h3>
      <p>{ALT_MODEL_NOTE.text}</p>
      {ALT_MODEL_NOTE.sourceIds.map((id) => (
        <SourceLink key={id} sourceId={id} bridge={bridge} testId={`alt-source-${id}`} />
      ))}
    </section>
  )
}

function CapabilityNote() {
  return (
    <section className="cn-sec" aria-labelledby="cn-cap" data-testid="capability-note">
      <h3 id="cn-cap">{CAPABILITY_NOTE.title}</h3>
      <ul className="cn-list">
        {CAPABILITY_NOTE.items.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
      <p data-testid="capability-vision">{CAPABILITY_NOTE.vision}</p>
      <p className="help" data-testid="capability-measured">
        {CAPABILITY_NOTE.measured}
      </p>
    </section>
  )
}

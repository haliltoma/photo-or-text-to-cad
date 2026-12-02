import { useCallback, useEffect, useRef, useState } from 'react'
import type { EmbeddedId } from '../../shared/aiClients'
import type { AiResume } from '../../shared/aiNudge'
import type { AiSaveCommandResult, AiSessionInfo, AiStatus } from '../../shared/aiSession'
import type { CadaiBridge } from '../../shared/bridge'
import { AiOutputBuffer } from './aiOutput'
import { AI_TEXT } from './aiText'

export type AiBridge = Pick<
  CadaiBridge,
  | 'aiStatus'
  | 'aiStart'
  | 'aiActivity'
  | 'aiNudge'
  | 'aiGetSettings'
  | 'aiSetSettings'
  | 'aiWrite'
  | 'aiResize'
  | 'aiStop'
  | 'onAiData'
  | 'onAiExit'
  | 'aiSaveCustomCommand'
  | 'aiOpenLink'
>

export interface AiApi {
  /** Null until the first answer of the main process. */
  status: AiStatus | null
  statusError: boolean
  session: AiSessionInfo | null
  /** A start / stop / restart is in flight. */
  busy: boolean
  /** Message of the last failed start (Turkish, from the main process). */
  error: string | null
  buffer: AiOutputBuffer
  refresh: () => Promise<void>
  start: (client: EmbeddedId, initialPrompt?: string, resume?: AiResume) => Promise<boolean>
  stop: () => Promise<void>
  restart: () => Promise<void>
  /** Forget an ended session (back to the start view). */
  dismiss: () => void
  saveCustom: (line: string) => Promise<AiSaveCommandResult>
}

/** The AI terminal's state in the renderer: status of the clients, the one session, its output buffer. */
export function useAiSession(bridge: AiBridge): AiApi {
  const bufferRef = useRef<AiOutputBuffer | null>(null)
  bufferRef.current ??= new AiOutputBuffer()
  const buffer = bufferRef.current
  const [status, setStatus] = useState<AiStatus | null>(null)
  const [statusError, setStatusError] = useState(false)
  const [session, setSession] = useState<AiSessionInfo | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const sessionRef = useRef<AiSessionInfo | null>(null)
  sessionRef.current = session

  const adopt = useCallback(
    (next: AiSessionInfo | null) => {
      if (next) buffer.reset(next.id, next.replay, next.replayEnd)
      else buffer.clear()
      setSession(next)
    },
    [buffer]
  )

  const refresh = useCallback(async () => {
    try {
      const st = await bridge.aiStatus()
      setStatus(st)
      setStatusError(false)
      // Re-sync only when the main process knows a session this view does not (page reload).
      if (st.session && st.session.id !== sessionRef.current?.id) adopt(st.session)
    } catch {
      setStatusError(true)
    }
  }, [bridge, adopt])

  useEffect(() => {
    // Subscribe BEFORE asking, so output that arrives meanwhile is kept (the buffer sorts it out by offsets).
    const offData = bridge.onAiData((e) => buffer.push(e))
    const offExit = bridge.onAiExit((e) =>
      setSession((s) =>
        s && s.id === e.sessionId
          ? { ...s, state: 'ended', exitCode: e.exitCode, signal: e.signal, endReason: e.reason }
          : s
      )
    )
    void refresh()
    return () => {
      offData()
      offExit()
    }
  }, [bridge, buffer, refresh])

  const start = useCallback(
    async (client: EmbeddedId, initialPrompt?: string, resume?: AiResume): Promise<boolean> => {
      setBusy(true)
      setError(null)
      try {
        const res = await bridge.aiStart({
          client,
          ...(initialPrompt ? { initialPrompt } : {}),
          ...(resume ? { resume } : {})
        })
        if (res.ok) {
          adopt(res.session)
          return true
        }
        setError(res.message)
        return false
      } catch {
        setError(AI_TEXT.statusFailed)
        return false
      } finally {
        setBusy(false)
      }
    },
    [bridge, adopt]
  )

  const stop = useCallback(async () => {
    const s = sessionRef.current
    if (!s || s.state !== 'running') return
    setBusy(true)
    try {
      await bridge.aiStop(s.id)
    } finally {
      setBusy(false)
    }
  }, [bridge])

  const restart = useCallback(async () => {
    const s = sessionRef.current
    if (!s) return
    const client = s.client
    if (s.state === 'running') await stop()
    await start(client)
  }, [stop, start])

  const dismiss = useCallback(() => {
    if (sessionRef.current?.state === 'ended') adopt(null)
    setError(null)
  }, [adopt])

  const saveCustom = useCallback(
    async (line: string): Promise<AiSaveCommandResult> => {
      const res = await bridge.aiSaveCustomCommand(line)
      if (res.ok) await refresh()
      return res
    },
    [bridge, refresh]
  )

  return {
    status,
    statusError,
    session,
    busy,
    error,
    buffer,
    refresh,
    start,
    stop,
    restart,
    dismiss,
    saveCustom
  }
}

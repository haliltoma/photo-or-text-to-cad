import { useCallback, useEffect, useRef, useState } from 'react'
import type { AiActivity } from '../../shared/aiNudge'
import type { CadaiBridge } from '../../shared/bridge'
import {
  type AgentHealth,
  EMPTY_MEMORY,
  type NudgeMemory,
  agentHealth,
  handoffKey,
  memoryFor,
  openHandoff,
  planNudge
} from './nudgePlanner'
import type { RunState } from './runState'

export type ResumeBridge = Pick<CadaiBridge, 'aiActivity' | 'aiNudge'>

/** What the screens need to say honestly what the AI is doing. */
export interface ResumeView {
  health: AgentHealth
  /** Milliseconds since the AI last wrote to its terminal; null without a session. */
  quietMs: number | null
  /** Nudges the app has sent for the current handoff. */
  sent: number
  /** The user pressed "Devam ettir". */
  nudgeNow: () => void
  /** A manual nudge is in flight. */
  pending: boolean
  activity: AiActivity | null
}

const POLL_MS = 1000

/**
 * Watches the AI session while the line is waiting for it and types the "your turn" line when the planner says
 * so. The decision is `planNudge` (pure); this hook polls the main process for the session's activity, keeps the
 * count of nudges per handoff and sends nothing but a run id: the line itself is built in the main process.
 */
export function useAutoResume(
  bridge: ResumeBridge,
  run: RunState | null,
  /** Poll while a session may be live or the line waits for the AI. */
  active: boolean,
  now: () => number = Date.now
): ResumeView {
  const [activity, setActivity] = useState<AiActivity | null>(null)
  const [exhausted, setExhausted] = useState(false)
  const [sent, setSent] = useState(0)
  const [pending, setPending] = useState(false)
  const [tick, setTick] = useState(0)
  // Counts the readings: two identical answers are still two moments in which the decision must be made again.
  const [reading, setReading] = useState(0)
  const memory = useRef<NudgeMemory>(EMPTY_MEMORY)
  const inFlight = useRef(false)
  const runRef = useRef(run)
  runRef.current = run

  const handoff = openHandoff(run)
  const waiting = handoff !== null

  // Poll the main process; the answer carries the session's activity with ages from its own clock.
  useEffect(() => {
    if (!active && !waiting) {
      setActivity(null)
      return
    }
    let cancelled = false
    const poll = async (): Promise<void> => {
      try {
        const a = await bridge.aiActivity()
        if (!cancelled) {
          setActivity(a)
          setReading((n) => n + 1)
        }
      } catch {
        if (!cancelled) setActivity(null)
      }
    }
    void poll()
    const t = setInterval(() => void poll(), POLL_MS)
    return () => {
      cancelled = true
      clearInterval(t)
    }
  }, [bridge, active, waiting])

  // Decide on every fresh activity reading (and when the run changes).
  useEffect(() => {
    const current = runRef.current
    const plan = planNudge({ now: now(), run: current, activity, memory: memory.current })
    const h = openHandoff(current)
    const key = current && h ? handoffKey(current.runId, h) : null
    memory.current = memoryFor(memory.current, key)
    setSent((n) => (n === memory.current.sent ? n : memory.current.sent))
    setExhausted((e) => (e === (plan.action === 'exhausted') ? e : plan.action === 'exhausted'))
    if (plan.action !== 'nudge' || !current || inFlight.current) return
    inFlight.current = true
    const sentFor = key
    void bridge
      .aiNudge({ runId: current.runId, manual: false })
      .then((res) => {
        if (res.ok && memory.current.key === sentFor) {
          memory.current = { key: sentFor, sent: memory.current.sent + 1, lastSentAt: now() }
          setSent(memory.current.sent)
        }
      })
      .catch(() => {})
      .finally(() => {
        inFlight.current = false
        setTick((n) => n + 1)
      })
  }, [activity, reading, run?.handoff?.seq, run?.status, bridge])

  const nudgeNow = useCallback(() => {
    const current = runRef.current
    if (!current || pending) return
    const h = openHandoff(current)
    setPending(true)
    void bridge
      .aiNudge({ runId: current.runId, manual: true })
      .then((res) => {
        if (res.ok) {
          // A manual nudge starts the count again: the automatic ones follow, with their gaps.
          memory.current = { key: h ? handoffKey(current.runId, h) : null, sent: 1, lastSentAt: now() }
          setSent(1)
          setExhausted(false)
        }
      })
      .catch(() => {})
      .finally(() => setPending(false))
  }, [bridge, pending, now])

  void tick
  const waitedMs = waiting && handoff ? Math.max(0, now() - Date.parse(handoff.at)) : 0
  return {
    health: agentHealth({ activity, run, memory: memory.current, waitedMs, exhausted }),
    quietMs: activity?.running ? activity.quietMs : null,
    sent,
    nudgeNow,
    pending,
    activity
  }
}

import { ApiError, errorFromResponse, networkError } from './errors'
import { SseParser } from './sse'
import type { Event as RunEvent } from './types'

export type StreamStatus = 'connecting' | 'open' | 'reconnecting' | 'closed'

export interface BackoffOptions {
  initialMs: number
  maxMs: number
  factor: number
}

export const DEFAULT_BACKOFF: BackoffOptions = { initialMs: 250, maxMs: 5_000, factor: 2 }

/** Delay before reconnect attempt number `attempt` (0-based): exponential, capped. */
export function backoffDelay(attempt: number, opts: BackoffOptions = DEFAULT_BACKOFF): number {
  return Math.min(opts.maxMs, opts.initialMs * opts.factor ** attempt)
}

export interface StreamOptions {
  baseUrl: string
  token: string
  runId: string
  /** Highest `seq` already applied; the stream resumes after it (Last-Event-ID). */
  afterSeq?: number
  fetch?: typeof fetch
  onEvent: (event: RunEvent) => void
  onStatus?: (status: StreamStatus) => void
  /** A non-retryable failure (401/403/404): the stream stops for good. */
  onFatal?: (error: ApiError) => void
  backoff?: BackoffOptions
  /** Abort a connection that delivered nothing (not even a ping) for this long. Daemon pings every 15 s. */
  idleTimeoutMs?: number
  sleep?: (ms: number, signal: AbortSignal) => Promise<void>
}

export interface RunStream {
  close(): void
}

const FATAL_STATUS = new Set([401, 403, 404])

const defaultSleep = (ms: number, signal: AbortSignal): Promise<void> =>
  new Promise((resolve) => {
    const timer = setTimeout(resolve, ms)
    signal.addEventListener(
      'abort',
      () => {
        clearTimeout(timer)
        resolve()
      },
      { once: true }
    )
  })

class GapError extends Error {}

function parseEvent(data: string): RunEvent | null {
  try {
    const value = JSON.parse(data) as Partial<RunEvent>
    if (typeof value.seq === 'number' && typeof value.run_id === 'string' && typeof value.type === 'string') {
      return value as RunEvent
    }
  } catch {
    /* malformed: skipped */
  }
  return null
}

/**
 * Reads `GET /v1/runs/{rid}/events` with fetch + ReadableStream (EventSource cannot send
 * the Authorization header). Reconnects with exponential backoff and `Last-Event-ID`;
 * events are delivered once, in order: duplicates (`seq <= last`) are dropped and a gap
 * forces a reconnect from the last delivered `seq`.
 */
export function streamRunEvents(options: StreamOptions): RunStream {
  const doFetch = options.fetch ?? ((...a: Parameters<typeof fetch>) => fetch(...a))
  const sleep = options.sleep ?? defaultSleep
  const backoff = options.backoff ?? DEFAULT_BACKOFF
  const idleMs = options.idleTimeoutMs ?? 45_000
  const lifetime = new AbortController()
  const base = options.baseUrl.replace(/\/+$/, '')
  let lastSeq = options.afterSeq ?? 0
  let closed = false
  let fatal = false

  const status = (s: StreamStatus): void => {
    if (!closed || s === 'closed') options.onStatus?.(s)
  }

  async function connectOnce(first: boolean): Promise<boolean> {
    status(first ? 'connecting' : 'reconnecting')
    const connection = new AbortController()
    const abortAll = (): void => connection.abort()
    lifetime.signal.addEventListener('abort', abortAll, { once: true })
    let idle: ReturnType<typeof setTimeout> | undefined
    const armIdle = (): void => {
      clearTimeout(idle)
      idle = setTimeout(() => connection.abort(), idleMs)
    }
    try {
      const headers: Record<string, string> = {
        Authorization: `Bearer ${options.token}`,
        Accept: 'text/event-stream'
      }
      if (lastSeq > 0) headers['Last-Event-ID'] = String(lastSeq)
      armIdle()
      const res = await doFetch(`${base}/v1/runs/${encodeURIComponent(options.runId)}/events`, {
        headers,
        signal: connection.signal
      })
      if (!res.ok) {
        const err = await errorFromResponse(res)
        if (FATAL_STATUS.has(res.status)) {
          fatal = true
          options.onFatal?.(err)
          return false
        }
        throw err
      }
      if (!res.body) throw networkError(new Error('empty body'))
      status('open')
      const reader = res.body.getReader()
      // An abort (close, idle timeout) must end a pending read even if the body ignores the signal.
      connection.signal.addEventListener('abort', () => void reader.cancel().catch(() => {}), { once: true })
      const decoder = new TextDecoder()
      const parser = new SseParser()
      let gotBytes = false
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        armIdle()
        gotBytes = true
        for (const message of parser.feed(decoder.decode(value, { stream: true }))) {
          const event = parseEvent(message.data)
          if (!event) continue
          if (event.seq <= lastSeq) continue // duplicate
          if (event.seq > lastSeq + 1) throw new GapError(`gap after ${lastSeq}: got ${event.seq}`)
          lastSeq = event.seq
          options.onEvent(event)
        }
      }
      return gotBytes
    } catch (err) {
      // Gap, abort (idle timeout), network or 5xx error: all end in a reconnect from lastSeq.
      void err
      return false
    } finally {
      clearTimeout(idle)
      lifetime.signal.removeEventListener('abort', abortAll)
    }
  }

  void (async () => {
    let attempt = 0
    let first = true
    while (!closed && !fatal) {
      const healthy = await connectOnce(first)
      first = false
      if (closed || fatal) break
      attempt = healthy ? 0 : attempt
      status('reconnecting')
      await sleep(backoffDelay(attempt, backoff), lifetime.signal)
      attempt += 1
    }
    status('closed')
  })()

  return {
    close() {
      if (closed) return
      closed = true
      lifetime.abort()
    }
  }
}

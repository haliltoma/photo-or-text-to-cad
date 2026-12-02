import { describe, expect, it } from 'vitest'
import {
  SseParser,
  backoffDelay,
  streamRunEvents,
  type Event as RunEvent,
  type StreamStatus
} from '../../src/renderer/api'

describe('SseParser', () => {
  it('parses id, event and data', () => {
    const msgs = new SseParser().feed('id: 3\nevent: run_status\ndata: {"a":1}\n\n')
    expect(msgs).toEqual([{ id: '3', event: 'run_status', data: '{"a":1}' }])
  })

  it('handles data split at every possible byte boundary', () => {
    const text = ': ping\n\nid: 1\nevent: x\ndata: one\ndata: two\n\nid: 2\ndata: z\n\n'
    for (let i = 1; i < text.length; i++) {
      const p = new SseParser()
      const out = [...p.feed(text.slice(0, i)), ...p.feed(text.slice(i))]
      expect(out, `split at ${i}`).toEqual([
        { id: '1', event: 'x', data: 'one\ntwo' },
        { id: '2', event: 'message', data: 'z' }
      ])
    }
  })

  it('accepts CRLF and lone CR line ends, even when CR and LF arrive in different chunks', () => {
    const p = new SseParser()
    expect([...p.feed('id: 1\r\ndata: a\r'), ...p.feed('\n\r'), ...p.feed('\n')]).toEqual([
      { id: '1', event: 'message', data: 'a' }
    ])
    expect(new SseParser().feed('data: b\r\r')).toEqual([{ id: null, event: 'message', data: 'b' }])
  })

  it('skips comments and a BOM, keeps an id across messages, and ignores empty events', () => {
    const p = new SseParser()
    expect(p.feed('﻿: hello\n\n\n')).toEqual([])
    expect(p.feed('id: 9\ndata: x\n\ndata: y\n\n')).toEqual([
      { id: '9', event: 'message', data: 'x' },
      { id: '9', event: 'message', data: 'y' }
    ])
  })

  it('strips one leading space only, and supports fields without a colon', () => {
    expect(new SseParser().feed('data:  two\n\n')[0]!.data).toBe(' two')
    expect(new SseParser().feed('data\n\n')[0]!.data).toBe('')
  })
})

// ---------------------------------------------------------------- stream

const enc = new TextEncoder()
const event = (seq: number): RunEvent => ({
  seq,
  run_id: 'r1',
  type: 'run_status',
  at: '2026-01-01T00:00:00Z',
  station: null,
  attempt: null,
  payload: { n: seq }
})
const frame = (seq: number): string =>
  `id: ${seq}\nevent: run_status\ndata: ${JSON.stringify(event(seq))}\n\n`

/** A response whose body delivers `chunks`, then ends (or stays open when `hold`). */
function sseResponse(chunks: string[], hold = false): Response {
  let i = 0
  const body = new ReadableStream<Uint8Array>({
    pull(controller) {
      if (i < chunks.length) controller.enqueue(enc.encode(chunks[i++]))
      else if (!hold) controller.close()
      else return new Promise<void>(() => {})
    }
  })
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

type Step = Response | Error
function harness(steps: Step[], opts: { afterSeq?: number; idleTimeoutMs?: number } = {}) {
  const requests: { lastEventId: string | null }[] = []
  const delays: number[] = []
  const events: number[] = []
  const statuses: StreamStatus[] = []
  const fatal: unknown[] = []
  let done!: () => void
  const finished = new Promise<void>((r) => (done = r))
  const fetchFn = (async (_url: RequestInfo | URL, init?: RequestInit) => {
    requests.push({ lastEventId: new Headers(init?.headers).get('Last-Event-ID') })
    const step = steps.shift()
    if (!step) {
      done()
      return new Promise<Response>(() => {}) // park: the test is over
    }
    if (step instanceof Error) throw step
    return step
  }) as typeof fetch
  const stream = streamRunEvents({
    baseUrl: 'http://127.0.0.1:1',
    token: 't',
    runId: 'r1',
    fetch: fetchFn,
    sleep: async (ms) => {
      delays.push(ms)
    },
    onEvent: (e) => events.push(e.seq),
    onStatus: (s) => statuses.push(s),
    onFatal: (e) => fatal.push(e),
    ...opts
  })
  return { stream, requests, delays, events, statuses, fatal, finished }
}

describe('backoffDelay', () => {
  it('grows exponentially up to the cap', () => {
    expect([0, 1, 2, 3, 4, 5, 6].map((n) => backoffDelay(n))).toEqual([
      250, 500, 1000, 2000, 4000, 5000, 5000
    ])
  })
})

describe('streamRunEvents', () => {
  it('delivers events in order and de-duplicates replayed ones', async () => {
    const h = harness([sseResponse([frame(1) + frame(2), frame(2) + frame(3)])])
    await h.finished
    h.stream.close()
    expect(h.events).toEqual([1, 2, 3])
  })

  it('reassembles an event split across chunks', async () => {
    const f = frame(1)
    const h = harness([sseResponse([f.slice(0, 7), f.slice(7, 40), f.slice(40)])])
    await h.finished
    h.stream.close()
    expect(h.events).toEqual([1])
  })

  it('reconnects with Last-Event-ID, loses nothing and repeats nothing', async () => {
    const h = harness([
      sseResponse([frame(1) + frame(2)]), // stream ends -> reconnect
      sseResponse([frame(2) + frame(3) + frame(4)]) // server replays from its side; 2 is a duplicate
    ])
    await h.finished
    h.stream.close()
    expect(h.events).toEqual([1, 2, 3, 4])
    expect(h.requests.map((r) => r.lastEventId)).toEqual([null, '2', '4'])
  })

  it('resumes from afterSeq', async () => {
    const h = harness([sseResponse([frame(8) + frame(9)])], { afterSeq: 7 })
    await h.finished
    h.stream.close()
    expect(h.requests[0]!.lastEventId).toBe('7')
    expect(h.events).toEqual([8, 9])
  })

  it('backs off exponentially across failures and resets after a healthy stream', async () => {
    const h = harness([
      new TypeError('refused'),
      new TypeError('refused'),
      new Response('{"error":{"code":"internal","message":"x","hint":null}}', { status: 503 }),
      sseResponse([frame(1)]),
      new TypeError('refused')
    ])
    await h.finished
    h.stream.close()
    expect(h.delays.slice(0, 5)).toEqual([250, 500, 1000, 250, 500])
    expect(h.events).toEqual([1])
    expect(h.statuses).toContain('open')
    expect(h.statuses).toContain('reconnecting')
  })

  it('treats a gap as lost data: reconnects from the last delivered seq', async () => {
    const h = harness([sseResponse([frame(1) + frame(3)]), sseResponse([frame(2) + frame(3)])])
    await h.finished
    h.stream.close()
    expect(h.events).toEqual([1, 2, 3])
    expect(h.requests.map((r) => r.lastEventId)).toEqual([null, '1', '3'])
  })

  it.each([401, 403, 404])('stops for good on HTTP %i', async (status) => {
    const h = harness([
      new Response(JSON.stringify({ error: { code: 'x', message: 'no', hint: null } }), { status }),
      sseResponse([frame(1)])
    ])
    await new Promise((r) => setTimeout(r, 30))
    expect(h.fatal).toHaveLength(1)
    expect(h.fatal[0]).toMatchObject({ status })
    expect(h.requests).toHaveLength(1)
    expect(h.statuses.at(-1)).toBe('closed')
  })

  it('skips malformed data without dropping the stream', async () => {
    const h = harness([sseResponse(['id: 1\ndata: {not json\n\n', frame(1)])])
    await h.finished
    h.stream.close()
    expect(h.events).toEqual([1])
  })

  it('aborts and reconnects when the connection goes silent', async () => {
    const h = harness([sseResponse([frame(1)], true), sseResponse([frame(2)])], { idleTimeoutMs: 40 })
    await h.finished
    h.stream.close()
    expect(h.events).toEqual([1, 2])
    expect(h.requests[1]!.lastEventId).toBe('1')
  })

  it('close() stops reconnecting', async () => {
    const h = harness([sseResponse([frame(1)], true)])
    await new Promise((r) => setTimeout(r, 20))
    h.stream.close()
    await new Promise((r) => setTimeout(r, 20))
    expect(h.requests).toHaveLength(1)
    expect(h.statuses.at(-1)).toBe('closed')
  })
})

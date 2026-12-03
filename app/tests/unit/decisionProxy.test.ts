// The main process is the only place the decision key lives. These tests pin what the renderer can ask it to
// send (only the user-decision routes), that the key rides on those requests alone, and that it never comes back.
import { describe, expect, it } from 'vitest'
import { DECISION_KEY_HEADER, forwardDecision, isDecisionRoute } from '../../src/main/decisionProxy'
import type { DaemonState } from '../../src/shared/bridge'

const KEY = 'KEY-' + 'k'.repeat(40)
const TOKEN = 'tok-tok-tok-tok-tok-tok'
const up: DaemonState = { status: 'up', info: { baseUrl: 'http://127.0.0.1:4321', token: TOKEN } }

function harness(opts: { key?: string | null; state?: DaemonState; reply?: Response } = {}) {
  const calls: { url: string; init: RequestInit }[] = []
  const fetchFn = (async (url: string, init: RequestInit) => {
    calls.push({ url, init })
    return opts.reply ?? new Response('{"ok":true}', { status: 200 })
  }) as unknown as typeof fetch
  const run = (request: unknown) =>
    forwardDecision(
      { state: () => opts.state ?? up, key: () => (opts.key === undefined ? KEY : opts.key), fetch: fetchFn },
      request
    )
  return { calls, run }
}

const headers = (init: RequestInit): Record<string, string> => init.headers as Record<string, string>

describe('isDecisionRoute', () => {
  it.each([
    ['POST', '/v1/runs/r_1/answers'],
    ['POST', '/v1/runs/r_1/waive'],
    ['PUT', '/v1/settings'],
    ['PUT', '/v1/settings/allowed-folders'],
    ['PUT', '/v1/print/setup'],
    ['PUT', '/v1/print/calibration'],
    ['PUT', '/v1/runs/r_1/options'],
    ['POST', '/v1/print/slicer/update'],
    ['POST', '/v1/runs/r_1/inputs']
  ])('%s %s is a decision route', (method, path) => {
    expect(isDecisionRoute(method, path)).toBe(true)
  })

  it.each([
    ['GET', '/v1/settings'],
    ['POST', '/v1/runs/r_1/advance'],
    ['POST', '/v1/runs/r_1/submissions'],
    ['POST', '/v1/projects'],
    ['PUT', '/v1/runs/r_1/answers'],
    ['POST', '/v1/settings'],
    ['POST', '/v1/runs/../answers'],
    ['POST', '/v1/runs/r_1/answers/../advance'],
    ['POST', '/v1/runs/r_1/answers?x=1'],
    ['POST', '/v1/runs/r_1/answers#x'],
    ['POST', 'http://evil.example/v1/runs/r_1/answers'],
    ['POST', '//evil.example/v1/runs/r_1/answers'],
    ['POST', '/v1/runs/r%2F1/answers'],
    ['POST', '/v1/runs/r_1/answers\n'],
    ['post', '/v1/runs/r_1/answers']
  ])('%s %s is not', (method, path) => {
    expect(isDecisionRoute(method, path)).toBe(false)
  })
})

describe('forwardDecision', () => {
  it('sends the token and the key to the daemon, with the body as JSON', async () => {
    const h = harness()
    const r = await h.run({ method: 'POST', path: '/v1/runs/r_1/answers', body: { answers: { a: 'b' } } })
    expect(r).toEqual({ status: 200, body: '{"ok":true}' })
    expect(h.calls).toHaveLength(1)
    expect(h.calls[0]!.url).toBe('http://127.0.0.1:4321/v1/runs/r_1/answers')
    expect(h.calls[0]!.init.method).toBe('POST')
    expect(h.calls[0]!.init.body).toBe('{"answers":{"a":"b"}}')
    const sent = headers(h.calls[0]!.init)
    expect(sent.Authorization).toBe(`Bearer ${TOKEN}`)
    expect(sent[DECISION_KEY_HEADER]).toBe(KEY)
    expect(sent['Content-Type']).toBe('application/json')
  })

  it('never claims to be the MCP client', async () => {
    const h = harness()
    await h.run({ method: 'PUT', path: '/v1/settings', body: { human_decisions: 'app_only' } })
    const names = Object.keys(headers(h.calls[0]!.init)).map((n) => n.toLowerCase())
    expect(names).not.toContain('x-cadai-client')
  })

  it('sends no key header when the daemon issued none', async () => {
    const h = harness({ key: null })
    await h.run({ method: 'POST', path: '/v1/print/slicer/update' })
    expect(Object.keys(headers(h.calls[0]!.init))).not.toContain(DECISION_KEY_HEADER)
    expect(h.calls[0]!.init.body).toBeUndefined()
  })

  it('does not echo the key or the token back, even if the daemon does', async () => {
    const h = harness({ reply: new Response(JSON.stringify({ echo: KEY, t: TOKEN }), { status: 403 }) })
    const r = await h.run({ method: 'POST', path: '/v1/runs/r_1/waive', body: {} })
    expect(r.status).toBe(403)
    expect(r.body).not.toContain(KEY)
    expect(r.body).not.toContain(TOKEN)
  })

  it('passes the daemon error through untouched (status and body)', async () => {
    const body = '{"error":{"code":"decision_key_required","message":"m","hint":"h"}}'
    const h = harness({ reply: new Response(body, { status: 403 }) })
    expect(await h.run({ method: 'PUT', path: '/v1/settings', body: {} })).toEqual({ status: 403, body })
  })

  it.each([
    ['a route that is not a decision', { method: 'POST', path: '/v1/runs/r_1/advance' }],
    ['a foreign url', { method: 'POST', path: 'http://evil.example/v1/settings' }],
    ['no method', { path: '/v1/settings' }],
    ['a number as path', { method: 'PUT', path: 42 }],
    ['not an object', 'POST /v1/settings'],
    ['null', null],
    ['a body that is too large', { method: 'PUT', path: '/v1/settings', body: { x: 'a'.repeat(2_000_000) } }]
  ])('refuses %s without contacting the daemon', async (_n, request) => {
    const h = harness()
    const r = await h.run(request)
    expect(r.status).toBe(0)
    expect(h.calls).toHaveLength(0)
  })

  it('refuses while the daemon is not up', async () => {
    const h = harness({ state: { status: 'starting' } })
    const r = await h.run({ method: 'PUT', path: '/v1/settings', body: {} })
    expect(r.status).toBe(0)
    expect(h.calls).toHaveLength(0)
  })

  it('reports an unreachable daemon as status 0 without leaking the cause', async () => {
    const fetchFn = (async () => {
      throw new Error(`connect refused ${KEY}`)
    }) as unknown as typeof fetch
    const r = await forwardDecision(
      { state: () => up, key: () => KEY, fetch: fetchFn },
      { method: 'PUT', path: '/v1/settings', body: {} }
    )
    expect(r.status).toBe(0)
    expect(r.body).not.toContain(KEY)
  })
})

describe('registerDecisionIpc', () => {
  async function setup(url: string | undefined) {
    const { registerDecisionIpc } = await import('../../src/main/decisionProxy')
    const { IPC } = await import('../../src/shared/bridge')
    const handlers = new Map<string, (...a: never[]) => unknown>()
    const sent: string[] = []
    let tookOver = 0
    registerDecisionIpc({
      ipcMain: { handle: (ch: string, fn: never) => void handlers.set(ch, fn) } as never,
      isRendererUrl: (u) => u.startsWith('app://cadai'),
      daemon: { state: up, decisionKey: () => KEY, takeOverNow: async () => (tookOver++, up) },
      fetch: (async (u: string) => (sent.push(u), new Response('{}', { status: 200 }))) as never
    })
    const event = { senderFrame: url === undefined ? null : { url } } as never
    return { handlers, event, IPC, sent, tookOver: () => tookOver }
  }

  it('answers our own renderer page', async () => {
    const t = await setup('app://cadai/index.html')
    const r = await (t.handlers.get(t.IPC.decide) as (e: never, r: unknown) => Promise<{ status: number }>)(
      t.event,
      { method: 'PUT', path: '/v1/settings', body: {} } as never
    )
    expect(r.status).toBe(200)
    expect(t.sent).toHaveLength(1)
    await (t.handlers.get(t.IPC.takeOverDaemon) as (e: never) => Promise<unknown>)(t.event)
    expect(t.tookOver()).toBe(1)
  })

  it.each([
    ['a foreign origin', 'https://evil.example/x'],
    ['no frame', undefined]
  ])('refuses %s on both channels, without contacting the daemon', async (_n, url) => {
    const t = await setup(url)
    const r = await (t.handlers.get(t.IPC.decide) as (e: never, r: unknown) => Promise<{ status: number }>)(
      t.event,
      { method: 'PUT', path: '/v1/settings', body: {} } as never
    )
    expect(r.status).toBe(0)
    const s = await (t.handlers.get(t.IPC.takeOverDaemon) as (e: never) => Promise<{ status: string }>)(
      t.event
    )
    expect(s.status).toBe('down')
    expect(t.sent).toHaveLength(0)
    expect(t.tookOver()).toBe(0)
  })
})

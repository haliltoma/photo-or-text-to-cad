import { describe, expect, it, vi } from 'vitest'
import { ApiError, createClient } from '../../src/renderer/api'

const json = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function setup(respond: (url: string, init: RequestInit) => Response | Promise<Response>) {
  const calls: { url: string; init: RequestInit }[] = []
  const fetchFn = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), init: init ?? {} })
    return respond(String(url), init ?? {})
  })
  return {
    client: createClient({
      baseUrl: 'http://127.0.0.1:5000/',
      token: 'secret-token-value',
      fetch: fetchFn as typeof fetch
    }),
    calls
  }
}

describe('API client', () => {
  it('sends the token only as a Bearer header, never in the URL', async () => {
    const { client, calls } = setup(() => json(200, { projects: [] }))
    await client.listProjects()
    expect(calls[0]!.url).toBe('http://127.0.0.1:5000/v1/projects')
    expect(calls[0]!.url).not.toContain('secret')
    expect(new Headers(calls[0]!.init.headers).get('Authorization')).toBe('Bearer secret-token-value')
  })

  it.each([
    [400, 'invalid_request'],
    [401, 'unauthorized'],
    [403, 'forbidden'],
    [404, 'not_found'],
    [409, 'conflict'],
    [429, 'attempt_limit'],
    [500, 'internal']
  ])('maps HTTP %i with the error body to code %s, message and hint', async (status, code) => {
    const { client } = setup(() => json(status, { error: { code, message: 'şu oldu', hint: 'bunu yap' } }))
    const err = await client.getRun('r1').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status, code, message: 'şu oldu', hint: 'bunu yap' })
    expect((err as ApiError).display).toBe('şu oldu bunu yap')
  })

  it('keeps a null hint and falls back by status for unknown codes', async () => {
    const { client } = setup(() => json(409, { error: { code: 'weird', message: 'm', hint: null } }))
    expect(await client.advance('r').catch((e: unknown) => e)).toMatchObject({ code: 'conflict', hint: null })
  })

  it('survives a non-JSON error body', async () => {
    const { client } = setup(() => new Response('<html>bad gateway</html>', { status: 502 }))
    expect(await client.getRun('r').catch((e: unknown) => e)).toMatchObject({ status: 502, code: 'internal' })
  })

  it('turns a network failure into code "network"', async () => {
    const { client } = setup(() => {
      throw new TypeError('fetch failed')
    })
    expect(await client.health().catch((e: unknown) => e)).toMatchObject({ status: 0, code: 'network' })
  })

  it('rejects a 200 with an invalid JSON body', async () => {
    const { client } = setup(() => new Response('nope', { status: 200 }))
    expect(await client.getRun('r').catch((e: unknown) => e)).toMatchObject({ code: 'unexpected_response' })
  })

  it('posts the documented bodies', async () => {
    const { client, calls } = setup(() => json(202, { run_id: 'r', revision: 1, status: 'running' }))
    await client.retry('r 1', null)
    await client.rerun('r1', 'build')
    await client.answer('r1', { q: '4.5' })
    await client.waive('r1', 'numeric_verify', ['a'], 'çünkü')
    await client.addInput('r1', { kind: 'file', path: '/tmp/x.step' })
    expect(
      calls.map((c) => [c.init.method, c.url.replace('http://127.0.0.1:5000', ''), c.init.body])
    ).toEqual([
      ['POST', '/v1/runs/r%201/retry', '{"station":null}'],
      ['POST', '/v1/runs/r1/rerun', '{"station":"build"}'],
      ['POST', '/v1/runs/r1/answers', '{"answers":{"q":"4.5"}}'],
      ['POST', '/v1/runs/r1/waive', '{"station":"numeric_verify","check_ids":["a"],"reason":"çünkü"}'],
      ['POST', '/v1/runs/r1/inputs', '{"kind":"file","path":"/tmp/x.step"}']
    ])
  })

  it('builds the artifact query', async () => {
    const { client, calls } = setup(() => json(200, { artifacts: [] }))
    await client.listArtifacts('r1', { kind: 'glb', current: true })
    expect(calls[0]!.url).toBe('http://127.0.0.1:5000/v1/runs/r1/artifacts?kind=glb&current=true')
  })
})

describe("API client: the user's decisions go through the main process", () => {
  function withBridge(reply: { status: number; body: string }) {
    const sent: { method: string; path: string; body?: unknown }[] = []
    const direct: string[] = []
    const client = createClient({
      baseUrl: 'http://127.0.0.1:5000',
      token: 'secret-token-value',
      fetch: (async (url: RequestInfo | URL) => {
        direct.push(String(url))
        return json(200, { ok: true })
      }) as typeof fetch,
      decide: async (req) => {
        sent.push(req)
        return reply
      }
    })
    return { client, sent, direct }
  }
  const ok = { status: 200, body: '{"run_id":"r1","revision":3,"status":"running"}' }

  it.each([
    [
      'answer',
      (c: ReturnType<typeof withBridge>['client']) => c.answer('r1', { q: 'a' }),
      'POST',
      '/v1/runs/r1/answers'
    ],
    [
      'waive',
      (c: ReturnType<typeof withBridge>['client']) => c.waive('r1', 'numeric_verify', ['v'], 'ok'),
      'POST',
      '/v1/runs/r1/waive'
    ],
    [
      'putSettings',
      (c: ReturnType<typeof withBridge>['client']) => c.putSettings({ human_decisions: 'app_only' }),
      'PUT',
      '/v1/settings'
    ],
    [
      'putRunOptions',
      (c: ReturnType<typeof withBridge>['client']) => c.putRunOptions('r1', true),
      'PUT',
      '/v1/runs/r1/options'
    ],
    [
      'startSlicerUpdate',
      (c: ReturnType<typeof withBridge>['client']) => c.startSlicerUpdate(),
      'POST',
      '/v1/print/slicer/update'
    ],
    [
      'addInput (a dropped file)',
      (c: ReturnType<typeof withBridge>['client']) =>
        c.addInput('r1', { kind: 'file', path: '/Users/x/a.stl' }),
      'POST',
      '/v1/runs/r1/inputs'
    ],
    [
      'putAllowedFolders',
      (c: ReturnType<typeof withBridge>['client']) => c.putAllowedFolders(['/Users/x/parts']),
      'PUT',
      '/v1/settings/allowed-folders'
    ]
  ])('%s is sent by the main process, not by fetch', async (_n, call, method, path) => {
    const { client, sent, direct } = withBridge(ok)
    await call(client)
    expect(direct).toEqual([])
    expect(sent).toHaveLength(1)
    expect(sent[0]).toMatchObject({ method, path })
  })

  it('PUT /v1/print/setup and /v1/print/calibration are decisions too', async () => {
    const { client, sent, direct } = withBridge({ status: 200, body: '{}' })
    await client.putPrintSetup({
      machine: { vendor: 'V', name: 'M' },
      filament: { vendor: 'V', name: 'F' },
      process: { vendor: 'V', name: 'P' },
      confirmed: true
    } as never)
    expect(sent.map((s) => s.path)).toEqual(['/v1/print/setup'])
    expect(direct).toEqual([])
  })

  it('reads and non-decision writes still go straight to the daemon', async () => {
    const { client, sent, direct } = withBridge(ok)
    await client.getSettings()
    await client.advance('r1')
    await client.getAllowedFolders()
    expect(sent).toEqual([])
    expect(direct).toEqual([
      'http://127.0.0.1:5000/v1/settings',
      'http://127.0.0.1:5000/v1/runs/r1/advance',
      'http://127.0.0.1:5000/v1/settings/allowed-folders'
    ])
  })

  it('carries the body as an object and returns the daemon JSON', async () => {
    const { client, sent } = withBridge(ok)
    expect(await client.answer('r1', { q: 'a' })).toEqual({ run_id: 'r1', revision: 3, status: 'running' })
    expect(sent[0]!.body).toEqual({ answers: { q: 'a' } })
  })

  it('403 decision_key_required becomes a clear Turkish message, never a silent failure', async () => {
    const { client } = withBridge({
      status: 403,
      body: JSON.stringify({
        error: { code: 'decision_key_required', message: 'decision not possible', hint: 'start the app' }
      })
    })
    const err = await client.answer('r1', { q: 'a' }).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 403, code: 'decision_key_required' })
    expect((err as ApiError).display).toMatch(/yeniden başlat/i)
    expect((err as ApiError).display).not.toMatch(/decision not possible|start the app/)
  })

  it('passes other daemon errors through', async () => {
    const { client } = withBridge({
      status: 409,
      body: JSON.stringify({ error: { code: 'conflict', message: 'busy', hint: null } })
    })
    expect(await client.answer('r1', {}).catch((e: unknown) => e)).toMatchObject({
      status: 409,
      code: 'conflict'
    })
  })

  it("status 0 (could not be sent) is a network error with the main process's words", async () => {
    const { client } = withBridge({
      status: 0,
      body: JSON.stringify({ error: { code: 'network', message: 'Arka plan hizmeti çalışmıyor.' } })
    })
    expect(await client.putRunOptions('r1', true).catch((e: unknown) => e)).toMatchObject({
      status: 0,
      code: 'network'
    })
  })

  it('without a bridge (tests, a browser) decisions use fetch with the token as before', async () => {
    const { client, calls } = setup(() => json(200, { human_decisions: 'app_only' }))
    await client.putSettings({ human_decisions: 'app_only' })
    expect(calls[0]!.url).toBe('http://127.0.0.1:5000/v1/settings')
  })
})

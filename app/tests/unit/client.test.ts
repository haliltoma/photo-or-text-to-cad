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

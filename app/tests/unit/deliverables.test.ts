// The deliverable bridge is the one place the renderer can make the main process touch the disk, so the
// "no other path can be asked for" rule is tested from every side: bad ids, a lying delivery report,
// links, and an id that is not in the report.
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { dataDirFor, resolveDeliverable } from '../../src/main/deliverables'
import { IPC } from '../../src/shared/bridge'
import { REAL_DATA_DIR, REAL_PROJECT, REAL_RUN, realDelivery } from '../fixtures/real'

const daemon = { baseUrl: 'http://127.0.0.1:1', token: 'tok-tok-tok-tok-tok-tok' }
const STL = 'a_c63c85e4dd9f69791ce28d2e'

interface Fake {
  projectId?: unknown
  delivery?: string
  reports?: unknown[]
  calls: string[]
}

/** A daemon that answers the three GETs the resolver makes. */
function fakeDaemon(over: Partial<Fake> = {}) {
  const state: Fake = { calls: [], ...over }
  const fetchFn = (async (url: string, init?: RequestInit) => {
    const path = String(url).replace(daemon.baseUrl, '')
    state.calls.push(path)
    expect((init?.headers as Record<string, string>).Authorization).toBe(`Bearer ${daemon.token}`)
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 })
    if (/^\/v1\/runs\/[\w-]+$/.test(path))
      return json({ id: REAL_RUN, project_id: 'projectId' in state ? state.projectId : REAL_PROJECT })
    if (path.includes('/artifacts?'))
      return json({
        artifacts: state.reports ?? [
          { id: 'a_deliv', kind: 'report', station: 'deliver', meta: { role: 'delivery' } }
        ]
      })
    if (path.endsWith('/content')) return new Response(state.delivery ?? realDelivery(), { status: 200 })
    return new Response('{}', { status: 404 })
  }) as typeof fetch
  return { state, fetchFn }
}

const ask = (runId: unknown, artifactId: unknown, over: Partial<Fake> = {}, dataDir = REAL_DATA_DIR) => {
  const f = fakeDaemon(over)
  return resolveDeliverable({ dataDir, daemon, runId, artifactId, fetch: f.fetchFn }).then((r) => ({ r, f }))
}

describe('resolveDeliverable: the allowed case', () => {
  it('resolves a delivered file by run id and artifact id to a path inside deliverables/', async () => {
    const { r } = await ask(REAL_RUN, STL)
    expect(r).toMatchObject({ ok: true, name: 'l_braket_60x40x34_m4.stl' })
    if (r.ok)
      expect(r.path).toBe(
        join(
          REAL_DATA_DIR,
          'projects',
          REAL_PROJECT,
          'runs',
          REAL_RUN,
          'deliverables',
          'l_braket_60x40x34_m4.stl'
        )
      )
  })
})

describe('resolveDeliverable: nothing else can be asked for', () => {
  it.each([
    ['a path as the artifact id', REAL_RUN, '/etc/passwd'],
    ['a relative path as the artifact id', REAL_RUN, '../../../../etc/passwd'],
    ['a path as the run id', '../../..', STL],
    ['an absolute run id', '/tmp', STL],
    ['an empty id', '', STL],
    ['a non-string id', 42, STL],
    ['an object as the artifact id', REAL_RUN, { toString: (): string => STL }],
    ['an id with a slash', REAL_RUN, 'a_x/../../b']
  ])('refuses %s without asking the daemon', async (_name, runId, artifactId) => {
    const { r, f } = await ask(runId, artifactId)
    expect(r.ok).toBe(false)
    expect(f.state.calls).toEqual([])
  })

  it('refuses an artifact id that the delivery report does not list (a source file, a log, anything else)', async () => {
    for (const id of ['a_5b08d5ebc6594a69fdfadb6a', 'a_does_not_exist', 'a_d04befe1801617d663e0b9ea']) {
      const { r } = await ask(REAL_RUN, id)
      expect(r).toMatchObject({ ok: false, message: 'Bu dosya teslim listesinde yok.' })
    }
  })

  it.each(['../../../etc/passwd', '/etc/passwd', '..', '.hidden', 'a/b.stl', 'a\\b.stl', 'x..y/../z', ''])(
    'refuses a delivery report that names the file %j',
    async (name) => {
      const doc = JSON.stringify({ files: [{ name, artifact: STL, path: `deliverables/${name}` }] })
      const { r } = await ask(REAL_RUN, STL, { delivery: doc })
      expect(r.ok).toBe(false)
    }
  )

  it('refuses a report whose path field does not match the file name', async () => {
    const doc = JSON.stringify({
      files: [{ name: 'model.stl', artifact: STL, path: 'stations/03-build/attempt-3/build/model.stl' }]
    })
    expect((await ask(REAL_RUN, STL, { delivery: doc })).r.ok).toBe(false)
  })

  it('refuses a project id from the daemon that is not a plain id', async () => {
    expect((await ask(REAL_RUN, STL, { projectId: '../../..' })).r.ok).toBe(false)
    expect((await ask(REAL_RUN, STL, { projectId: null })).r.ok).toBe(false)
  })

  it('refuses when the daemon has no delivery report, or is unreachable', async () => {
    expect((await ask(REAL_RUN, STL, { reports: [] })).r.ok).toBe(false)
    const r = await resolveDeliverable({
      dataDir: REAL_DATA_DIR,
      daemon,
      runId: REAL_RUN,
      artifactId: STL,
      fetch: (async () => {
        throw new Error('ECONNREFUSED')
      }) as typeof fetch
    })
    expect(r.ok).toBe(false)
  })
})

describe('resolveDeliverable: links and missing files', () => {
  const dirs: string[] = []
  afterEach(() => {
    for (const d of dirs.splice(0)) rmSync(d, { recursive: true, force: true })
  })
  const makeData = () => {
    const root = mkdtempSync(join(tmpdir(), 'cadai-deliv-'))
    dirs.push(root)
    const run = join(root, 'projects', REAL_PROJECT, 'runs', REAL_RUN)
    mkdirSync(run, { recursive: true })
    return { root, run }
  }
  const doc = (name: string) =>
    JSON.stringify({ files: [{ name, artifact: STL, path: `deliverables/${name}` }] })

  it('refuses a file that is a symbolic link out of the folder', async () => {
    const { root, run } = makeData()
    mkdirSync(join(run, 'deliverables'))
    const secret = join(root, 'secret.txt')
    writeFileSync(secret, 'secret')
    symlinkSync(secret, join(run, 'deliverables', 'model.stl'))
    expect((await ask(REAL_RUN, STL, { delivery: doc('model.stl') }, root)).r.ok).toBe(false)
  })

  it('refuses a deliverables folder that is itself a link', async () => {
    const { root, run } = makeData()
    const elsewhere = join(root, 'elsewhere')
    mkdirSync(elsewhere)
    writeFileSync(join(elsewhere, 'model.stl'), 'x')
    symlinkSync(elsewhere, join(run, 'deliverables'))
    expect((await ask(REAL_RUN, STL, { delivery: doc('model.stl') }, root)).r.ok).toBe(false)
  })

  it('refuses a folder where the "file" is a directory, and a file that is gone', async () => {
    const { root, run } = makeData()
    mkdirSync(join(run, 'deliverables', 'model.stl'), { recursive: true })
    expect((await ask(REAL_RUN, STL, { delivery: doc('model.stl') }, root)).r.ok).toBe(false)
    expect((await ask(REAL_RUN, STL, { delivery: doc('gone.stl') }, root)).r.ok).toBe(false)
  })

  it('accepts an ordinary file', async () => {
    const { root, run } = makeData()
    mkdirSync(join(run, 'deliverables'))
    writeFileSync(join(run, 'deliverables', 'model.stl'), 'solid')
    expect((await ask(REAL_RUN, STL, { delivery: doc('model.stl') }, root)).r.ok).toBe(true)
  })
})

describe('the bridge surface', () => {
  it('has two deliverable channels and both take ids, not paths (see the type: (runId, artifactId))', () => {
    expect(IPC.revealDeliverable).toBe('deliverable:reveal')
    expect(IPC.saveDeliverable).toBe('deliverable:save')
  })

  it("data dir: CADAI_DATA_DIR wins, else the daemon's platform default", () => {
    expect(dataDirFor({ CADAI_DATA_DIR: '/x/y' })).toBe('/x/y')
    expect(dataDirFor({}, 'darwin')).toMatch(/Library\/Application Support\/cadai-maker$/)
    expect(dataDirFor({ XDG_DATA_HOME: '/xdg' }, 'linux')).toBe('/xdg/cadai-maker')
  })
})

import { describe, expect, it, vi } from 'vitest'
import { ApiError, type ApiClient, type PrintStatus } from '../../src/renderer/api'
import { PrintService } from '../../src/renderer/state/printService'

type Job = PrintStatus['update_job']
const idle: Job = {
  state: 'idle',
  message: '',
  progress: null,
  started_at: null,
  finished_at: null,
  result: null
}

function status(
  active: string | null,
  job: Partial<Job> = {},
  update: Partial<PrintStatus['update']> = {}
): PrintStatus {
  return {
    ready: active !== null,
    slicer: { active, previous: null, installed: [], last_smoke: null, known_bad: {}, warnings: [] },
    update: { checked: false, update_available: null, latest: null, error: null, at: null, ...update },
    update_job: { ...idle, ...job }
  } as unknown as PrintStatus
}

/** A client whose status comes from a script; `startSlicerUpdate` moves the script to its next state. */
function setup(opts: {
  first: PrintStatus
  after?: PrintStatus[]
  checked?: PrintStatus
  autoAllowed?: boolean
  storage?: { getItem: () => string | null; setItem: () => void } | null
  statusError?: unknown
}) {
  const steps = [...(opts.after ?? [])]
  let current = opts.first
  const client = {
    printStatus: vi.fn(async (check?: boolean) => {
      if (opts.statusError) throw opts.statusError
      if (check) return opts.checked ?? current
      const out = current
      if (steps.length > 0 && current.update_job.state === 'running') current = steps.shift()!
      return out
    }),
    startSlicerUpdate: vi.fn(async () => {
      current = steps.shift() ?? current
    }),
    getPrintSetup: vi.fn(async () => ({ setup: null })),
    getSettings: vi.fn(async () => ({ human_decisions: 'app_only' }))
  } as unknown as ApiClient
  const inform = vi.fn()
  const notify = vi.fn()
  const service = new PrintService({
    client: () => client,
    generation: () => 1,
    inform,
    notify,
    pollMs: 5,
    storage: opts.storage === undefined ? { getItem: () => null, setItem: () => {} } : opts.storage,
    ...(opts.autoAllowed === undefined ? {} : { autoAllowed: opts.autoAllowed })
  })
  return { service, client: client as unknown as Record<string, ReturnType<typeof vi.fn>>, inform, notify }
}

const running = (progress: number | null) =>
  status(null, { state: 'running', progress, started_at: Date.now() / 1000 })

describe('automatic slicer set-up', () => {
  it('no slicer: starts the install by itself, follows it, and says "hazır" when it is done', async () => {
    const { service, client, inform } = setup({
      first: status(null),
      after: [
        running(0.3),
        running(1),
        status('2.5.3', { state: 'done', result: { ok: true, active: '2.5.3', changed: true } })
      ]
    })
    service.start()
    await vi.waitFor(() => expect(client.startSlicerUpdate).toHaveBeenCalledTimes(1))
    await vi.waitFor(() => expect(service.getState().status?.slicer.active).toBe('2.5.3'), { timeout: 3000 })
    await vi.waitFor(() => expect(inform).toHaveBeenCalledWith('Dilimleyici hazır (2.5.3).'))
    expect(service.view().phase).toBe('ready')
    expect(client.startSlicerUpdate).toHaveBeenCalledTimes(1) // never twice
    service.stop()
  })

  it('progress is visible while it runs (percent, then the verifying stage)', async () => {
    const { service } = setup({ first: status(null), after: [running(0.42), running(0.42), running(0.42)] })
    service.start()
    await vi.waitFor(() => expect(service.view().stage).toBe('downloading'))
    expect(service.view().progress).toBe(0.42)
    service.stop()
  })

  it('does nothing by itself when the environment says off (tests) or the user switched it off', async () => {
    for (const cfg of [{ autoAllowed: false }, { storage: { getItem: () => 'off', setItem: () => {} } }]) {
      const { service, client } = setup({ first: status(null), ...cfg })
      service.start()
      await vi.waitFor(() => expect(service.getState().status).not.toBeNull())
      await new Promise((r) => setTimeout(r, 30))
      expect(client.startSlicerUpdate).not.toHaveBeenCalled()
      expect(service.view().phase).toBe('missing')
      service.stop()
    }
  })

  it('a daemon without print support (503) is silent: no install, no message, support "no"', async () => {
    const { service, client, notify } = setup({
      first: status(null),
      statusError: new ApiError(503, 'unavailable', 'printing is not configured')
    })
    service.start()
    await vi.waitFor(() => expect(service.getState().support).toBe('no'))
    expect(service.view().phase).toBe('unavailable')
    expect(client.startSlicerUpdate).not.toHaveBeenCalled()
    expect(notify).not.toHaveBeenCalled()
  })

  it('the first install failing tells the user once, in plain words, and is not retried by itself', async () => {
    const failed = status(null, {
      state: 'failed',
      message: 'Güncelleme olmadı: URLError: nodename nor servname provided',
      result: { ok: false, active: null, error: 'URLError: nodename nor servname provided' }
    })
    const { service, client, notify } = setup({ first: status(null), after: [running(null), failed, failed] })
    service.start()
    await vi.waitFor(() => expect(notify).toHaveBeenCalledTimes(1), { timeout: 3000 })
    expect(notify.mock.calls[0]![0]).toContain('İnternete ulaşılamadı.')
    expect(service.view().phase).toBe('failed')
    await new Promise((r) => setTimeout(r, 40))
    expect(client.startSlicerUpdate).toHaveBeenCalledTimes(1)
    // the user's retry is a click: it starts again
    await service.install()
    expect(client.startSlicerUpdate).toHaveBeenCalledTimes(2)
    service.stop()
  })
})

describe('silent update of a working slicer', () => {
  const newer = status('2.5.3', {}, { checked: true, update_available: true, latest: '2.6.0' })
  it('asks once, installs the newer version in the background and says so with a small notice', async () => {
    const { service, client, inform } = setup({
      first: status('2.5.3'),
      checked: newer,
      after: [
        running(0.5),
        status('2.6.0', { state: 'done', result: { ok: true, active: '2.6.0', changed: true } })
      ]
    })
    service.start()
    await vi.waitFor(() => expect(client.printStatus).toHaveBeenCalledWith(true))
    await vi.waitFor(() => expect(client.startSlicerUpdate).toHaveBeenCalledTimes(1))
    await vi.waitFor(
      () => expect(inform).toHaveBeenCalledWith('Dilimleyici arka planda güncellendi (2.6.0).'),
      { timeout: 3000 }
    )
    expect(client['printStatus']!.mock.calls.filter((c) => c[0] === true)).toHaveLength(1)
    service.stop()
  })
  it('a bad new version keeps the old one and does not interrupt the user', async () => {
    const failed = status('2.5.3', {
      state: 'failed',
      message: 'Güncelleme olmadı: smoke test failed. Önceki sürüm kalıyor (2.5.3).',
      result: { ok: false, active: '2.5.3', error: 'smoke test failed' }
    })
    const { service, notify } = setup({
      first: status('2.5.3'),
      checked: newer,
      after: [running(0.5), failed]
    })
    service.start()
    await vi.waitFor(() => expect(service.view().phase).toBe('failed'), { timeout: 3000 })
    expect(service.view().failure?.title).toBe('Bu sürüm güvenli bulunmadı.')
    expect(service.view().active).toBe('2.5.3')
    expect(notify).not.toHaveBeenCalled()
    service.stop()
  })
  it('no network at start-up is not an error', async () => {
    const { service, notify, client } = setup({ first: status('2.5.3') })
    client['printStatus']!.mockImplementation(async (check?: boolean) => {
      if (check) throw new ApiError(0, 'network', 'offline')
      return status('2.5.3')
    })
    service.start()
    await vi.waitFor(() => expect(client.printStatus).toHaveBeenCalledWith(true))
    await new Promise((r) => setTimeout(r, 20))
    expect(notify).not.toHaveBeenCalled()
    expect(service.view().phase).toBe('ready')
    service.stop()
  })
})

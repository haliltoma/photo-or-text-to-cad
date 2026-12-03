// The app's view of "I have no decision key for this daemon": the connection state, what the controller hands to the
// API client, and the "Şimdi yeniden başlat" action.
import { describe, expect, it, vi } from 'vitest'
import type { DaemonState } from '../../src/shared/bridge'
import { connectionReducer, initialConnection } from '../../src/renderer/state/connection'
import { AppController } from '../../src/renderer/state/controller'
import { decisionBlock } from '../../src/renderer/state/decisionText'

const info = { baseUrl: 'http://127.0.0.1:4321', token: 'tok-tok-tok-tok-tok-tok' }
const up = (keyless?: 'optional' | 'required'): DaemonState => ({
  status: 'up',
  info,
  ...(keyless ? { keyless: { mode: keyless } } : {})
})

describe('connection state', () => {
  it('remembers that the daemon has no key for the app, and forgets it when the daemon changes', () => {
    let s = connectionReducer(initialConnection, { type: 'daemon', state: 'up', keyless: 'required' })
    expect(s.keyless).toBe('required')
    s = connectionReducer(s, { type: 'daemon', state: 'up' })
    expect(s.keyless).toBeNull()
  })
})

describe('decisionBlock', () => {
  it('blocks (with a reason in Turkish) only when the daemon REQUIRES a key the app lacks', () => {
    expect(decisionBlock({ ...initialConnection, keyless: 'required' })).toMatch(/yeniden başlat/i)
    expect(decisionBlock({ ...initialConnection, keyless: 'optional' })).toBeNull()
    expect(decisionBlock(initialConnection)).toBeNull()
  })
})

function controllerWith(state: DaemonState, over: Record<string, unknown> = {}) {
  const decide = vi.fn(async () => ({ status: 200, body: '{}' }))
  const createClient = vi.fn(() => ({ health: vi.fn(async () => new Promise(() => {})) }) as never)
  const bridge = {
    getDaemon: vi.fn(async () => state),
    restartDaemon: vi.fn(async () => state),
    takeOverDaemon: vi.fn(async () => up()),
    onDaemonState: vi.fn(() => () => {}),
    decide,
    ...over
  }
  const controller = new AppController({ bridge, createClient, slicerAuto: false, storage: null })
  return { controller, bridge, createClient, decide }
}
const settle = () => new Promise((r) => setTimeout(r, 0))

describe('AppController and the decision key', () => {
  it('gives the API client the bridge decide function (decisions go through the main process)', async () => {
    const { controller, createClient, decide } = controllerWith(up())
    controller.start()
    await settle()
    const opts = (createClient.mock.calls[0] as unknown as [{ decide?: unknown }])[0]
    expect(opts.decide).toBe(decide)
    controller.dispose()
  })

  it('shows a daemon without our key in the connection state', async () => {
    const { controller } = controllerWith(up('required'))
    controller.start()
    await settle()
    expect(controller.getState().connection.keyless).toBe('required')
    controller.dispose()
  })

  it('"Şimdi yeniden başlat": asks the main process, then follows the new daemon', async () => {
    const { controller, bridge } = controllerWith(up('required'))
    controller.start()
    await settle()
    await controller.takeOverDaemon()
    expect(bridge.takeOverDaemon).toHaveBeenCalledTimes(1)
    expect(controller.getState().connection.keyless).toBeNull()
    controller.dispose()
  })
})

import { describe, expect, it } from 'vitest'
import {
  type ConnectionState,
  connectionReducer,
  connectionStatus,
  daemonDead,
  initialConnection
} from '../../src/renderer/state/connection'

const run = (...actions: Parameters<typeof connectionReducer>[1][]): ConnectionState =>
  actions.reduce(connectionReducer, initialConnection)

describe('connection state', () => {
  it('walks connecting -> preparing -> connected', () => {
    expect(connectionStatus(initialConnection)).toBe('connecting')
    const up = run({ type: 'daemon', state: 'up' })
    expect(connectionStatus(up)).toBe('connecting')
    expect(
      connectionStatus(run({ type: 'daemon', state: 'up' }, { type: 'health', result: 'preparing' }))
    ).toBe('preparing')
    expect(connectionStatus(run({ type: 'daemon', state: 'up' }, { type: 'health', result: 'ok' }))).toBe(
      'connected'
    )
  })
  it('is lost while the stream reconnects, and recovers', () => {
    const ok = run(
      { type: 'daemon', state: 'up' },
      { type: 'health', result: 'ok' },
      { type: 'stream', state: 'open' }
    )
    const lost = connectionReducer(ok, { type: 'stream', state: 'reconnecting' })
    expect(connectionStatus(lost)).toBe('lost')
    expect(connectionStatus(connectionReducer(lost, { type: 'stream', state: 'open' }))).toBe('connected')
  })
  it('a dead daemon is lost with its message; a restart resets the link knowledge', () => {
    const down = run(
      { type: 'daemon', state: 'up' },
      { type: 'health', result: 'ok' },
      { type: 'daemon', state: 'down', message: 'öldü' }
    )
    expect(connectionStatus(down)).toBe('lost')
    expect(down.message).toBe('öldü')
    const again = connectionReducer(down, { type: 'daemon', state: 'starting' })
    expect(connectionStatus(again)).toBe('connecting')
    expect(again.message).toBeNull()
  })
  it('failed health is lost', () => {
    expect(connectionStatus(run({ type: 'daemon', state: 'up' }, { type: 'health', result: 'failed' }))).toBe(
      'lost'
    )
  })
})

describe('a daemon that stops answering', () => {
  const failed = { type: 'health', result: 'failed' } as const
  it('is lost at once but only counts as dead after repeated failures, and ok resets the count', () => {
    const up = run({ type: 'daemon', state: 'up' }, { type: 'health', result: 'ok' })
    expect(daemonDead(up)).toBe(false)
    const two = run({ type: 'daemon', state: 'up' }, failed, failed)
    expect(connectionStatus(two)).toBe('lost')
    expect(daemonDead(two)).toBe(false)
    expect(daemonDead(connectionReducer(two, failed))).toBe(true)
    expect(daemonDead(connectionReducer(two, { type: 'health', result: 'ok' }))).toBe(false)
    expect(
      daemonDead(connectionReducer(connectionReducer(two, failed), { type: 'daemon', state: 'up' }))
    ).toBe(false)
  })
  it('a daemon marked down is dead immediately', () => {
    expect(daemonDead(run({ type: 'daemon', state: 'down', message: 'x' }))).toBe(true)
  })
})

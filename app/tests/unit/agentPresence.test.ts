import { describe, expect, it } from 'vitest'
import { NO_AGENT, cleanClientName, presenceFrom } from '../../src/renderer/state/agentPresence'
import { formatAgo, formatDateTr } from '../../src/renderer/state/format'

const c = (over: Record<string, unknown>) => ({
  kind: 'mcp',
  connected: true,
  last_seen_at: '2026-12-02T10:00:00.000Z',
  ...over
})

describe('presenceFrom', () => {
  it('nothing seen: not connected, no name, no time', () => {
    expect(presenceFrom([])).toEqual(NO_AGENT)
    expect(presenceFrom([c({ kind: 'other' })])).toEqual(NO_AGENT)
  })

  it('connected client without a name stays neutral', () => {
    expect(presenceFrom([c({})])).toEqual({
      connected: true,
      name: null,
      lastSeenAt: '2026-12-02T10:00:00.000Z'
    })
  })

  it('reads the optional name and keeps the newest connected client', () => {
    const p = presenceFrom([
      c({ name: 'Old', last_seen_at: '2026-12-02T09:00:00.000Z' }),
      c({ name: 'Codex', last_seen_at: '2026-12-02T10:00:05.000Z' })
    ])
    expect(p).toMatchObject({ connected: true, name: 'Codex' })
  })

  it('a client seen earlier but gone: not connected, but when it was last seen is kept', () => {
    expect(presenceFrom([c({ connected: false, name: 'Codex' })])).toEqual({
      connected: false,
      name: 'Codex',
      lastSeenAt: '2026-12-02T10:00:00.000Z'
    })
  })

  it('an unparsable time is dropped, not shown', () => {
    expect(presenceFrom([c({ last_seen_at: 'later' })]).lastSeenAt).toBeNull()
  })
})

describe('cleanClientName', () => {
  it('trims, flattens control characters, caps the length, and refuses non-strings', () => {
    expect(cleanClientName('  Codex \n CLI ')).toBe('Codex CLI')
    expect(cleanClientName('x'.repeat(200))).toHaveLength(40)
    expect(cleanClientName('   ')).toBeNull()
    expect(cleanClientName(7)).toBeNull()
    expect(cleanClientName(undefined)).toBeNull()
  })
})

describe('last-seen formatting', () => {
  it('ages', () => {
    expect(formatAgo(1000)).toBe('az önce')
    expect(formatAgo(12_000)).toBe('12 sn önce')
    expect(formatAgo(4 * 60_000 + 5000)).toBe('4 dk önce')
    expect(formatAgo(3 * 3600_000)).toBe('3 sa önce')
    expect(formatAgo(3 * 24 * 3600_000)).toBe('3 gün önce')
    expect(formatAgo(-5000)).toBe('az önce')
  })

  it('verification dates', () => {
    expect(formatDateTr('2026-12-02')).toBe('2 Aralık 2026')
    expect(formatDateTr('garbage')).toBe('garbage')
  })
})

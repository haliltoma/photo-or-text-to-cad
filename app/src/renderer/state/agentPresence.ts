import type { ClientInfo } from '../api'

/** What the app knows about the AI client(s) attached to the daemon (`GET /v1/clients`). */
export interface AgentPresence {
  /** An MCP client was seen within the daemon's client TTL. */
  connected: boolean
  /** The client's own name when the daemon reports one (optional field), else null: neutral wording. */
  name: string | null
  /** ISO time of the newest sign of life, or null when none was ever seen. */
  lastSeenAt: string | null
}

export const NO_AGENT: AgentPresence = { connected: false, name: null, lastSeenAt: null }

const MAX_NAME = 40

/** The name is the daemon's text: trimmed, control characters dropped, capped; shown as a text node only. */
export function cleanClientName(raw: unknown): string | null {
  if (typeof raw !== 'string') return null
  const printable = Array.from(raw, (ch) => {
    const code = ch.charCodeAt(0)
    return code < 0x20 || code === 0x7f ? ' ' : ch
  }).join('')
  const name = printable.replace(/\s+/g, ' ').trim()
  return name === '' ? null : name.slice(0, MAX_NAME)
}

const time = (iso: string): number => {
  const t = Date.parse(iso)
  return Number.isNaN(t) ? -Infinity : t
}

/** Folds the client list into one presence: connected if any MCP client is; name/time of the newest one. */
export function presenceFrom(clients: readonly ClientInfo[]): AgentPresence {
  const mcp = clients.filter((c) => c.kind === 'mcp')
  if (mcp.length === 0) return NO_AGENT
  const connected = mcp.filter((c) => c.connected)
  const pool = connected.length > 0 ? connected : mcp
  const newest = pool.reduce((a, b) => (time(b.last_seen_at) > time(a.last_seen_at) ? b : a))
  return {
    connected: connected.length > 0,
    name: cleanClientName(newest.name),
    lastSeenAt: Number.isNaN(Date.parse(newest.last_seen_at)) ? null : newest.last_seen_at
  }
}

export function samePresence(a: AgentPresence, b: AgentPresence): boolean {
  return a.connected === b.connected && a.name === b.name && a.lastSeenAt === b.lastSeenAt
}

import { AI_LIMITS } from '../../shared/aiSession'

/** A link the terminal output asked to open: http(s) only, no embedded credentials, bounded length. */
export function safeExternalUrl(raw: unknown): URL | null {
  if (typeof raw !== 'string' || raw.length === 0 || raw.length > AI_LIMITS.linkChars) return null
  for (let i = 0; i < raw.length; i++) {
    const c = raw.charCodeAt(i)
    if (c <= 0x20 || c === 0x7f) return null // control characters and whitespace
  }
  try {
    const url = new URL(raw)
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null
    if (url.username !== '' || url.password !== '') return null
    return url
  } catch {
    return null
  }
}

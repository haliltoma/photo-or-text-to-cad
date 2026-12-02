import { SOURCES } from '../shared/aiClients'

/**
 * Opens a vendor documentation page in the system browser. The renderer names a source id only; the
 * URL comes from the fixed table and must be https, so the renderer can never open an arbitrary link.
 */
export async function openSource(
  sourceId: unknown,
  open: (url: string) => Promise<void>
): Promise<{ ok: true } | { ok: false; message: string }> {
  if (typeof sourceId !== 'string' || !Object.hasOwn(SOURCES, sourceId)) {
    return { ok: false, message: 'Bilinmeyen kaynak.' }
  }
  const { url } = SOURCES[sourceId]!
  if (!url.startsWith('https://')) return { ok: false, message: 'Güvenli olmayan adres.' }
  try {
    await open(url)
    return { ok: true }
  } catch {
    return { ok: false, message: 'Tarayıcı açılamadı.' }
  }
}

/** Longest text the renderer may put on the clipboard (a config block is a few hundred characters). */
export const MAX_CLIPBOARD_CHARS = 20_000

export function clipboardTextOk(text: unknown): text is string {
  return typeof text === 'string' && text.length > 0 && text.length <= MAX_CLIPBOARD_CHARS
}

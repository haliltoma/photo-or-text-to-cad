/**
 * Text that is about to be pasted into the terminal. Escape sequences and other control characters never
 * come from a person typing text (they can end a bracketed paste early or move the cursor), so they are
 * dropped; line breaks and tabs stay. CRLF becomes LF.
 */
export function sanitizePaste(raw: string): string {
  return Array.from(raw.replace(/\r\n?/g, '\n'))
    .filter((ch) => {
      const c = ch.codePointAt(0)!
      if (ch === '\n' || ch === '\t') return true
      return !(c < 0x20 || (c >= 0x7f && c <= 0x9f) || c === 0x2028 || c === 0x2029)
    })
    .join('')
}

export const countLines = (text: string): number => text.split(/\r\n|\r|\n/).length

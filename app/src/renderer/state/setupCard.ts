/**
 * The `print_setup_*` question is plain text (core `_text_p.setup_card`): a title line, "- Label: value" lines,
 * "Uyarı: ..." lines and the closing question. The card is shown structured; if the text does not look like that
 * (an older or changed daemon) `parseSetupCard` returns null and the plain text is shown instead.
 */
export interface SetupCardData {
  title: string
  /** "Önerilen ... (henüz onaylanmadı)" vs "Geçen seferki ... (onaylanmış)". */
  confirmed: boolean
  rows: { label: string; value: string }[]
  warnings: string[]
  closing: string
}

const KNOWN_LABELS = ['Yazıcı', 'Filament', 'Süreç', 'Tabla tipi', 'Nozül', 'Tabla hacmi']

export function parseSetupCard(text: string): SetupCardData | null {
  const lines = text.split(/\r?\n/).map((l) => l.trimEnd())
  const rows: { label: string; value: string }[] = []
  const warnings: string[] = []
  let title = ''
  let closing = ''
  for (const line of lines) {
    if (line.trim() === '') continue
    const row = /^-\s+([^:]{1,60}):\s*(.+)$/.exec(line)
    if (row) {
      rows.push({ label: row[1]!.trim(), value: row[2]!.trim() })
    } else if (/^Uyarı[:\s]/.test(line)) {
      warnings.push(line.replace(/^Uyarı:?\s*/, '').trim())
    } else if (rows.length === 0 && title === '') {
      title = line.trim()
    } else if (rows.length > 0) {
      closing = line.trim()
    }
  }
  const known = rows.filter((r) => KNOWN_LABELS.some((k) => r.label.startsWith(k))).length
  if (known < 3) return null
  return {
    title,
    confirmed: /onaylanmış/i.test(title) && !/henüz onaylanmadı/i.test(title),
    rows,
    warnings,
    closing
  }
}

export const rowValue = (card: SetupCardData, label: string): string | null =>
  card.rows.find((r) => r.label.startsWith(label))?.value ?? null

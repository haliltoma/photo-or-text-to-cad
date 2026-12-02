import { describe, expect, it } from 'vitest'
import { GUIDE_TEXT } from '../../src/renderer/state/guideText'

/** Every string of the dictionary, with the path it sits at. */
function strings(value: unknown, path = 'GUIDE_TEXT'): { path: string; text: string }[] {
  if (typeof value === 'string') return [{ path, text: value }]
  if (typeof value === 'function') {
    // Text builders: call them with plain sample words to see the sentence they make.
    try {
      const out = (value as (...a: unknown[]) => unknown)('Örnek adım', 'Örnek adım')
      return typeof out === 'string' ? [{ path: `${path}()`, text: out }] : []
    } catch {
      return []
    }
  }
  if (Array.isArray(value)) return value.flatMap((v, i) => strings(v, `${path}[${i}]`))
  if (typeof value === 'object' && value !== null)
    return Object.entries(value).flatMap(([k, v]) => strings(v, `${path}.${k}`))
  return []
}

const ALL = strings(GUIDE_TEXT)
/** Sentences: split after . ! ? (a colon keeps the sentence going). Dots inside file names stay. */
const sentences = (text: string): string[] =>
  text
    .split(/(?<=[.!?…])\s+/)
    .map((s) => s.trim())
    .filter(Boolean)
const words = (s: string): string[] => s.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w))

describe('guide text rules', () => {
  it('reads the whole dictionary', () => {
    expect(ALL.length).toBeGreaterThan(80)
  })

  it('every sentence has at most 20 words', () => {
    const long = ALL.flatMap(({ path, text }) =>
      sentences(text)
        .filter((s) => words(s).length > 20)
        .map((s) => `${path}: ${words(s).length} words: ${s}`)
    )
    expect(long).toEqual([])
  })

  it('no jargon', () => {
    const banned = ['daemon', 'artifact', 'istasyon kapısı', 'token', 'endpoint', 'stdio']
    const hits = ALL.flatMap(({ path, text }) =>
      banned.filter((b) => text.toLowerCase().includes(b)).map((b) => `${path}: "${b}"`)
    )
    expect(hits).toEqual([])
  })

  it('"MCP" appears once, with its explanation', () => {
    const hits = ALL.filter(({ text }) => /MCP/.test(text))
    expect(hits).toHaveLength(1)
    expect(hits[0]!.text).toContain('MCP: yapay zekânın bu uygulamayla konuşma yolu.')
    expect(hits[0]!.text.match(/MCP/g)).toHaveLength(1)
  })

  it('no hedging and no passive voice (heuristic: -ılır/-ilir/-ulur/-ülür and "edilir" families)', () => {
    const hedges = /\b(belki|muhtemelen|sanırım|herhalde|galiba|olabilir|olabilirsin)\b/i
    const passive = /\b\p{L}*(ılır|ilir|ulur|ülür|ılmış|ilmiş|ulmuş|ülmüş|ılacak|ilecek)\b/iu
    const hits = ALL.filter(({ path }) => !path.startsWith('GUIDE_TEXT.status')) // "Yapılacak" is a list label
      .flatMap(({ path, text }) =>
        sentences(text)
          .filter((s) => hedges.test(s) || passive.test(s))
          .map((s) => `${path}: ${s}`)
      )
    expect(hits).toEqual([])
  })

  it('the checker sees a violation (so a clean result means something)', () => {
    const sample = 'Dosya kaydedilir ve gösterilir. ' + 'kelime '.repeat(21) + 'bitti.'
    expect(sentences(sample).some((s) => words(s).length > 20)).toBe(true)
    expect(/\b\p{L}*(ılır|ilir|ulur|ülür)\b/iu.test('kaydedilir')).toBe(true)
  })

  it('product names stay out of this dictionary (they live in aiClients.ts)', () => {
    expect(ALL.filter(({ text }) => /claude|codex|gemini|copilot/i.test(text))).toEqual([])
  })

  it('does not promise what is not there: photo input and the layer preview are named as later', () => {
    expect(GUIDE_TEXT.what.honest).toBe('Fotoğraftan model üretme henüz yok; sonraki sürümde gelecek.')
    expect(GUIDE_TEXT.next.sentences.join(' ')).toContain('sonraki sürümde')
  })

  it('the guide no longer sends people to a terminal: the AI starts inside the app', () => {
    expect(ALL.filter(({ text }) => /terminal|yapıştır|komutu kopyala/i.test(text))).toEqual([])
    expect(Object.keys(GUIDE_TEXT)).not.toContain('paste')
    expect(GUIDE_TEXT.steps.connect.title).toBe('Yapay zekâyı başlat')
    expect(GUIDE_TEXT.steps.ask.title).toBe('İsteğini buraya yaz')
  })
})

import { describe, expect, it } from 'vitest'
import { chunkForWrite, writeInChunks } from '../../src/renderer/state/aiWrite'
import { AI_LIMITS } from '../../src/shared/aiSession'

describe('chunkForWrite', () => {
  it('keeps small input whole and splits large input into pieces the main process accepts', () => {
    expect(chunkForWrite('abc')).toEqual(['abc'])
    const big = 'x'.repeat(AI_LIMITS.writeChars * 2 + 5)
    const pieces = chunkForWrite(big)
    expect(pieces.map((p) => p.length)).toEqual([AI_LIMITS.writeChars, AI_LIMITS.writeChars, 5])
    expect(pieces.join('')).toBe(big)
  })

  it('never cuts a surrogate pair in two', () => {
    const text = '😀'.repeat(20)
    for (const piece of chunkForWrite(text, 7)) expect(piece).toMatch(/^(?:😀)+$/u)
    expect(chunkForWrite(text, 7).join('')).toBe(text)
  })
})

describe('writeInChunks', () => {
  it('sends the pieces in order, one after the other, and stops when one is refused', async () => {
    const seen: string[] = []
    const ok = await writeInChunks(async (d) => (seen.push(d), true), 'a'.repeat(AI_LIMITS.writeChars + 1))
    expect(ok).toBe(true)
    expect(seen).toHaveLength(2)
    const refused: string[] = []
    const res = await writeInChunks(
      async (d) => (refused.push(d), false),
      'a'.repeat(AI_LIMITS.writeChars * 3)
    )
    expect(res).toBe(false)
    expect(refused).toHaveLength(1)
  })
})

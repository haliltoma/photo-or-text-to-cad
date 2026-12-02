import { describe, expect, it } from 'vitest'
import { AiOutputBuffer } from '../../src/renderer/state/aiOutput'
import { countLines, sanitizePaste } from '../../src/renderer/state/aiPaste'

const ev = (sessionId: string, data: string, start: number) => ({
  sessionId,
  data,
  start,
  end: start + data.length
})

describe('AiOutputBuffer: replay + live events line up exactly', () => {
  it('follows live events after a replay', () => {
    const b = new AiOutputBuffer()
    b.reset('s1', 'abc', 3)
    b.push(ev('s1', 'def', 3))
    expect(b.snapshot()).toEqual({ sessionId: 's1', data: 'abcdef' })
  })

  it('drops an event the replay already holds and keeps only the new tail of an overlapping one', () => {
    const b = new AiOutputBuffer()
    const seen: string[] = []
    b.subscribe((d) => seen.push(d))
    b.reset('s1', 'abcd', 4)
    b.push(ev('s1', 'ab', 0)) // fully inside the replay
    b.push(ev('s1', 'cdef', 2)) // overlaps: only "ef" is new
    expect(b.snapshot().data).toBe('abcdef')
    expect(seen).toEqual(['ef'])
  })

  it('output of a session that is not adopted yet is kept and applied when it is', () => {
    const b = new AiOutputBuffer()
    b.push(ev('s2', 'early', 0))
    b.reset('s2', '', 0)
    expect(b.snapshot()).toEqual({ sessionId: 's2', data: 'early' })
  })

  it('ignores another session once one is adopted, and clear() forgets everything', () => {
    const b = new AiOutputBuffer()
    b.reset('s1', 'x', 1)
    b.push(ev('other', 'zzz', 0))
    expect(b.snapshot().data).toBe('x')
    b.clear()
    expect(b.snapshot()).toEqual({ sessionId: null, data: '' })
  })

  it('keeps at most maxChars', () => {
    const b = new AiOutputBuffer(10)
    b.reset('s', '', 0)
    for (let i = 0; i < 5; i++) b.push(ev('s', 'xxxx', i * 4))
    expect(b.snapshot().data.length).toBeLessThanOrEqual(12)
  })

  it('stops notifying after unsubscribe', () => {
    const b = new AiOutputBuffer()
    b.reset('s', '', 0)
    const seen: string[] = []
    const off = b.subscribe((d) => seen.push(d))
    b.push(ev('s', 'a', 0))
    off()
    b.push(ev('s', 'b', 1))
    expect(seen).toEqual(['a'])
  })
})

describe('sanitizePaste', () => {
  it('drops escapes and control characters, keeps newlines and tabs, normalises CRLF', () => {
    expect(sanitizePaste('a\u001b[201~b\u0007c\r\nd\te\u0085f')).toBe('a[201~bc\nd\tef')
  })
  it('counts lines', () => {
    expect(countLines('a')).toBe(1)
    expect(countLines('a\nb\r\nc')).toBe(3)
  })
})

import { describe, expect, it } from 'vitest'
import {
  busyVisible,
  classifyActivity,
  lastLines,
  promptVisible,
  stripTerminalControls
} from '../../src/main/ai/idle'

const BOX = '\n╭──────────────────╮\n│ > \n╰──────────────────╯\n  ? for shortcuts\n'
const BUSY = '\u001b[2K\u001b[1A✻ Thinking… (12s · esc to interrupt)\n'

describe('stripTerminalControls', () => {
  it('drops colours, cursor moves, titles and control characters but keeps text and newlines', () => {
    const raw = '\u001b[1mBold\u001b[0m\u001b[2K\u001b[1Aline\r\n\u001b]0;title\u0007next\u0007x'
    expect(stripTerminalControls(raw)).toBe('Boldline\nnextx')
  })
})

describe('promptVisible / busyVisible', () => {
  it('sees the input box and the shortcuts hint', () => {
    expect(promptVisible(`hello${BOX}`)).toBe(true)
    expect(promptVisible('only text\nmore text\n')).toBe(false)
    expect(promptVisible('\u001b[1m❯\u001b[0m ')).toBe(true)
  })

  it('tolerates cursor moves in place of spaces', () => {
    expect(promptVisible('?\u001b[1Cfor\u001b[1Cshortcuts')).toBe(true)
    expect(busyVisible(`✻ x (esc\u001b[1Cto\u001b[1Cinterrupt)`)).toBe(true)
  })

  it('a busy mark only counts when it is drawn AFTER the last prompt (an older one is stale)', () => {
    expect(busyVisible(`${BOX}${BUSY}`)).toBe(true)
    expect(busyVisible(`${BUSY}${BOX}`)).toBe(false)
    expect(busyVisible(BOX)).toBe(false)
  })

  it('lastLines drops blank lines and keeps the end', () => {
    expect(lastLines('a\n\n\nb\n  \nc\n', 2)).toEqual(['b', 'c'])
  })
})

describe('classifyActivity', () => {
  const base = { idleMs: 4000, typingMs: 3000, tail: BOX }

  it('recent output = busy, however the screen looks', () => {
    expect(classifyActivity({ ...base, quietMs: 500, typedMsAgo: null })).toBe('busy')
  })

  it('silent for the idle time and the prompt is there = idle', () => {
    expect(classifyActivity({ ...base, quietMs: 4000, typedMsAgo: null })).toBe('idle')
    expect(classifyActivity({ ...base, quietMs: 3999, typedMsAgo: null })).toBe('busy')
  })

  it('silent but no prompt on screen (a question, a start-up screen) is NOT idle', () => {
    expect(
      classifyActivity({ ...base, tail: 'Do you trust this folder?\n', quietMs: 60_000, typedMsAgo: null })
    ).toBe('busy')
  })

  it('silent with the busy mark below the prompt is not idle', () => {
    expect(classifyActivity({ ...base, tail: `${BOX}${BUSY}`, quietMs: 60_000, typedMsAgo: null })).toBe(
      'busy'
    )
  })

  it('a key typed in the last 3 s means the user is typing: wait (wins over idle)', () => {
    expect(classifyActivity({ ...base, quietMs: 60_000, typedMsAgo: 2999 })).toBe('typing')
    expect(classifyActivity({ ...base, quietMs: 60_000, typedMsAgo: 3000 })).toBe('idle')
    expect(classifyActivity({ ...base, quietMs: 60_000, typedMsAgo: null })).toBe('idle')
  })

  it('never wrote anything yet = busy (starting)', () => {
    expect(classifyActivity({ ...base, quietMs: null, typedMsAgo: null })).toBe('busy')
  })
})

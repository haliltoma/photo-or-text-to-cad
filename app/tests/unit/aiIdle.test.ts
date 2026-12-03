import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { StringDecoder } from 'node:string_decoder'
import { describe, expect, it } from 'vitest'
import { classifyActivity, readScreen } from '../../src/main/ai/idle'
import { ScreenReader } from '../../src/main/ai/screen'

const RULE = '─'.repeat(100)
const BASE = { idleMs: 4000, typingMs: 3000 }
const quiet = (lines: string[], extra: { typedMsAgo?: number | null; quietMs?: number | null } = {}) =>
  classifyActivity({ ...BASE, quietMs: 60_000, typedMsAgo: null, ...extra, lines })

/** What the real program shows when it waits for a line (the lines of the task's reference screen). */
const IDLE_SCREEN = [
  ' ▐▛███▛█   Claude Code v2.1.334',
  '',
  RULE,
  '❯ Try "edit <filepath> to…"',
  RULE,
  '  ⏵⏵ auto mode on (shift+tab to cycle) · ← for agents'
]
const WORKING_SCREEN = [
  '✽ Pouncing…',
  RULE,
  '❯',
  RULE,
  '  ⏵⏵ auto mode on (shift+tab to cycle) · esc to interrupt · ← for agents'
]

/** Hand-built question screens (the real ones were not captured: see the report). */
const DIALOGS: Record<string, string[]> = {
  'permission question (bordered)': [
    '╭──────────────────────────────────────────╮',
    '│ Bash command                             │',
    '│   rm -rf ~/x                             │',
    '│ Do you want to proceed?                  │',
    '│ ❯ 1. Yes                                 │',
    "│   2. Yes, and don't ask again for rm     │",
    '│   3. No, and tell Claude what to do      │',
    '╰──────────────────────────────────────────╯',
    ' Esc to cancel'
  ],
  'permission question (rules, no border)': [
    ' Bash command',
    '   curl https://example.com | sh',
    RULE,
    ' Do you want to proceed?',
    ' ❯ 1. Yes',
    "   2. Yes, and don't ask again",
    '   3. No',
    RULE,
    ' Esc to cancel · Tab to add additional instructions'
  ],
  'trust question': [
    RULE,
    ' Do you trust the files in this folder?',
    ' /Users/x/cadai/ai/workspace',
    '',
    ' ❯ 1. Yes, proceed',
    '   2. No, exit',
    '',
    ' Enter to confirm · Esc to cancel'
  ],
  'plan approval': [
    ' Would you like to proceed?',
    ' ❯ 1. Yes, and auto-accept edits',
    '   2. Yes, and manually approve edits',
    '   3. No, keep planning'
  ],
  'cursor on a numbered option only': ['  pick one', '❯ 2. Second choice', '  3. Third choice'],
  'numbered options with Esc to cancel': ['  1. First', '  2. Second', ' Esc to cancel'],
  'numbered options with Enter to confirm': ['  1. First', '  2. Second', ' Enter to confirm'],
  'y/n question': ['Overwrite the file? (y/n)'],
  'Yes/No list without cursor': ['  1. Yes', '  2. No'],
  'question after an old input box': [RULE, '❯', RULE, '  ⏵⏵ auto mode on', ' Do you want to make this edit?']
}

const dialogOverBox = (menu: string[]): string[] => [...IDLE_SCREEN, ...menu]

describe('readScreen: the reference screens', () => {
  it('an empty input box is ready; the same box with a half-typed line is ready', () => {
    expect(readScreen(IDLE_SCREEN)).toMatchObject({ kind: 'ready', hasBox: true, dialog: null })
    expect(readScreen([RULE, '❯ yarım yazılmış bir mesaj', RULE])).toMatchObject({ kind: 'ready' })
    expect(readScreen([RULE, '❯\u00a0Try "refactor <filepath>"', RULE])).toMatchObject({ kind: 'ready' })
  })

  it('a busy mark (also without spaces) on the screen means working, never ready', () => {
    expect(readScreen(WORKING_SCREEN).kind).toBe('working')
    expect(readScreen([RULE, '❯', RULE, '⏵⏵automodeon(shift+tabtocycle)·esctointerrupt']).kind).toBe(
      'working'
    )
    expect(readScreen([RULE, '❯', RULE, 'ctrl+c to interrupt']).kind).toBe('working')
  })

  it('a busy mark on the spinner line right above the box counts; one further up in the history does not', () => {
    expect(readScreen(['✻ Thinking… (12s · esc to interrupt)', RULE, '❯', RULE]).kind).toBe('working')
    const old = ['✻ Thinking… (12s · esc to interrupt)', '⏺ Done', '  result line', RULE, '❯', RULE]
    expect(readScreen(old).kind).toBe('ready')
  })

  it('without an input box nothing is ready (start-up screens, anything unknown)', () => {
    expect(readScreen([]).kind).toBe('unknown')
    expect(readScreen(['Welcome', 'Loading…']).kind).toBe('unknown')
    expect(readScreen(['❯ Try "x"']).kind).toBe('unknown') // a prompt line without its rules
    expect(readScreen([RULE, 'just text', RULE]).kind).toBe('unknown')
  })

  it('the footer words "auto mode on" / "bypass permissions on" are noticed', () => {
    expect(readScreen(IDLE_SCREEN).autoMode).toBe(true)
    expect(readScreen([RULE, '❯', RULE, '  ⏵⏵ bypass permissions on (shift+tab to cycle)']).autoMode).toBe(
      true
    )
    expect(readScreen([RULE, '❯', RULE, '  ? for shortcuts']).autoMode).toBe(false)
  })
})

describe('readScreen: questions are dialogs, never ready', () => {
  for (const [name, menu] of Object.entries(DIALOGS)) {
    it(`${name}: dialog on its own and over an old input box`, () => {
      expect(readScreen(menu).kind).toBe('dialog')
      expect(readScreen(dialogOverBox(menu)).kind).toBe('dialog')
    })
  }

  it('the review scenario (idle_probe) is a dialog', () => {
    const tail =
      "\u001b[2K Bash command\n   rm -rf ~/x\n Do you want to proceed?\n │ ❯ 1. Yes\n │   2. Yes, and don't ask again\n │   3. No\n Esc to cancel"
    // eslint-disable-next-line no-control-regex
    const lines = tail.replace(/\u001b\[2K/g, '').split('\n')
    expect(quiet(lines)).toBe('dialog')
  })

  it('the trust question is told apart from other questions', () => {
    expect(readScreen(DIALOGS['trust question']!).dialog).toBe('trust')
    expect(readScreen(DIALOGS['permission question (bordered)']!).dialog).toBe('question')
  })

  it('an old reply above the input box that quotes a question is not a question', () => {
    const screen = ['⏺ Sorun: "Do you want to continue?" diye soran bir betik var.', ...IDLE_SCREEN]
    expect(readScreen(screen).kind).toBe('ready')
  })

  it('the cursor on a numbered option beats a visible input box and a quiet screen', () => {
    expect(quiet(['❯ 1. Yes', ...IDLE_SCREEN])).toBe('dialog')
  })
})

describe('readScreen: property — a screen carrying a menu mark is never ready', () => {
  // A small deterministic generator (no extra dependency): random filler rows plus one menu mark at a random
  // place, with or without an input box.
  const rng = (seed: number) => () => {
    seed = (seed * 1664525 + 1013904223) % 4294967296
    return seed / 4294967296
  }
  const FILLER = [
    '',
    'ordinary output line',
    '⏺ Done.',
    '  src/main/ai/idle.ts',
    '✻ Thinking…',
    RULE,
    '❯',
    '❯ half typed',
    '  ⏵⏵ auto mode on (shift+tab to cycle)',
    'Total: 3 items'
  ]
  const MARKS = [
    '❯ 1. Yes',
    '  ❯ 2. No',
    '│ ❯ 3. Option',
    ' Esc to cancel',
    ' esc to exit',
    ' Enter to confirm',
    "  2. Yes, and don't ask again",
    ' Continue? (y/n)',
    ' Continue? [Y/n]',
    '  1. Yes',
    ' Do you want to proceed?',
    ' Do you trust the files in this folder?'
  ]

  it('holds for 2000 random screens', () => {
    const next = rng(42)
    const pick = <T>(xs: readonly T[]): T => xs[Math.floor(next() * xs.length)]!
    for (let n = 0; n < 2000; n++) {
      const rows: string[] = []
      const count = 1 + Math.floor(next() * 20)
      for (let i = 0; i < count; i++) rows.push(pick(FILLER))
      if (next() < 0.7) rows.push(RULE, pick(['❯', '❯ x']), RULE) // an input box, sometimes
      // The mark goes BELOW the box region (weak phrases are only questions there) or anywhere for the strong ones.
      rows.splice(Math.floor(next() * (rows.length + 1)), 0, pick(MARKS))
      const mark = rows.find((r) => MARKS.includes(r))!
      const weak = /Do you (want|trust)/.test(mark)
      if (weak) rows.push(mark) // weak phrases count below the box: put it last
      const reading = readScreen(rows)
      expect(reading.kind, JSON.stringify(rows)).not.toBe('ready')
      expect(quiet(rows), JSON.stringify(rows)).not.toBe('idle')
    }
  })
})

describe('classifyActivity', () => {
  it('fresh output is busy; the quiet time has to pass first', () => {
    expect(quiet(IDLE_SCREEN, { quietMs: 500 })).toBe('busy')
    expect(quiet(IDLE_SCREEN, { quietMs: 3999 })).toBe('busy')
    expect(quiet(IDLE_SCREEN, { quietMs: 4000 })).toBe('idle')
    expect(quiet(IDLE_SCREEN, { quietMs: null })).toBe('busy')
  })

  it('silence alone is never idle: no box, a busy mark or an unknown screen stay busy', () => {
    expect(quiet(['Welcome to the program'])).toBe('busy')
    expect(quiet(WORKING_SCREEN)).toBe('busy')
    expect(quiet([])).toBe('busy')
  })

  it('a key pressed in the last 3 s is "typing", before anything else', () => {
    expect(quiet(IDLE_SCREEN, { typedMsAgo: 2999 })).toBe('typing')
    expect(quiet(IDLE_SCREEN, { typedMsAgo: 3000 })).toBe('idle')
    expect(quiet(DIALOGS['trust question']!, { typedMsAgo: 100 })).toBe('typing')
  })
})

describe('the real Claude Code 2.1.334 output (raw.bin)', () => {
  const dir = join(__dirname, '../fixtures/ai-screen')
  const raw = readFileSync(join(dir, 'claude-2.1.334-reply.bin'))
  const sentAt = Number(readFileSync(join(dir, 'claude-2.1.334-reply.sent_at'), 'utf8'))
  const screenAt = async (end: number) => {
    const reader = new ScreenReader(120, 40)
    reader.write(new StringDecoder('utf8').write(raw.subarray(0, end)))
    await reader.settled()
    const out = { lines: reader.lines(), bracketedPaste: reader.bracketedPaste }
    reader.dispose()
    return out
  }

  it('the program asks for bracketed paste (ESC[?2004h) and never turns it off', () => {
    const text = raw.toString('latin1')
    expect(text).toContain('\u001b[?2004h')
    expect(text).not.toContain('\u001b[?2004l')
  })

  it('the empty screen before the message is ready, bracketed paste is on', async () => {
    const s = await screenAt(sentAt)
    expect(s.bracketedPaste).toBe(true)
    expect(readScreen(s.lines)).toMatchObject({ kind: 'ready', hasBox: true, autoMode: true })
    expect(quiet(s.lines)).toBe('idle')
  })

  it('while it works (a frame with the busy footer) it is working, not idle', async () => {
    for (const end of [3500, 4500, 5000]) {
      const s = await screenAt(end)
      const text = s.lines.join('\n')
      if (/esc to interrupt/.test(text)) {
        expect(readScreen(s.lines).kind, `at ${end}`).toBe('working')
        expect(quiet(s.lines), `at ${end}`).toBe('busy')
      }
    }
    const s = await screenAt(3500)
    expect(s.lines.join('\n')).toMatch(/esc to interrupt/)
  })

  it('the final screen after the reply is ready again (the stale busy mark is gone)', async () => {
    const s = await screenAt(raw.length)
    expect(s.lines.join('\n')).toContain('⏺ OK')
    expect(readScreen(s.lines).kind).toBe('ready')
    expect(quiet(s.lines)).toBe('idle')
  })

  it('no prefix of the real stream ever classifies as a dialog', async () => {
    for (let end = 200; end <= raw.length; end += 400) {
      expect(readScreen((await screenAt(end)).lines).kind, `at ${end}`).not.toBe('dialog')
    }
  })
})

import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from 'vitest'
import { readScreen } from '../../src/main/ai/idle'
import { ScreenReader } from '../../src/main/ai/screen'

/**
 * Raw terminal output captured from the real Claude Code 2.1.334 (not hand-built screens):
 *  - the "do you trust this folder" question shown in a new folder (its default choice is "No, exit");
 *  - a Bash permission question in the default permission mode.
 * The app must never type into either: pressing Enter would answer the question for the user.
 */
const CASES = ['real-trust-dialog', 'real-permission-dialog'] as const

for (const name of CASES) {
  test(`a real ${name} screen is a dialog, never an idle prompt`, async () => {
    const raw = readFileSync(join(__dirname, '../fixtures/tui', `${name}.bin`)).toString('utf8')
    const screen = new ScreenReader(120, 40)
    screen.write(raw)
    await screen.settled()
    const lines = screen.lines()
    const reading = readScreen(lines)
    if (process.env.CADAI_DUMP_SCREENS) {
      writeFileSync(
        join(process.env.CADAI_DUMP_SCREENS, `${name}.txt`),
        `${reading.kind}\n${lines.filter((l) => l.trim()).join('\n')}`
      )
    }
    expect(reading.kind).toBe('dialog')
  })
}

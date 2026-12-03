import { Terminal } from '@xterm/headless'

/**
 * A hidden copy of the AI program's terminal screen, kept by the main process.
 *
 * A terminal program redraws its screen with cursor moves, so the raw output is NOT the screen: the last bytes
 * of a finished reply do not even contain the input box. To know what is on screen (an input box, a permission
 * question, a "working" mark) the output is fed to a real terminal emulator and its visible rows are read.
 * Nothing here ever writes to the program; the emulator's own replies (device queries) are dropped.
 */
export class ScreenReader {
  private readonly term: Terminal
  private disposed = false

  constructor(cols: number, rows: number) {
    this.term = new Terminal({ cols, rows, scrollback: 0, allowProposedApi: true })
  }

  write(data: string): void {
    if (!this.disposed) this.term.write(data)
  }

  resize(cols: number, rows: number): void {
    if (!this.disposed) this.term.resize(cols, rows)
  }

  /** Resolves once everything written so far has been parsed (the emulator parses asynchronously). */
  settled(): Promise<void> {
    if (this.disposed) return Promise.resolve()
    return new Promise((resolve) => this.term.write('', resolve))
  }

  /** The visible rows, right-trimmed; a no-break space (the real program draws one after its prompt) is a space. */
  lines(): string[] {
    if (this.disposed) return []
    const buf = this.term.buffer.active
    const out: string[] = []
    for (let i = 0; i < this.term.rows; i++) {
      out.push((buf.getLine(i)?.translateToString(true) ?? '').replace(/\u00a0/g, ' ').replace(/\s+$/, ''))
    }
    return out
  }

  /** The program asked for bracketed paste (`ESC[?2004h`): pasted text is then delimited, never read as keys. */
  get bracketedPaste(): boolean {
    return !this.disposed && this.term.modes.bracketedPasteMode
  }

  dispose(): void {
    if (this.disposed) return
    this.disposed = true
    this.term.dispose()
  }
}

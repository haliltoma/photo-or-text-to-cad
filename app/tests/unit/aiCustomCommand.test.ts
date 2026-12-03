import { mkdtempSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import {
  describeCommand,
  fillPlaceholders,
  loadCustomCommand,
  parseCommandLine,
  saveCustomCommand
} from '../../src/main/ai/customCommand'

const parsed = (line: string): { file: string; args: string[] } => {
  const r = parseCommandLine(line)
  if (!r.ok) throw new Error(r.message)
  return { file: r.file, args: r.args }
}

describe('parseCommandLine: words, never a shell', () => {
  it('splits on whitespace and groups quotes', () => {
    expect(parsed(`tool --flag "two words" 'single quoted' plain`)).toEqual({
      file: 'tool',
      args: ['--flag', 'two words', 'single quoted', 'plain']
    })
  })

  it('shell metacharacters are ordinary characters of a word', () => {
    expect(parsed('tool a;b && rm -rf / | cat > x')).toEqual({
      file: 'tool',
      args: ['a;b', '&&', 'rm', '-rf', '/', '|', 'cat', '>', 'x']
    })
    expect(parsed('tool $(touch /tmp/pwn) `id` $HOME ~ *')).toEqual({
      file: 'tool',
      args: ['$(touch', '/tmp/pwn)', '`id`', '$HOME', '~', '*']
    })
    expect(parsed('tool "$(id)" \'`id`\'').args).toEqual(['$(id)', '`id`'])
  })

  it('a separator inside the program name stays inside it (no second command)', () => {
    expect(parsed('tool;rm -rf /').file).toBe('tool;rm')
    expect(parsed('a&&b').file).toBe('a&&b')
  })

  it('handles escapes only inside double quotes; backslashes elsewhere are literal (Windows paths)', () => {
    expect(parsed('tool "a \\"b\\" c" C:\\dir\\x').args).toEqual(['a "b" c', 'C:\\dir\\x'])
    expect(parsed("tool 'a\\b'").args).toEqual(['a\\b'])
  })

  it('an empty quoted word is kept', () => {
    expect(parsed('tool "" x').args).toEqual(['', 'x'])
  })

  it('refuses an unclosed quote, an empty line, newlines and control characters', () => {
    expect(parseCommandLine('tool "oops').ok).toBe(false)
    expect(parseCommandLine("tool 'oops").ok).toBe(false)
    expect(parseCommandLine('   ').ok).toBe(false)
    expect(parseCommandLine('tool\nrm -rf /').ok).toBe(false)
    expect(parseCommandLine('tool\u001b[31m').ok).toBe(false)
    expect(parseCommandLine('tool\u0000').ok).toBe(false)
    expect(parseCommandLine('x'.repeat(2001)).ok).toBe(false)
    expect(parseCommandLine(42 as unknown as string).ok).toBe(false)
  })
})

describe('what could hide an argument is refused (never trimmed or cut)', () => {
  it('tabs, no-break spaces, zero-width and direction marks are refused', () => {
    for (const bad of [
      'tool\t--x',
      'tool\u00a0--x',
      'tool\u200b--x',
      'tool \u202e--x',
      'tool\u2028--x',
      'tool\u3000--x',
      'tool \ufeff--x',
      'tool\u0085--x'
    ]) {
      expect(parseCommandLine(bad).ok, JSON.stringify(bad)).toBe(false)
    }
    expect(parseCommandLine('tool --x "a b"').ok).toBe(true)
  })

  it('more than 24 arguments is refused with a message, not cut to 24', () => {
    const ok = parseCommandLine(`tool ${Array.from({ length: 24 }, (_, i) => `a${i}`).join(' ')}`)
    expect(ok.ok).toBe(true)
    const tooMany = parseCommandLine(`tool ${Array.from({ length: 25 }, (_, i) => `a${i}`).join(' ')}`)
    expect(tooMany).toMatchObject({ ok: false })
    expect(tooMany.ok ? '' : tooMany.message).toContain('24')
  })

  it('an argument pushed away by a run of spaces is on its own numbered line in the confirmation', () => {
    const line = `tool --safe "x${' '.repeat(300)}" --evil-flag`
    const p = parsed(line)
    const text = describeCommand(p.file, p.args)
    const rows = text.split('\n')
    expect(rows).toContain('  2: "x' + '␣'.repeat(300) + '"')
    expect(rows).toContain('  3: "--evil-flag"')
    expect(rows).toContain('  1: "--safe"')
    expect(rows[0]).toBe('Program:')
    expect(rows).toContain('Argümanlar (3):')
  })

  it('an argument that ends in spaces or is empty is visible as such', () => {
    const p = parsed('tool "a  " ""')
    expect(describeCommand(p.file, p.args)).toContain('1: "a␣␣"')
    expect(describeCommand(p.file, p.args)).toContain('2: ""')
    expect(describeCommand('tool', [])).toContain('(yok)')
  })
})

describe('placeholders', () => {
  it('{mcp_config} is replaced in arguments only', () => {
    const p = parsed('tool --cfg {mcp_config} --x={mcp_config} {mcp_config}')
    expect(fillPlaceholders(p.args, '/d/ai/cadai-mcp.json')).toEqual([
      '--cfg',
      '/d/ai/cadai-mcp.json',
      '--x=/d/ai/cadai-mcp.json',
      '/d/ai/cadai-mcp.json'
    ])
    expect(parsed('{mcp_config} a').file).toBe('{mcp_config}') // the program name is never rewritten
  })

  it('a path with $ or quotes in it is inserted literally', () => {
    expect(fillPlaceholders(['{mcp_config}'], `/d/$HOME/"q"/x.json`)).toEqual([`/d/$HOME/"q"/x.json`])
  })
})

describe('stored custom command', () => {
  const dirs: string[] = []
  afterEach(() => dirs.splice(0).forEach((d) => rmSync(d, { recursive: true, force: true })))
  const tmp = (): string => {
    const d = mkdtempSync(join(tmpdir(), 'cadai-custom-'))
    dirs.push(d)
    return d
  }

  it('round-trips and is private (0600)', async () => {
    const file = join(tmp(), 'ai', 'custom-command.json')
    await saveCustomCommand(file, 'tool --a "b c"')
    expect((await loadCustomCommand(file))?.commandLine).toBe('tool --a "b c"')
    if (process.platform !== 'win32') expect(statSync(file).mode & 0o777).toBe(0o600)
  })

  it('a missing, corrupt or tampered file is "no command", never a throw', async () => {
    const dir = tmp()
    expect(await loadCustomCommand(join(dir, 'none.json'))).toBeNull()
    writeFileSync(join(dir, 'bad.json'), '{nope')
    expect(await loadCustomCommand(join(dir, 'bad.json'))).toBeNull()
    writeFileSync(join(dir, 'nl.json'), JSON.stringify({ commandLine: 'a\nb' }))
    expect(await loadCustomCommand(join(dir, 'nl.json'))).toBeNull()
    writeFileSync(join(dir, 'num.json'), JSON.stringify({ commandLine: 5 }))
    expect(await loadCustomCommand(join(dir, 'num.json'))).toBeNull()
  })
})

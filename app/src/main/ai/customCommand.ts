import { mkdir, readFile, rename, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'
import { AI_LIMITS } from '../../shared/aiSession'

/** Placeholder in a custom command that is replaced by the path of the app's MCP configuration file. */
export const MCP_PLACEHOLDER = '{mcp_config}'

export type ParsedCommand = { ok: true; file: string; args: string[] } | { ok: false; message: string }

/**
 * Splits a command line into words WITHOUT any shell interpretation. Whitespace separates words;
 * '...' and "..." group words (inside "..." only \" and \\ are escapes); a backslash elsewhere is
 * literal (Windows paths). `;`, `&&`, `|`, `$(...)`, backticks, `~`, `*` and `$VAR` are ordinary
 * characters: the result goes to the pty as an argument array, so nothing ever expands them.
 */
export function parseCommandLine(line: string): ParsedCommand {
  if (typeof line !== 'string') return { ok: false, message: 'Komut metin olmalı.' }
  if (line.length > AI_LIMITS.commandChars) return { ok: false, message: 'Komut çok uzun.' }
  if (hasHiddenChar(line)) {
    return {
      ok: false,
      message: 'Komut tek satır olmalı; sekme, denetim karakteri ve görünmeyen karakterler olmamalı.'
    }
  }
  const words: string[] = []
  let current = ''
  let inWord = false
  let quote: '"' | "'" | null = null
  for (let i = 0; i < line.length; i++) {
    const ch = line[i]!
    if (quote === "'") {
      if (ch === "'") quote = null
      else current += ch
    } else if (quote === '"') {
      if (ch === '"') quote = null
      else if (ch === '\\' && (line[i + 1] === '"' || line[i + 1] === '\\')) current += line[++i]
      else current += ch
    } else if (ch === '"' || ch === "'") {
      quote = ch
      inWord = true
    } else if (ch === ' ' || ch === '\t') {
      if (inWord) {
        words.push(current)
        current = ''
        inWord = false
      }
    } else {
      current += ch
      inWord = true
    }
  }
  if (quote) return { ok: false, message: 'Kapanmamış tırnak var.' }
  if (inWord) words.push(current)
  const [file, ...args] = words
  if (!file) return { ok: false, message: 'Komut boş.' }
  if (args.length > AI_LIMITS.commandArgs) {
    return { ok: false, message: `Komutta en fazla ${AI_LIMITS.commandArgs} argüman olabilir.` }
  }
  return { ok: true, file, args }
}

/**
 * Anything that could hide where an argument starts or ends is refused: control characters (tabs and line breaks
 * included; the only separator is the plain space), no-break and other exotic spaces, zero-width and
 * direction-changing characters.
 */
const HIDDEN_CHAR_RE =
  // eslint-disable-next-line no-control-regex
  /[\u0000-\u001f\u007f-\u009f\u00a0\u00ad\u061c\u115f\u1160\u180e\u2000-\u200f\u2028-\u202f\u205f-\u206f\u3000\u3164\ufeff\uffa0\ufff9-\ufffb]/
function hasHiddenChar(text: string): boolean {
  return HIDDEN_CHAR_RE.test(text)
}

/**
 * The text of the confirmation: the program and EVERY argument on a line of its own, in quotes, with spaces
 * drawn as "␣", so nothing can be pushed out of sight by padding and an argument that ends in spaces shows it.
 */
export function describeCommand(file: string, args: readonly string[]): string {
  const show = (word: string): string => JSON.stringify(word).replace(/ /g, '␣')
  const lines = [`Program:`, `  ${show(file)}`, '', `Argümanlar (${args.length}):`]
  if (args.length === 0) lines.push('  (yok)')
  args.forEach((a, i) => lines.push(`  ${i + 1}: ${show(a)}`))
  return lines.join('\n')
}

/** Replaces the placeholder inside each argument (never in the program name). */
export function fillPlaceholders(args: readonly string[], mcpConfigPath: string): string[] {
  return args.map((a) => a.split(MCP_PLACEHOLDER).join(mcpConfigPath))
}

export interface StoredCommand {
  commandLine: string
  savedAt: string
}

export async function loadCustomCommand(file: string): Promise<StoredCommand | null> {
  try {
    const raw: unknown = JSON.parse(await readFile(file, 'utf8'))
    if (typeof raw !== 'object' || raw === null) return null
    const { commandLine, savedAt } = raw as Record<string, unknown>
    if (typeof commandLine !== 'string' || !parseCommandLine(commandLine).ok) return null
    return { commandLine, savedAt: typeof savedAt === 'string' ? savedAt : '' }
  } catch {
    return null
  }
}

export async function saveCustomCommand(file: string, commandLine: string): Promise<void> {
  await mkdir(dirname(file), { recursive: true, mode: 0o700 })
  const tmp = `${file}.${process.pid}.tmp`
  await writeFile(tmp, JSON.stringify({ commandLine, savedAt: new Date().toISOString() }, null, 2) + '\n', {
    mode: 0o600
  })
  await rename(tmp, file)
}

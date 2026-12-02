import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import {
  ALLOWED_TOOLS_RULE,
  APP_CONTEXT,
  type ProgramCapabilities,
  buildClientArgs,
  parseHelpFlags,
  parseVersion
} from '../../src/main/ai/launchArgs'

/** The real `--help` output of the installed program (2.1.334), captured on this machine. */
const REAL_HELP = readFileSync(join(__dirname, '../fixtures/ai-help-2.1.334.txt'), 'utf8')

const caps = (flags: string[], version: string | null = '2.1.334'): ProgramCapabilities => ({
  version,
  flags: new Set(flags)
})
const ALL = caps(['--mcp-config', '--allowedTools', '--append-system-prompt', '--strict-mcp-config'])
const REAL: ProgramCapabilities = { version: '2.1.334', flags: parseHelpFlags(REAL_HELP) }
const CFG = '/data/ai/cadai-mcp.json'

describe('parseVersion', () => {
  it('reads the number out of the real --version line', () => {
    expect(parseVersion('2.1.334 (Claude Code)\n')).toBe('2.1.334')
    expect(parseVersion('v1.2.3-beta.1')).toBe('1.2.3-beta.1')
  })
  it('gives null for anything else', () => {
    expect(parseVersion('')).toBeNull()
    expect(parseVersion('command not found')).toBeNull()
  })
})

describe('parseHelpFlags (real --help fixture)', () => {
  const flags = parseHelpFlags(REAL_HELP)

  it('finds the flags the app needs, including the alias form', () => {
    for (const f of [
      '--mcp-config',
      '--allowedTools',
      '--allowed-tools',
      '--append-system-prompt',
      '--strict-mcp-config'
    ]) {
      expect(flags.has(f), f).toBe(true)
    }
    expect(flags.has('--print')).toBe(true)
    expect(flags.has('--version')).toBe(true)
  })

  it('does not take words from descriptions of other options as flags', () => {
    // "--append-system-prompt[-file]" is only mentioned inside the text of another option
    expect(flags.has('--append-system-prompt-file')).toBe(false)
    expect(flags.has('--print')).toBe(true)
    expect(flags.size).toBeGreaterThan(40)
  })

  it('a help text without the flag does not list it', () => {
    const old = REAL_HELP.split('\n')
      .filter((l) => !/^ {2}--mcp-config/.test(l) && !/^\s+(Load MCP servers|strings \(space)/.test(l))
      .join('\n')
    expect(parseHelpFlags(old).has('--mcp-config')).toBe(false)
    expect(parseHelpFlags(old).has('--allowedTools')).toBe(true)
  })
})

describe('buildClientArgs', () => {
  it('puts the first message BEFORE the variable-length flags', () => {
    const { args, warnings } = buildClientArgs({
      initialPrompt: '60 x 40 plaka yap',
      mcpConfigPath: CFG,
      capabilities: ALL
    })
    expect(args).toEqual([
      '60 x 40 plaka yap',
      '--mcp-config',
      CFG,
      '--allowedTools',
      ALLOWED_TOOLS_RULE,
      '--append-system-prompt',
      APP_CONTEXT
    ])
    expect(warnings).toEqual([])
  })

  it('keeps spaces, quotes and newlines of the message as ONE argument', () => {
    const msg = `a "quoted" 'word'\nsecond line; $(touch x) \`id\` && rm -rf /`
    const { args } = buildClientArgs({ initialPrompt: msg, mcpConfigPath: CFG, capabilities: ALL })
    expect(args[0]).toBe(msg)
    expect(args.filter((a) => a === msg)).toHaveLength(1)
  })

  it('a message starting with -- goes after a terminator, behind the flags', () => {
    const { args } = buildClientArgs({ initialPrompt: '--help me', mcpConfigPath: CFG, capabilities: ALL })
    expect(args.slice(-2)).toEqual(['--', '--help me'])
    expect(args[0]).toBe('--mcp-config')
    // the flag right before the terminator takes exactly one value
    expect(args[args.length - 3]).toBe(APP_CONTEXT)
    expect(args[args.length - 4]).toBe('--append-system-prompt')
  })

  it('without a message there is no positional argument at all', () => {
    const { args } = buildClientArgs({ mcpConfigPath: CFG, capabilities: ALL })
    expect(args[0]).toBe('--mcp-config')
    expect(args).not.toContain('--')
  })

  it('leaves out a flag the version does not know, with a warning for each', () => {
    const { args, warnings } = buildClientArgs({
      initialPrompt: 'merhaba',
      mcpConfigPath: CFG,
      capabilities: caps(['--mcp-config'])
    })
    expect(args).toEqual(['merhaba', '--mcp-config', CFG])
    expect(warnings).toHaveLength(2)
    expect(warnings.join(' ')).toContain('--allowedTools')
    expect(warnings.join(' ')).toContain('--append-system-prompt')
  })

  it('without --mcp-config the program still starts, with an honest warning', () => {
    const { args, warnings } = buildClientArgs({ mcpConfigPath: CFG, capabilities: caps([]) })
    expect(args).toEqual([])
    expect(warnings[0]).toContain('--mcp-config')
  })

  it('lean mode adds --strict-mcp-config and --disable-slash-commands; without it neither is added', () => {
    const plain = buildClientArgs({ mcpConfigPath: CFG, capabilities: REAL }).args
    expect(plain).not.toContain('--strict-mcp-config')
    expect(plain).not.toContain('--disable-slash-commands')
    const lean = buildClientArgs({ mcpConfigPath: CFG, capabilities: REAL, lean: true })
    expect(lean.args).toContain('--strict-mcp-config')
    expect(lean.args).toContain('--disable-slash-commands')
    expect(lean.warnings).toEqual([])
  })

  it('lean mode uses only flags the real --help lists, and nothing that could break login or model routing', () => {
    const { args } = buildClientArgs({
      initialPrompt: 'x',
      mcpConfigPath: CFG,
      capabilities: REAL,
      lean: true
    })
    const flagsUsed = args.filter((a) => a.startsWith('--'))
    for (const f of flagsUsed) expect(REAL.flags.has(f), f).toBe(true)
    // --bare skips OAuth/keychain, --setting-sources/--settings can drop the user's routing (settings env), --tools removes tools
    for (const f of ['--bare', '--setting-sources', '--settings', '--tools', '--disallowedTools', '--model'])
      expect(flagsUsed, f).not.toContain(f)
  })

  it('lean mode leaves a flag out, with a warning, when the program does not list it', () => {
    const old = caps(['--mcp-config', '--allowedTools', '--append-system-prompt'])
    const { args, warnings } = buildClientArgs({ mcpConfigPath: CFG, capabilities: old, lean: true })
    expect(args).not.toContain('--strict-mcp-config')
    expect(args).not.toContain('--disable-slash-commands')
    expect(warnings.join(' ')).toContain('--strict-mcp-config')
    expect(warnings.join(' ')).toContain('--disable-slash-commands')
  })

  it('the context tells the AI to use line view and not to poll', () => {
    expect(APP_CONTEXT).toContain('`line view`')
    expect(APP_CONTEXT).toContain('do not read image files from disk')
    expect(APP_CONTEXT).toContain('Do not poll')
    expect(APP_CONTEXT).toContain('the app will tell you when it is your turn')
  })

  it('never opens up other tools or permission modes; the context is short English', () => {
    const { args } = buildClientArgs({ initialPrompt: 'x', mcpConfigPath: CFG, capabilities: ALL })
    expect(args.join(' ')).not.toMatch(/dangerously|bypass|--permission-mode|Bash|--bare/)
    expect(ALLOWED_TOOLS_RULE).toBe('mcp__cadai__*')
    expect(APP_CONTEXT.length).toBeLessThanOrEqual(600)
    expect(APP_CONTEXT).toContain('project guide topic=workflow')
  })
})

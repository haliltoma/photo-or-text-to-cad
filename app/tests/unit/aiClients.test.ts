import { execFileSync } from 'node:child_process'
import { describe, expect, it } from 'vitest'
import {
  CLIENT_IDS,
  CLIENT_NAMES,
  type McpLaunch,
  SERVER_NAME,
  SOURCES,
  UNVERIFIED_CLIENTS,
  buildGuide,
  shellLine,
  shellQuote,
  tomlString
} from '../../src/shared/aiClients'

const CORE = '/opt/cadai-maker/core'
const launch = (over: Partial<McpLaunch> = {}): McpLaunch => ({
  coreDir: CORE,
  command: 'uv',
  args: ['run', '--directory', CORE, 'python', '-m', 'cadai_core.mcp'],
  coreFound: true,
  dataDir: null,
  platform: 'posix',
  ...over
})

/** What a POSIX shell really hands to a program for this command line (one argument per entry). */
function shellArgv(line: string): string[] {
  const out = execFileSync('sh', ['-c', `for a in ${line}; do printf '%s\\0' "$a"; done`], {
    encoding: 'utf8'
  })
  return out.split('\0').slice(0, -1)
}

const WEIRD_CORE = `/Users/Jane Doe/it's "quoted" $HOME \`x\` ; rm -rf *\\core`
const weird = (): McpLaunch =>
  launch({
    coreDir: WEIRD_CORE,
    dataDir: `/data dir/it's`,
    args: ['run', '--directory', WEIRD_CORE, 'python', '-m', 'cadai_core.mcp', '--data-dir', `/data dir/it's`]
  })

describe('shell quoting', () => {
  it('leaves plain words alone and quotes everything else', () => {
    expect(shellQuote('uv')).toBe('uv')
    expect(shellQuote('--directory')).toBe('--directory')
    expect(shellQuote(CORE)).toBe(CORE)
    expect(shellQuote('/a b/c')).toBe(`'/a b/c'`)
    expect(shellQuote('')).toBe(`''`)
    expect(shellQuote(`it's`)).toBe(`'it'\\''s'`)
  })

  it('round-trips hostile words through a real shell', () => {
    const words = [
      'plain',
      'a b',
      `it's`,
      '"dq"',
      '$HOME',
      '`x`',
      'a;b',
      '*',
      'tab\there',
      'ü ğ ş',
      '\\back',
      ''
    ]
    expect(shellArgv(shellLine(words))).toEqual(words)
  })

  it('uses double quotes on Windows', () => {
    expect(shellQuote('C:\\Program Files\\core', 'win32')).toBe('"C:\\Program Files\\core"')
    expect(shellQuote('C:\\core', 'win32')).toBe('C:\\core')
    expect(shellQuote('say "hi"', 'win32')).toBe('"say \\"hi\\""')
  })

  it('escapes TOML basic strings', () => {
    expect(tomlString('a"b\\c\nd')).toBe('"a\\"b\\\\c\\nd"')
    expect(tomlString('/plain/path')).toBe('"/plain/path"')
  })
})

describe('guides', () => {
  it('has a guide for every listed client, with 2-4 steps and at least one block', () => {
    for (const id of CLIENT_IDS) {
      const g = buildGuide(id, launch())
      expect(g.name, id).toBe(CLIENT_NAMES[id])
      expect(g.steps.length, id).toBeGreaterThanOrEqual(2)
      expect(g.steps.length, id).toBeLessThanOrEqual(4)
      expect(g.blocks.length, id).toBeGreaterThan(0)
      for (const b of g.blocks) expect(b.text, `${id}/${b.id}`).toContain(CORE)
    }
  })

  it('every client has a source: https, dated, with its own title', () => {
    for (const id of [...CLIENT_IDS, 'alt-model']) {
      const s = SOURCES[id]
      expect(s, id).toBeDefined()
      expect(s!.url, id).toMatch(/^https:\/\/[^\s]+$/)
      expect(s!.checkedAt, id).toMatch(/^\d{4}-\d{2}-\d{2}$/)
      expect(s!.title.length, id).toBeGreaterThan(5)
    }
  })

  it('does not write syntax for a client it could not verify', () => {
    expect(UNVERIFIED_CLIENTS.map((c) => c.name)).toContain('Cursor')
    expect(CLIENT_IDS.map((id) => CLIENT_NAMES[id])).not.toContain('Cursor')
  })

  it('Claude Code: claude mcp add with -- before the server command', () => {
    const [cmd] = buildGuide('claude-code', launch()).blocks
    expect(cmd!.text).toBe(
      `claude mcp add --transport stdio --scope user ${SERVER_NAME} -- uv run --directory ${CORE} python -m cadai_core.mcp`
    )
  })

  it('Claude Code: project .mcp.json is mcpServers with command and args (no type: stdio is the default)', () => {
    const mcpJson = buildGuide('claude-code', launch()).blocks.find((b) => b.id === 'mcp-json')!
    expect(JSON.parse(mcpJson.text)).toEqual({
      mcpServers: { cadai: { command: 'uv', args: launch().args } }
    })
  })

  it('Claude Desktop, Gemini CLI, generic: mcpServers JSON', () => {
    for (const id of ['claude-desktop', 'gemini', 'generic'] as const) {
      const b = buildGuide(id, launch()).blocks[0]!
      expect(JSON.parse(b.text), id).toEqual({
        mcpServers: { cadai: { command: 'uv', args: launch().args } }
      })
    }
  })

  it('Codex: codex mcp add, and the equivalent config.toml table', () => {
    const g = buildGuide('codex', launch())
    expect(g.blocks[0]!.text).toBe(
      `codex mcp add cadai -- uv run --directory ${CORE} python -m cadai_core.mcp`
    )
    expect(g.blocks[1]!.text).toBe(
      `[mcp_servers.cadai]\ncommand = "uv"\nargs = ["run", "--directory", "${CORE}", "python", "-m", "cadai_core.mcp"]`
    )
  })

  it('VS Code: "servers" key with type stdio, and code --add-mcp with the same JSON', () => {
    const g = buildGuide('vscode', launch())
    const file = JSON.parse(g.blocks.find((b) => b.id === 'mcp-json')!.text) as Record<string, unknown>
    expect(file).toEqual({
      servers: { cadai: { type: 'stdio', command: 'uv', args: launch().args } }
    })
    expect(file).not.toHaveProperty('mcpServers')
    const argv = shellArgv(g.blocks.find((b) => b.id === 'command')!.text.replace(/^code /, ''))
    expect(argv[0]).toBe('--add-mcp')
    expect(JSON.parse(argv[1]!)).toEqual({ name: 'cadai', type: 'stdio', command: 'uv', args: launch().args })
  })

  it('Zed: context_servers; Cline: mcpServers with the Cline fields', () => {
    expect(JSON.parse(buildGuide('zed', launch()).blocks[0]!.text)).toEqual({
      context_servers: { cadai: { command: 'uv', args: launch().args, env: {} } }
    })
    expect(JSON.parse(buildGuide('cline', launch()).blocks[0]!.text)).toEqual({
      mcpServers: { cadai: { command: 'uv', args: launch().args, env: {}, disabled: false, autoApprove: [] } }
    })
  })

  it('with CADAI_DATA_DIR the same --data-dir reaches every client block', () => {
    const l = launch({
      dataDir: '/var/cadai data',
      args: [...launch().args, '--data-dir', '/var/cadai data']
    })
    for (const id of CLIENT_IDS) {
      for (const b of buildGuide(id, l).blocks) {
        expect(b.text, `${id}/${b.id}`).toContain('--data-dir')
        expect(b.text, `${id}/${b.id}`).toContain('/var/cadai data')
      }
    }
    for (const id of CLIENT_IDS) {
      for (const b of buildGuide(id, launch()).blocks)
        expect(b.text, `${id}/${b.id}`).not.toContain('--data-dir')
    }
  })

  it('shell blocks survive a path with spaces and special characters (real shell round trip)', () => {
    const l = weird()
    const claude = buildGuide('claude-code', l).blocks[0]!
    expect(shellArgv(claude.text)).toEqual([
      'claude',
      'mcp',
      'add',
      '--transport',
      'stdio',
      '--scope',
      'user',
      'cadai',
      '--',
      'uv',
      ...l.args
    ])
    const codex = buildGuide('codex', l).blocks[0]!
    expect(shellArgv(codex.text)).toEqual(['codex', 'mcp', 'add', 'cadai', '--', 'uv', ...l.args])
    const generic = buildGuide('generic', l).blocks.find((b) => b.id === 'argv')!
    expect(shellArgv(generic.text)).toEqual(['uv', ...l.args])
  })

  it('JSON and TOML blocks escape the same path on their own terms', () => {
    const l = weird()
    for (const id of ['claude-desktop', 'gemini', 'generic', 'cline'] as const) {
      const parsed = JSON.parse(buildGuide(id, l).blocks[0]!.text)
      expect(parsed.mcpServers.cadai.args, id).toEqual(l.args)
    }
    // JSON escapes the quotes and backslashes; the shell quoting must not leak into it.
    const json = buildGuide('claude-desktop', l).blocks[0]!.text
    expect(json).toContain('\\"quoted\\"')
    expect(json).not.toContain(`'\\''`)
    const toml = buildGuide('codex', l).blocks[1]!.text
    expect(toml).toContain('\\"quoted\\"')
    expect(toml).toContain('\\\\core')
    expect(toml).not.toContain(`'\\''`)
  })

  it('Windows launch quotes with double quotes in shell blocks only', () => {
    const l = launch({
      platform: 'win32',
      coreDir: 'C:\\Users\\Jane Doe\\core',
      args: ['run', '--directory', 'C:\\Users\\Jane Doe\\core', 'python', '-m', 'cadai_core.mcp']
    })
    expect(buildGuide('claude-code', l).blocks[0]!.text).toContain('--directory "C:\\Users\\Jane Doe\\core"')
    const json = JSON.parse(buildGuide('claude-desktop', l).blocks[0]!.text)
    expect(json.mcpServers.cadai.args[2]).toBe('C:\\Users\\Jane Doe\\core')
  })
})

import { mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { FinderDeps } from '../../src/main/ai/binaryFinder'
import { AiService, sessionEnv } from '../../src/main/ai/service'
import { AiSessionManager, type LaunchSpec, type PtyLike } from '../../src/main/ai/sessionManager'
import { resolveMcpLaunch } from '../../src/main/mcpLaunch'

const HELP = readFileSync(join(__dirname, '../fixtures/ai-help-2.1.334.txt'), 'utf8')
const dirs: string[] = []
afterEach(() => dirs.splice(0).forEach((d) => rmSync(d, { recursive: true, force: true })))

class Pty implements PtyLike {
  pid = 1
  onData(): void {}
  onExit(): void {}
  write(): void {}
  resize(): void {}
  kill(): void {}
}

function setup(
  over: {
    files?: string[]
    env?: NodeJS.ProcessEnv
    help?: string
    confirm?: boolean
    platform?: NodeJS.Platform
    now?: () => number
  } = {}
) {
  const dataDir = mkdtempSync(join(tmpdir(), 'cadai-aisvc-'))
  dirs.push(dataDir)
  const workspace = mkdtempSync(join(tmpdir(), 'cadai-aiwork-'))
  dirs.push(workspace)
  const files = new Set(over.files ?? ['/bin/aibin', '/opt/bin/uv'])
  const spawned: LaunchSpec[] = []
  const manager = new AiSessionManager({
    spawnPty: (spec) => {
      spawned.push(spec)
      return new Pty()
    },
    killGroup: () => {},
    emitData: () => {},
    emitExit: () => {}
  })
  const env: NodeJS.ProcessEnv = {
    PATH: '/bin:/opt/bin',
    HOME: '/home/u',
    CADAI_AI_WORKSPACE: workspace,
    ...over.env
  }
  const finder: FinderDeps = {
    env,
    platform: over.platform ?? 'darwin',
    home: '/home/u',
    isExecutable: (p) => files.has(p),
    loginShellLookup: async () => null
  }
  const run = vi.fn(async (_file: string, args: string[]) =>
    args[0] === '--version' ? '2.1.334 (Tool)\n' : (over.help ?? HELP)
  )
  const confirmCustom = vi.fn(async (_line: string) => over.confirm ?? true)
  const service = new AiService({
    env,
    dataDir,
    finder,
    manager,
    mcpLaunch: () => resolveMcpLaunch('/work/app', { CADAI_DATA_DIR: dataDir }, 'darwin', () => true),
    run,
    confirmCustom,
    now: over.now
  })
  return { service, manager, spawned, dataDir, workspace, run, confirmCustom, env }
}

// The program is pointed at a fake binary the way the end-to-end tests do: CADAI_AI_BIN.
const WITH_BIN = { CADAI_AI_BIN: '/bin/aibin' }

describe('status', () => {
  it('a missing program is "not found" with the way to install it, not an error', async () => {
    const { service } = setup({ files: [] })
    const st = await service.status()
    expect(st.clients[0]).toMatchObject({
      id: 'claude-code',
      available: false,
      detail: null,
      installSourceId: 'claude-code-setup'
    })
    expect(st.session).toBeNull()
  })

  it('CADAI_AI_BIN is authoritative: a path that is not there means "not found", never another program', async () => {
    const { service } = setup({
      env: { CADAI_AI_BIN: '/nope/aibin' },
      files: ['/bin/aibin', '/usr/bin/claude']
    })
    expect((await service.status()).clients[0]).toMatchObject({ available: false })
    expect(await service.start({ client: 'claude-code' })).toMatchObject({ ok: false, code: 'unavailable' })
  })

  it('a found program reports its version and what it lacks', async () => {
    const { service } = setup({ env: WITH_BIN })
    const st = await service.status()
    expect(st.clients[0]).toMatchObject({
      available: true,
      detail: '2.1.334',
      path: '/bin/aibin',
      warnings: []
    })
    const old = setup({ env: WITH_BIN, help: '  --mcp-config <c...>   x\n' })
    const st2 = await old.service.status()
    expect(st2.clients[0]!.warnings.join(' ')).toContain('--allowedTools')
  })

  it('asks the program for --version/--help once per file version, not on every status call', async () => {
    const { service, run } = setup({ env: WITH_BIN })
    await service.status()
    await service.status()
    expect(run).toHaveBeenCalledTimes(2) // --version and --help, once
  })

  it('the custom command is unavailable until one is saved', async () => {
    const { service } = setup({ env: WITH_BIN })
    expect((await service.status()).clients[1]).toMatchObject({ id: 'custom', available: false })
  })
})

describe('start (embedded client)', () => {
  it('builds the launch: program, args, workspace, environment', async () => {
    const { service, spawned, workspace, dataDir } = setup({
      env: {
        ...WITH_BIN,
        ANTHROPIC_BASE_URL: 'https://glm.example/api',
        CLAUDECODE: '1',
        CLAUDE_CODE_SESSION_ID: 'abc',
        ELECTRON_RUN_AS_NODE: '1',
        SOME_SECRET_OF_USER: 'keep'
      }
    })
    const r = await service.start({ client: 'claude-code', initialPrompt: 'Bir plaka yap' })
    expect(r.ok).toBe(true)
    const spec = spawned[0]!
    expect(spec.file).toBe('/bin/aibin')
    expect(spec.cwd).toBe(workspace)
    expect(spec.cwd.startsWith(dataDir)).toBe(false) // not next to the daemon's door file
    expect(spec.args).not.toContain('--add-dir') // the data folder is never opened to the program
    expect(spec.args.join(' ')).not.toContain('daemon.json')
    expect(spec.args[0]).toBe('Bir plaka yap')
    expect(spec.args).toContain('--mcp-config')
    expect(spec.args[spec.args.indexOf('--mcp-config') + 1]).toBe(join(dataDir, 'ai', 'cadai-mcp.json'))
    expect(spec.args[spec.args.indexOf('--allowedTools') + 1]).toBe('mcp__cadai__*')
    // the user's own environment is kept (login, model routing) ...
    expect(spec.env.ANTHROPIC_BASE_URL).toBe('https://glm.example/api')
    expect(spec.env.SOME_SECRET_OF_USER).toBe('keep')
    expect(spec.env.TERM).toBe('xterm-256color')
    // ... except the marks of a PARENT session, and Electron's own switch
    expect(spec.env.CLAUDECODE).toBeUndefined()
    expect(spec.env.CLAUDE_CODE_SESSION_ID).toBeUndefined()
    expect(spec.env.ELECTRON_RUN_AS_NODE).toBeUndefined()
    // nothing of the app's own secrets (the daemon token never lives in the environment)
    expect(Object.keys(spec.env).filter((k) => /^CADAI_.*TOKEN/i.test(k))).toEqual([])
  })

  it('writes the MCP file with the data dir the app uses, uv resolved to an absolute path', async () => {
    const { service, dataDir } = setup({ env: WITH_BIN })
    await service.start({ client: 'claude-code' })
    const file = join(dataDir, 'ai', 'cadai-mcp.json')
    const cfg = JSON.parse(readFileSync(file, 'utf8')) as {
      mcpServers: { cadai: { command: string; args: string[] } }
    }
    expect(cfg.mcpServers.cadai.command).toBe('/opt/bin/uv')
    expect(cfg.mcpServers.cadai.args.slice(-2)).toEqual(['--data-dir', dataDir])
    if (process.platform !== 'win32') expect(statSync(file).mode & 0o777).toBe(0o600)
  })

  it('"terminal only" has no first message', async () => {
    const { service, spawned } = setup({ env: WITH_BIN })
    await service.start({ client: 'claude-code' })
    expect(spawned[0]!.args[0]).toBe('--mcp-config')
  })

  it('the PATH of the child gets the directories of the programs it needs', async () => {
    const { service, spawned } = setup({
      env: { ...WITH_BIN, PATH: '/usr/bin' },
      files: ['/bin/aibin', '/opt/homebrew/bin/uv']
    })
    await service.start({ client: 'claude-code' })
    const parts = spawned[0]!.env.PATH!.split(':')
    expect(parts[0]).toBe('/usr/bin')
    expect(parts).toContain('/bin') // where the program itself lives
    expect(parts).toContain('/opt/homebrew/bin') // where uv was found (a Dock-started app does not see it)
    expect(spawned[0]!.args[spawned[0]!.args.indexOf('--mcp-config') + 1]).toMatch(/cadai-mcp\.json$/)
  })

  it('cleans the first message (no escape sequences)', async () => {
    const { service, spawned } = setup({ env: WITH_BIN })
    await service.start({ client: 'claude-code', initialPrompt: 'merhaba\u001b]52;c;ZXZpbA==\u0007 dünya' })
    expect(spawned[0]!.args[0]).toBe('merhaba]52;c;ZXZpbA== dünya')
  })

  it('refuses unknown clients, odd requests and over-long messages without starting anything', async () => {
    const { service, spawned } = setup({ env: WITH_BIN })
    for (const bad of [
      null,
      'claude-code',
      {},
      { client: 'bash' },
      { client: '__proto__' },
      { client: 'claude-code', initialPrompt: 5 },
      { client: 'claude-code', command: 'rm -rf /' },
      { client: 'claude-code', env: { X: '1' } },
      [],
      { client: 'claude-code', initialPrompt: 'x'.repeat(4001) }
    ]) {
      expect(await service.start(bad), JSON.stringify(bad)).toMatchObject({ ok: false, code: 'invalid' })
    }
    expect(spawned).toHaveLength(0)
  })

  it('a missing program is "unavailable"; a second start is "busy"', async () => {
    const none = setup({ files: [] })
    expect(await none.service.start({ client: 'claude-code' })).toMatchObject({
      ok: false,
      code: 'unavailable'
    })
    const { service } = setup({ env: WITH_BIN })
    expect((await service.start({ client: 'claude-code' })).ok).toBe(true)
    expect(await service.start({ client: 'claude-code' })).toMatchObject({ ok: false, code: 'busy' })
  })
})

describe('custom command', () => {
  it('is saved only after the native confirmation, with the full line shown', async () => {
    const { service, confirmCustom, dataDir } = setup({ confirm: false })
    const r = await service.saveCustomCommand('/bin/aibin --cfg {mcp_config}')
    expect(r).toMatchObject({ ok: false, cancelled: true })
    expect(confirmCustom).toHaveBeenCalledWith('/bin/aibin --cfg {mcp_config}')
    expect(await service.start({ client: 'custom' })).toMatchObject({ ok: false, code: 'unavailable' })
    expect(() => statSync(join(dataDir, 'ai', 'custom-command.json'))).toThrow()
  })

  it('refuses an unparsable line before asking anything', async () => {
    const { service, confirmCustom } = setup()
    expect(await service.saveCustomCommand('tool "oops')).toMatchObject({ ok: false })
    expect(await service.saveCustomCommand('a\nb')).toMatchObject({ ok: false })
    expect(await service.saveCustomCommand(7)).toMatchObject({ ok: false })
    expect(confirmCustom).not.toHaveBeenCalled()
  })

  it('the confirmation may open once per 10 s: a loop of requests gets no second dialog', async () => {
    const clock = { t: 5000 }
    const { service, confirmCustom } = setup({ confirm: false, now: () => clock.t })
    expect(await service.saveCustomCommand('/bin/aibin')).toMatchObject({ ok: false, cancelled: true })
    clock.t += 9999
    expect(await service.saveCustomCommand('/bin/aibin')).toMatchObject({ ok: false })
    expect(confirmCustom).toHaveBeenCalledTimes(1)
    clock.t += 1
    expect(await service.saveCustomCommand('/bin/aibin')).toMatchObject({ ok: false, cancelled: true })
    expect(confirmCustom).toHaveBeenCalledTimes(2)
  })

  it('a line with too many arguments or a hidden character never reaches the dialog', async () => {
    const { service, confirmCustom } = setup()
    expect(await service.saveCustomCommand(`/bin/aibin ${'a '.repeat(25)}`)).toMatchObject({ ok: false })
    expect(await service.saveCustomCommand('/bin/aibin\t--x')).toMatchObject({ ok: false })
    expect(confirmCustom).not.toHaveBeenCalled()
  })

  it('only one confirmation dialog at a time', async () => {
    const { service, confirmCustom } = setup()
    let release!: () => void
    confirmCustom.mockImplementation(() => new Promise<boolean>((r) => (release = () => r(false))))
    const first = service.saveCustomCommand('/bin/aibin')
    const second = await service.saveCustomCommand('/bin/aibin x')
    expect(second).toMatchObject({ ok: false })
    release()
    await first
    expect(confirmCustom).toHaveBeenCalledTimes(1)
  })

  it('starts the saved command as an argument array with {mcp_config} filled; shell syntax stays literal', async () => {
    const { service, spawned, dataDir, workspace } = setup()
    const line = '/bin/aibin --cfg {mcp_config} "a;b" && rm -rf / $(id) `id`'
    expect(await service.saveCustomCommand(line)).toMatchObject({ ok: true })
    expect((await service.status()).clients[1]).toMatchObject({ available: true, detail: line })
    expect((await service.start({ client: 'custom', initialPrompt: 'ignored for custom' })).ok).toBe(true)
    const spec = spawned[0]!
    expect(spec.file).toBe('/bin/aibin')
    expect(spec.args).toEqual([
      '--cfg',
      join(dataDir, 'ai', 'cadai-mcp.json'),
      'a;b',
      '&&',
      'rm',
      '-rf',
      '/',
      '$(id)',
      '`id`'
    ])
    expect(spec.client).toBe('custom')
    expect(spec.cwd).toBe(workspace)
  })

  it('a program name with a directory part that is not absolute is refused; an unknown one is "not found"', async () => {
    const a = setup()
    await a.service.saveCustomCommand('./tool')
    expect(await a.service.start({ client: 'custom' })).toMatchObject({ ok: false, code: 'invalid' })
    const b = setup()
    await b.service.saveCustomCommand('nosuchtool --x')
    expect(await b.service.start({ client: 'custom' })).toMatchObject({ ok: false, code: 'unavailable' })
    expect(b.spawned).toHaveLength(0)
  })
})

describe('sessionEnv', () => {
  it('keeps the user environment and drops only nested-session marks', () => {
    const env = sessionEnv(
      {
        PATH: '/x',
        CLAUDE_CONFIG_DIR: '/cfg',
        ANTHROPIC_AUTH_TOKEN: 't',
        CLAUDECODE: '1',
        CLAUDE_CODE_ENTRYPOINT: 'cli',
        CLAUDE_CODE_MESSAGING_TOKEN: 'm',
        ELECTRON_RENDERER_URL: 'http://localhost:5173'
      },
      '/p'
    )
    expect(env).toMatchObject({
      PATH: '/p',
      CLAUDE_CONFIG_DIR: '/cfg',
      ANTHROPIC_AUTH_TOKEN: 't',
      TERM: 'xterm-256color'
    })
    expect(Object.keys(env)).not.toContain('CLAUDECODE')
    expect(Object.keys(env)).not.toContain('CLAUDE_CODE_ENTRYPOINT')
    expect(Object.keys(env)).not.toContain('CLAUDE_CODE_MESSAGING_TOKEN')
    expect(Object.keys(env)).not.toContain('ELECTRON_RENDERER_URL')
  })
})

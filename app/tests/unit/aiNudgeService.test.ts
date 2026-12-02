import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { FinderDeps } from '../../src/main/ai/binaryFinder'
import { AiService } from '../../src/main/ai/service'
import { timingFromEnv } from '../../src/main/ai/settings'
import { AiSessionManager, type LaunchSpec, type PtyLike } from '../../src/main/ai/sessionManager'
import { resolveMcpLaunch } from '../../src/main/mcpLaunch'
import { DEFAULT_TIMING, buildContinueContext, buildNudgeMessage } from '../../src/shared/aiNudge'

const HELP = readFileSync(join(__dirname, '../fixtures/ai-help-2.1.334.txt'), 'utf8')
const RUN = 'r_c9d02b1d84b9b6641ee99509'
const PROJECT = 'p_ec6922a349ba436c1621ee0d'
const BOX = '\n╭──────────╮\n│ > \n╰──────────╯\n  ? for shortcuts\n'

const dirs: string[] = []
afterEach(() => {
  vi.useRealTimers()
  dirs.splice(0).forEach((d) => rmSync(d, { recursive: true, force: true }))
})

class Pty implements PtyLike {
  pid = 7
  written: string[] = []
  private dataCb: (d: string) => void = () => {}
  onData(cb: (d: string) => void): void {
    this.dataCb = cb
  }
  onExit(): void {}
  write(d: string): void {
    this.written.push(d)
  }
  resize(): void {}
  kill(): void {}
  emit(d: string): void {
    this.dataCb(d)
  }
}

function setup(env: NodeJS.ProcessEnv = {}) {
  const dataDir = mkdtempSync(join(tmpdir(), 'cadai-nudge-'))
  dirs.push(dataDir)
  const clock = { t: 1_000_000 }
  const ptys: Pty[] = []
  const spawned: LaunchSpec[] = []
  const manager = new AiSessionManager({
    spawnPty: (spec) => {
      spawned.push(spec)
      const p = new Pty()
      ptys.push(p)
      return p
    },
    killGroup: () => {},
    emitData: () => {},
    emitExit: () => {},
    flushMs: 1,
    now: () => clock.t,
    enterDelayMs: 10
  })
  const fullEnv: NodeJS.ProcessEnv = { PATH: '/bin', HOME: '/h', CADAI_AI_BIN: '/bin/aibin', ...env }
  const finder: FinderDeps = {
    env: fullEnv,
    platform: 'darwin',
    home: '/h',
    isExecutable: (p) => p === '/bin/aibin',
    loginShellLookup: async () => null
  }
  const service = new AiService({
    env: fullEnv,
    dataDir,
    finder,
    manager,
    mcpLaunch: () => resolveMcpLaunch('/work/app', { CADAI_DATA_DIR: dataDir }, 'darwin', () => true),
    run: async (_f, args) => (args[0] === '--version' ? '2.1.334 (Tool)\n' : HELP),
    confirmCustom: async () => true,
    timing: DEFAULT_TIMING
  })
  const pty = () => ptys.at(-1)!
  const startSession = async (request: Record<string, unknown> = { client: 'claude-code' }) => {
    const res = await service.start(request)
    expect(res.ok, JSON.stringify(res)).toBe(true)
    return res
  }
  /** The program wrote its prompt `ago` ms ago and has been silent since. */
  const idleFor = (ms: number) => {
    pty().emit(BOX)
    clock.t += ms
  }
  return { service, manager, clock, pty, spawned, startSession, idleFor, dataDir }
}

describe('activity', () => {
  it('without a session: nothing running, with the settings and the timing', async () => {
    const { service } = setup()
    expect(await service.activity()).toMatchObject({
      running: false,
      state: 'none',
      quietMs: null,
      settings: { autoResume: true, lean: true },
      timing: DEFAULT_TIMING
    })
  })

  it('busy while output is fresh, idle after 4 s of silence with the prompt on screen', async () => {
    const { service, startSession, pty, clock, idleFor } = setup()
    await startSession()
    pty().emit('working...\n')
    expect((await service.activity()).state).toBe('busy')
    idleFor(3999)
    expect((await service.activity()).state).toBe('busy')
    clock.t += 1
    expect(await service.activity()).toMatchObject({ running: true, state: 'idle', quietMs: 4000 })
  })

  it('typing in the terminal makes it "typing" for 3 s; a nudge of the app does not count as typing', async () => {
    const { service, startSession, idleFor, manager, clock } = setup()
    const { session } = (await startSession()) as { session: { id: string } }
    idleFor(10_000)
    manager.write(session.id, 'a')
    expect((await service.activity()).state).toBe('typing')
    clock.t += 3000
    expect((await service.activity()).state).toBe('idle')
    expect(await service.nudge({ runId: RUN, manual: false })).toEqual({ ok: true })
    expect((await service.activity()).typedMsAgo).toBe(3000) // unchanged by the app's own line
  })
})

describe('nudge', () => {
  it('writes the fixed line, then Enter as its own write', async () => {
    vi.useFakeTimers()
    const { service, startSession, idleFor, pty } = setup()
    await startSession()
    idleFor(5000)
    expect(await service.nudge({ runId: RUN, manual: false })).toEqual({ ok: true })
    expect(pty().written).toEqual([buildNudgeMessage(RUN)])
    await vi.advanceTimersByTimeAsync(20)
    expect(pty().written).toEqual([buildNudgeMessage(RUN), '\r'])
  })

  it('an automatic nudge needs an idle program: busy and typing are refused', async () => {
    const { service, startSession, pty, idleFor, manager, clock } = setup()
    const { session } = (await startSession()) as { session: { id: string } }
    pty().emit('output\n')
    expect(await service.nudge({ runId: RUN, manual: false })).toEqual({ ok: false, code: 'busy' })
    idleFor(10_000)
    manager.write(session.id, 'x')
    expect(await service.nudge({ runId: RUN, manual: false })).toEqual({ ok: false, code: 'typing' })
    expect(pty().written).toEqual(['x']) // the user's own half-typed line is untouched
    clock.t += 3000
    expect(await service.nudge({ runId: RUN, manual: false })).toEqual({ ok: true })
  })

  it('the button (manual) works while the program is busy', async () => {
    const { service, startSession, pty } = setup()
    await startSession()
    pty().emit('output\n')
    expect(await service.nudge({ runId: RUN, manual: true })).toEqual({ ok: true })
  })

  it('without a session, or with the setting off, nothing is written', async () => {
    const { service, startSession, pty, idleFor } = setup()
    expect(await service.nudge({ runId: RUN, manual: true })).toEqual({ ok: false, code: 'no_session' })
    await startSession()
    idleFor(10_000)
    await service.setSettings({ autoResume: false })
    expect(await service.nudge({ runId: RUN, manual: false })).toEqual({ ok: false, code: 'disabled' })
    expect(pty().written).toEqual([])
    // the button still works with the setting off
    expect(await service.nudge({ runId: RUN, manual: true })).toEqual({ ok: true })
  })

  it('two nudges less than 2 s apart: the second is refused, whatever the renderer asks', async () => {
    const { service, startSession, idleFor, clock } = setup()
    await startSession()
    idleFor(10_000)
    expect(await service.nudge({ runId: RUN, manual: true })).toEqual({ ok: true })
    clock.t += 1999
    expect(await service.nudge({ runId: RUN, manual: true })).toEqual({ ok: false, code: 'too_soon' })
    clock.t += 1
    expect(await service.nudge({ runId: RUN, manual: true })).toEqual({ ok: true })
  })

  it('the renderer cannot choose the text: extra fields and bad ids are refused, nothing is written', async () => {
    const { service, startSession, idleFor, pty } = setup()
    await startSession()
    idleFor(10_000)
    for (const bad of [
      { runId: RUN, manual: false, text: 'rm -rf /' },
      { runId: 'r_1\nrm -rf /', manual: false },
      { runId: RUN },
      { runId: RUN, manual: 'x' },
      'hello',
      null
    ]) {
      expect(await service.nudge(bad)).toEqual({ ok: false, code: 'invalid' })
    }
    expect(pty().written).toEqual([])
  })

  it('the manager refuses to type anything with a line break or an escape in it', async () => {
    const { manager, pty, startSession } = setup()
    expect(manager.sendLine('x')).toBe(false) // no session
    await startSession()
    expect(manager.sendLine('a\nb')).toBe(false)
    expect(manager.sendLine('a\u001b[2Jb')).toBe(false)
    expect(pty().written).toEqual([])
  })
})

describe('settings', () => {
  it('both are on by default, are saved, and survive a new service on the same folder', async () => {
    const a = setup()
    expect(await a.service.getSettings()).toEqual({ autoResume: true, lean: true })
    expect(await a.service.setSettings({ autoResume: false })).toEqual({ autoResume: false, lean: true })
    expect(await a.service.setSettings({ bogus: 1 })).toEqual({ autoResume: false, lean: true }) // refused as a whole
    expect(await a.service.setSettings({ lean: 'no' })).toEqual({ autoResume: false, lean: true })
    const text = readFileSync(join(a.dataDir, 'ai', 'settings.json'), 'utf8')
    expect(JSON.parse(text)).toEqual({ autoResume: false, lean: true })
  })

  it('timing can be shortened by environment values (tests), garbage falls back to the defaults', () => {
    expect(timingFromEnv({})).toEqual(DEFAULT_TIMING)
    expect(
      timingFromEnv({
        CADAI_AI_IDLE_MS: '700',
        CADAI_AI_TYPING_MS: '300',
        CADAI_AI_NUDGE_GAPS_MS: '2000, 4000',
        CADAI_AI_STALE_MS: '9000'
      })
    ).toEqual({ idleMs: 700, typingMs: 300, gapsMs: [2000, 4000], staleMs: 9000 })
    expect(timingFromEnv({ CADAI_AI_IDLE_MS: 'abc', CADAI_AI_NUDGE_GAPS_MS: 'x,,-1' })).toEqual(
      DEFAULT_TIMING
    )
  })
})

describe('start: lean mode and the run to continue', () => {
  it('lean mode is on by default: the strict MCP flag and no skills are on the command line', async () => {
    const { startSession, spawned } = setup()
    await startSession()
    expect(spawned[0]!.args).toContain('--strict-mcp-config')
    expect(spawned[0]!.args).toContain('--disable-slash-commands')
  })

  it('switched off in Ayarlar: neither flag; CADAI_AI_STRICT_MCP=0 is the same switch from outside', async () => {
    const a = setup()
    await a.service.setSettings({ lean: false })
    await a.startSession()
    expect(a.spawned[0]!.args).not.toContain('--strict-mcp-config')
    const b = setup({ CADAI_AI_STRICT_MCP: '0' })
    await b.startSession()
    expect(b.spawned[0]!.args).not.toContain('--disable-slash-commands')
  })

  it("with an open run the first message starts with the continue-this-run line, then the user's text", async () => {
    const { startSession, spawned } = setup()
    await startSession({
      client: 'claude-code',
      initialPrompt: 'Dört delikli bir plaka',
      resume: { runId: RUN, projectId: PROJECT, inputs: 5 }
    })
    const first = spawned[0]!.args[0]!
    expect(first.split('\n')).toEqual([
      buildContinueContext(RUN, PROJECT),
      '[cadai app] The user added 5 inputs in the app: look at them with line view.',
      'Dört delikli bir plaka'
    ])
  })

  it('"Yapay zekâyı başlat" on the waiting screen: no text from the user, the your-turn line with the run id', async () => {
    const { startSession, spawned } = setup()
    await startSession({ client: 'claude-code', resume: { runId: RUN, projectId: PROJECT, turn: true } })
    expect(spawned[0]!.args[0]!.split('\n')).toEqual([
      buildContinueContext(RUN, PROJECT),
      buildNudgeMessage(RUN)
    ])
  })

  it('a start without a run is as before: the text alone, no context', async () => {
    const { startSession, spawned } = setup()
    await startSession({ client: 'claude-code', initialPrompt: 'Merhaba' })
    expect(spawned[0]!.args[0]).toBe('Merhaba')
  })

  it('a bad resume value refuses the whole start', async () => {
    const { service } = setup()
    for (const resume of [
      { runId: 'r 1', projectId: PROJECT },
      { runId: RUN, projectId: PROJECT, text: 'x' },
      'r_1'
    ]) {
      expect(await service.start({ client: 'claude-code', resume })).toMatchObject({
        ok: false,
        code: 'invalid'
      })
    }
  })
})

import { describe, expect, it, vi } from 'vitest'
import { type LaunchSpec, AiSessionManager, type PtyLike } from '../../src/main/ai/sessionManager'
import { AI_LIMITS, type AiDataEvent, type AiExitEvent, cleanInitialPrompt } from '../../src/shared/aiSession'

class FakePty implements PtyLike {
  pid = 4242
  written: string[] = []
  resized: [number, number][] = []
  signals: string[] = []
  private dataCb: (d: string) => void = () => {}
  private exitCb: (e: { exitCode: number; signal?: number }) => void = () => {}
  /** Which signal makes the fake program exit (default: the first SIGKILL only: a program that ignores hang-up). */
  dieOn: string[] = ['SIGKILL']
  onData(cb: (d: string) => void): void {
    this.dataCb = cb
  }
  onExit(cb: (e: { exitCode: number; signal?: number }) => void): void {
    this.exitCb = cb
  }
  write(d: string): void {
    this.written.push(d)
  }
  resize(c: number, r: number): void {
    this.resized.push([c, r])
  }
  kill(signal = 'SIGHUP'): void {
    this.signals.push(signal)
    if (this.dieOn.includes(signal)) this.exit(0, 9)
  }
  emit(d: string): void {
    this.dataCb(d)
  }
  exit(exitCode: number, signal?: number): void {
    this.exitCb({ exitCode, signal })
  }
}

const SPEC: LaunchSpec = {
  client: 'claude-code',
  clientName: 'X',
  file: '/bin/x',
  args: [],
  cwd: '/tmp',
  env: {},
  warnings: ['w']
}

function make(over: { pty?: FakePty; killGroup?: (pid: number, s: NodeJS.Signals) => void } = {}) {
  const pty = over.pty ?? new FakePty()
  const data: AiDataEvent[] = []
  const exits: AiExitEvent[] = []
  const groupKills: string[] = []
  const manager = new AiSessionManager({
    spawnPty: () => pty,
    killGroup: over.killGroup ?? ((pid, s) => void groupKills.push(`${pid}:${s}`)),
    emitData: (e) => data.push(e),
    emitExit: (e) => exits.push(e),
    stopSteps: { hangUpMs: 20, terminateMs: 20, killMs: 200 },
    flushMs: 1
  })
  return { manager, pty, data, exits, groupKills }
}
const tick = (ms = 10): Promise<void> => new Promise((r) => setTimeout(r, ms))

describe('AiSessionManager', () => {
  it('runs one session at a time', () => {
    const { manager } = make()
    const first = manager.start(SPEC)
    expect(first.ok).toBe(true)
    expect(manager.start(SPEC)).toMatchObject({ ok: false, code: 'busy' })
  })

  it('a spawn failure is a clean failure result', () => {
    const manager = new AiSessionManager({
      spawnPty: () => {
        throw new Error('posix_spawnp failed.')
      },
      emitData: () => {},
      emitExit: () => {}
    })
    expect(manager.start(SPEC)).toMatchObject({ ok: false, code: 'failed' })
    expect(manager.running).toBe(false)
  })

  it('writes only to its own live session id', () => {
    const { manager, pty } = make()
    const r = manager.start(SPEC)
    if (!r.ok) throw new Error('start')
    const id = r.session.id
    expect(manager.write(id, 'hello')).toBe(true)
    expect(pty.written).toEqual(['hello'])
    for (const bad of ['', 'nope', `${id}x`, null, undefined, 7, {}, [id]]) {
      expect(manager.write(bad, 'evil')).toBe(false)
    }
    expect(pty.written).toEqual(['hello'])
  })

  it('refuses oversized, empty and non-string data', () => {
    const { manager, pty } = make()
    const r = manager.start(SPEC)
    if (!r.ok) throw new Error('start')
    expect(manager.write(r.session.id, 'x'.repeat(AI_LIMITS.writeChars + 1))).toBe(false)
    expect(manager.write(r.session.id, '')).toBe(false)
    expect(manager.write(r.session.id, 5)).toBe(false)
    expect(manager.write(r.session.id, 'x'.repeat(AI_LIMITS.writeChars))).toBe(true)
    expect(pty.written).toHaveLength(1)
  })

  it('a window of writes has a budget: a runaway page is cut off, a normal paste is not', () => {
    let now = 1000
    const pty = new FakePty()
    const manager = new AiSessionManager({
      spawnPty: () => pty,
      killGroup: () => {},
      emitData: () => {},
      emitExit: () => {},
      now: () => now
    })
    const r = manager.start(SPEC)
    if (!r.ok) throw new Error('start')
    const id = r.session.id
    const piece = 'x'.repeat(AI_LIMITS.writeChars)
    let accepted = 0
    for (let i = 0; i < 100; i++) if (manager.write(id, piece)) accepted++
    expect(accepted * AI_LIMITS.writeChars).toBeLessThanOrEqual(AI_LIMITS.writeBudgetChars)
    expect(accepted).toBeGreaterThanOrEqual(20) // a 300 KB paste still fits
    expect(manager.write(id, piece)).toBe(false)
    now += AI_LIMITS.writeWindowMs
    expect(manager.write(id, 'y')).toBe(true) // a new window
  })

  it('validates the size before resizing', () => {
    const { manager, pty } = make()
    const r = manager.start(SPEC)
    if (!r.ok) throw new Error('start')
    const id = r.session.id
    expect(manager.resize(id, 120, 40)).toBe(true)
    for (const [c, ro] of [
      [0, 10],
      [10, 0],
      [501, 10],
      [10, 201],
      [1.5, 10],
      [NaN, 10],
      ['80', 24]
    ] as const) {
      expect(manager.resize(id, c, ro)).toBe(false)
    }
    expect(manager.resize('other', 80, 24)).toBe(false)
    expect(pty.resized).toEqual([[120, 40]])
    expect(manager.info()).toMatchObject({ cols: 120, rows: 40 })
  })

  it('batches output and numbers the stream so a late subscriber can skip what it already has', async () => {
    const { manager, pty, data } = make()
    const r = manager.start(SPEC)
    if (!r.ok) throw new Error('start')
    pty.emit('ab')
    pty.emit('cd')
    expect(manager.info()).toMatchObject({ replay: 'abcd', replayEnd: 4 })
    await tick()
    expect(data).toEqual([{ sessionId: r.session.id, data: 'abcd', start: 0, end: 4 }])
    pty.emit('e')
    await tick()
    expect(data[1]).toMatchObject({ data: 'e', start: 4, end: 5 })
  })

  it('keeps only the last replayBytes of output', () => {
    const { manager, pty } = make()
    manager.start(SPEC)
    const chunk = 'x'.repeat(40_000)
    for (let i = 0; i < 6; i++) pty.emit(chunk)
    const info = manager.info()!
    expect(info.replay.length).toBeLessThanOrEqual(AI_LIMITS.replayBytes)
    expect(info.replay.length).toBeGreaterThan(AI_LIMITS.replayBytes - 40_000)
    expect(info.replayEnd).toBe(240_000)
    pty.emit('y'.repeat(AI_LIMITS.replayBytes + 5))
    expect(manager.info()!.replay.length).toBe(AI_LIMITS.replayBytes)
    expect(manager.info()!.replay.endsWith('y')).toBe(true)
  })

  it('an unexpected exit is reported with its code, and the session stays readable', () => {
    const { manager, pty, exits } = make()
    const r = manager.start(SPEC)
    if (!r.ok) throw new Error('start')
    pty.emit('bye')
    pty.exit(3)
    expect(exits).toEqual([{ sessionId: r.session.id, exitCode: 3, signal: null, reason: 'crash' }])
    expect(manager.info()).toMatchObject({ state: 'ended', exitCode: 3, endReason: 'crash', replay: 'bye' })
    expect(manager.running).toBe(false)
    expect(manager.write(r.session.id, 'x')).toBe(false) // an ended session takes no input
  })

  it('exit code 0 is a normal end; a signal is a crash', () => {
    const a = make()
    a.manager.start(SPEC)
    a.pty.exit(0)
    expect(a.exits[0]!.reason).toBe('exit')
    const b = make()
    b.manager.start(SPEC)
    b.pty.exit(0, 11)
    expect(b.exits[0]).toMatchObject({ reason: 'crash', signal: 11 })
  })

  it('a new session can start after the last one ended', () => {
    const { manager, pty } = make()
    manager.start(SPEC)
    pty.exit(0)
    expect(manager.start(SPEC).ok).toBe(true)
  })

  it('stop: hang-up first, then terminate, then kill the process group; resolves when gone', async () => {
    const { manager, pty, exits, groupKills } = make()
    const r = manager.start(SPEC)
    if (!r.ok) throw new Error('start')
    expect(await manager.stop(r.session.id)).toBe(true)
    expect(pty.signals).toEqual(['SIGHUP', 'SIGTERM', 'SIGKILL'])
    expect(groupKills.slice(0, 3)).toEqual(['4242:SIGHUP', '4242:SIGTERM', '4242:SIGKILL'])
    expect(exits).toHaveLength(1)
    expect(exits[0]).toMatchObject({ reason: 'user' })
    expect(manager.running).toBe(false)
  })

  it('stop does not escalate when the program leaves at the hang-up', async () => {
    const pty = new FakePty()
    pty.dieOn = ['SIGHUP']
    const { manager } = make({ pty })
    const r = manager.start(SPEC)
    if (!r.ok) throw new Error('start')
    await manager.stop(r.session.id)
    await tick(80)
    expect(pty.signals).toEqual(['SIGHUP'])
  })

  it('stop with a wrong id does nothing', async () => {
    const { manager, pty } = make()
    manager.start(SPEC)
    expect(await manager.stop('nope')).toBe(false)
    expect(pty.signals).toEqual([])
  })

  it('dispose (app quit) closes a running session and is quiet when there is none', async () => {
    const { manager, exits } = make()
    await manager.dispose()
    manager.start(SPEC)
    await manager.dispose()
    expect(exits[0]).toMatchObject({ reason: 'app-quit' })
    expect(manager.running).toBe(false)
  })

  it('a program that never exits does not hang the quit forever', async () => {
    const pty = new FakePty()
    pty.dieOn = []
    const { manager } = make({ pty })
    manager.start(SPEC)
    const t0 = Date.now()
    await manager.dispose()
    expect(Date.now() - t0).toBeLessThan(2000)
    expect(pty.signals).toContain('SIGKILL')
  })

  it('info carries the warnings of the launch', () => {
    const { manager } = make()
    manager.start(SPEC)
    expect(manager.info()!.warnings).toEqual(['w'])
  })
})

describe('cleanInitialPrompt', () => {
  it('keeps text, newlines and tabs; normalises CRLF; trims', () => {
    expect(cleanInitialPrompt('  60 x 40\r\nplaka\tyap  ')).toBe('60 x 40\nplaka\tyap')
  })
  it('drops escape sequences and other control characters', () => {
    expect(cleanInitialPrompt('a\u001b[31mb\u0007c\u0000d\u007fe\u0085f')).toBe('a[31mbcdef')
  })
  it('refuses empty, non-string and over-long input', () => {
    expect(cleanInitialPrompt('   ')).toBeNull()
    expect(cleanInitialPrompt(undefined)).toBeNull()
    expect(cleanInitialPrompt(5)).toBeNull()
    expect(cleanInitialPrompt('x'.repeat(AI_LIMITS.initialPromptChars + 1))).toBeNull()
    expect(cleanInitialPrompt('x'.repeat(AI_LIMITS.initialPromptChars))).not.toBeNull()
  })
  it('keeps non-Latin text', () => {
    expect(cleanInitialPrompt('Üç delikli plaka çiz')).toBe('Üç delikli plaka çiz')
  })
})

describe('killProcessGroup', () => {
  it('signals the negative pid (the group) and swallows "no such process"', async () => {
    const { killProcessGroup } = await import('../../src/main/ai/sessionManager')
    const spy = vi.spyOn(process, 'kill').mockImplementation(() => {
      throw Object.assign(new Error('ESRCH'), { code: 'ESRCH' })
    })
    expect(() => killProcessGroup(99999, 'SIGTERM')).not.toThrow()
    if (process.platform !== 'win32') expect(spy).toHaveBeenCalledWith(-99999, 'SIGTERM')
    spy.mockRestore()
  })
})

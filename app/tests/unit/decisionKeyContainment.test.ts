// The decision key exists only in the memory of the main process. Where it must NOT go is pinned two ways: the
// code that may even name it (static), and the places an AI session could see (runtime).
import { mkdtempSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, relative } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { sessionEnv } from '../../src/main/ai/service'
import { DaemonManager } from '../../src/main/daemon'
import { resolveMcpLaunch } from '../../src/main/mcpLaunch'

const SRC = join(__dirname, '..', '..', 'src')
const KEY = 'DECISION-KEY-' + 'z'.repeat(30)

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n)
    return statSync(p).isDirectory() ? files(p) : /\.(ts|tsx)$/.test(n) ? [p] : []
  })
}

describe('which code may handle the decision key', () => {
  const rel = (f: string): string => relative(SRC, f).split('\\').join('/')
  // `decision_key` alone is the daemon's MODE setting and `decision_key_required` an error code: not secrets.
  const NAMES = /\bdecisionKey\b|\bDECISION_KEY\b|Decision-Key/

  it('only the main-process daemon, proxy, takeover and entry name the key', () => {
    const offenders = files(SRC)
      .filter((f) => NAMES.test(readFileSync(f, 'utf8')))
      .map(rel)
      .filter((f) => !['main/daemon.ts', 'main/decisionProxy.ts', 'main/index.ts'].includes(f))
    expect(offenders).toEqual([])
  })

  it('the renderer, the preload and the shared types never touch a key value or the header', () => {
    const bad = files(SRC)
      .filter((f) => /^(renderer|preload|shared)\//.test(rel(f)))
      .filter((f) => /\bdecisionKey\b|Decision-Key|DECISION_KEY\b(?!_TEXT)/.test(readFileSync(f, 'utf8')))
      .map(rel)
    expect(bad).toEqual([])
  })

  it('nothing in the main process logs or writes the key', () => {
    for (const f of files(join(SRC, 'main'))) {
      const text = readFileSync(f, 'utf8')
      expect(text, rel(f)).not.toMatch(
        /(console\.\w+|stderr\.write|writeFile\w*|appendFile\w*)\([^)]*(decisionKey|this\.key\b)/
      )
    }
  })
})

describe('where an AI session could see it', () => {
  const dir = mkdtempSync(join(tmpdir(), 'cadai-contain-'))
  const script = join(dir, 'd.mjs')
  writeFileSync(
    script,
    `console.log(JSON.stringify({port:4321,token:'${'t'.repeat(30)}',pid:5,decision_key:'${KEY}'}));process.stdin.resume();process.stdin.on('end',()=>process.exit(0))`
  )
  let manager: DaemonManager | null = null
  afterEach(async () => manager?.stop())

  it('is not in the AI session environment, the MCP launch hint or the daemon command', async () => {
    manager = new DaemonManager(() => ({
      command: process.execPath,
      args: [script, '--decision-key', 'required'],
      cwd: dir
    }))
    await manager.start()
    expect(manager.decisionKey()).toBe(KEY)
    const env = sessionEnv(process.env, '/usr/bin')
    expect(JSON.stringify(env)).not.toContain(KEY)
    expect(JSON.stringify(process.env)).not.toContain(KEY)
    expect(JSON.stringify(resolveMcpLaunch('/app', process.env, 'darwin', () => true))).not.toContain(KEY)
    expect(JSON.stringify(manager.state)).not.toContain(KEY)
  })
})

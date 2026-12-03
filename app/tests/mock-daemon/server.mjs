// CLI entry: `node server.mjs [--parent-watch] [--control-port N] [--dev-origin URL] [--scenario JSON] ...`
// Prints the one-line JSON handshake {port, token, pid, version} like the real daemon.
// Unknown flags of the real daemon (--data-dir, --demo-stations, ...) are accepted and ignored.
import { createServer } from 'node:http'
import { createMockDaemon } from './daemon.mjs'

const argv = process.argv.slice(2)
const flag = (name) => {
  const i = argv.indexOf(name)
  return i >= 0 ? argv[i + 1] : undefined
}
const origins = ['app://cadai', ...argv.flatMap((a, i) => (a === '--dev-origin' ? [argv[i + 1]] : []))]
const scenario = JSON.parse(flag('--scenario') ?? process.env.CADAI_MOCK_SCENARIO ?? '{}')
const keyMode = flag('--decision-key')
const daemon = createMockDaemon({
  scenario,
  origins,
  port: Number(flag('--port') ?? 0),
  decisionKeyMode: keyMode === 'required' || keyMode === 'optional' ? keyMode : null
})
const port = await daemon.start()

const controlPort = flag('--control-port')
if (controlPort !== undefined) {
  // Test-only control channel on its own loopback port: drop SSE, hold SSE, crash, inspect, change the scenario.
  const control = createServer((req, res) => {
    const url = new URL(req.url ?? '/', 'http://x')
    const reply = (body) => {
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify(body))
    }
    // Test-only channel: the real daemon never shows the key anywhere but its stdout handshake.
    if (url.pathname === '/stats')
      return reply({ ...daemon.stats(), token: daemon.token, port, decisionKey: daemon.decisionKey })
    if (url.pathname === '/drop-sse') {
      daemon.dropSse()
      return reply({ ok: true })
    }
    if (url.pathname === '/hold-sse') {
      daemon.holdSse(Number(url.searchParams.get('ms') ?? 1000))
      return reply({ ok: true })
    }
    if (url.pathname === '/die') {
      reply({ ok: true })
      setTimeout(() => process.exit(1), 10)
      return
    }
    if (url.pathname === '/scenario') {
      for (const [k, v] of url.searchParams)
        daemon.scenario[k] = v === 'null' ? null : Number.isNaN(Number(v)) ? v : Number(v)
      return reply(daemon.scenario)
    }
    res.writeHead(404)
    res.end()
  })
  await new Promise((r) => control.listen(Number(controlPort), '127.0.0.1', r))
}

// Like the real daemon: the decision key is in the stdout handshake only (never in /stats, never on disk).
console.log(
  JSON.stringify({
    port,
    token: daemon.token,
    pid: process.pid,
    version: '0.0.0-mock',
    ...(daemon.decisionKey ? { decision_key: daemon.decisionKey } : {})
  })
)

if (argv.includes('--parent-watch')) {
  process.stdin.resume()
  process.stdin.on('end', () => process.exit(0))
}
process.on('SIGTERM', () => process.exit(0))

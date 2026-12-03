#!/usr/bin/env node
// A stand-in for the AI program, for the end-to-end tests (the real one is never started there).
//
//   --version / --help   answer like the real program does (the app parses both)
//   otherwise            an "interactive session": writes its arguments and a few environment values to
//                        $FAKE_AI_RECORD (JSON lines), echoes what it receives, reports window size changes,
//                        and obeys a few typed commands:  exit N | spawn | stubborn
//
// Environment (all optional):
//   FAKE_AI_RECORD    file the session writes its facts to
//   FAKE_AI_MCP=1     also connect to the MCP server named in the --mcp-config file, as a real MCP client
//                     (python SDK), call `project list` and keep the session open; needs FAKE_AI_PYTHON
//   FAKE_AI_STUBBORN  ignore SIGHUP and SIGTERM (only SIGKILL ends it)
//
// Like the real program in an interactive terminal it shows an input box (a rule, a `❯` line, a rule and a footer
// with "auto mode on", as the real one draws it) when it is idle, and lines with "esc to interrupt" (repeated) while
// it is busy. Every line it receives is recorded as {event:'line'}.
// The app's "your turn" line (`[cadai app] It is your turn again on run <id>: ...`) is recorded as {event:'nudge'}
// and answered by a scripted behaviour:
//   FAKE_AI_NUDGE_WORK_MS   how long it "works" after the line (default 300)
//   FAKE_AI_IGNORE_NUDGE=1  records the line and does nothing (an AI that does not answer)
//   FAKE_AI_BUSY_START_MS   works (busy) for this long right after it starts, then idles
//   FAKE_AI_PERMISSION=1    shows a permission question (a menu: `❯ 1. Yes`, "Esc to cancel") instead of the input
//                           box, answers nothing by itself and records every byte it receives meanwhile as
//                           {event:'dialog-input'}; typing `1` + Enter (or `y`) at it ends the question, then the
//                           input box comes back (record: {event:'dialog-answered'})
//   FAKE_AI_SCRIPT          path of a JSON file {"base","token","actions":[{"post":"/v1/runs/{run}/...","body":{}}]}: HTTP
//                           calls to the (mock) daemon made after the nudge, `{run}` = the run id of the line
//   FAKE_AI_MCP_SCRIPT      path of a JSON file {"actions":[{"tool","args"}]}: the same, through the REAL MCP server
//                           named in --mcp-config (python SDK, needs FAKE_AI_PYTHON); `{run}` is replaced too
// Typed commands:  work <ms>  (busy for that long)
import { spawn } from 'node:child_process'
import { appendFileSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const argv = process.argv.slice(2)

if (argv[0] === '--version') {
  process.stdout.write('0.0.1 (Fake AI)\n')
  process.exit(0)
}
if (argv[0] === '--help') {
  process.stdout.write(`Usage: fake-ai [options] [command] [prompt]

Arguments:
  prompt                                Your prompt

Options:
  --allowedTools, --allowed-tools <tools...>
      Comma or space-separated list of tool names to allow
  --append-system-prompt <prompt>       Add text to the end of the default
                                        system prompt
  --mcp-config <configs...>             Load MCP servers from JSON files or
                                        strings (space-separated)
  --strict-mcp-config                   Only use MCP servers from --mcp-config
  --disable-slash-commands              Disable all skills and commands
  -h, --help                            Display help for command
  -v, --version                         Output the version number
`)
  process.exit(0)
}

const record = process.env.FAKE_AI_RECORD
const note = (obj) => {
  if (record) appendFileSync(record, JSON.stringify({ at: Date.now(), ...obj }) + '\n')
}

if (process.env.FAKE_AI_STUBBORN === '1') {
  process.on('SIGHUP', () => note({ event: 'ignored', signal: 'SIGHUP' }))
  process.on('SIGTERM', () => note({ event: 'ignored', signal: 'SIGTERM' }))
}
process.on('exit', (code) => note({ event: 'exit', code }))

if (record) writeFileSync(record, '')
note({
  event: 'start',
  argv,
  pid: process.pid,
  ppid: process.ppid,
  cwd: process.cwd(),
  isTTY: Boolean(process.stdin.isTTY && process.stdout.isTTY),
  cols: process.stdout.columns,
  rows: process.stdout.rows,
  env: {
    TERM: process.env.TERM,
    PATH: process.env.PATH,
    ANTHROPIC_BASE_URL: process.env.ANTHROPIC_BASE_URL,
    FAKE_USER_SETTING: process.env.FAKE_USER_SETTING,
    nestedMark: process.env.CLAUDECODE ?? null,
    electronAsNode: process.env.ELECTRON_RUN_AS_NODE ?? null,
    keys: Object.keys(process.env).sort(),
    all: process.env
  }
})

const out = (text) => process.stdout.write(text.replace(/\n/g, '\r\n'))
out(`FAKE-AI READY args=${JSON.stringify(argv)}\n`)
out('\u001b[?2004h') // bracketed paste on, like a real TUI

let busy = false
const RULE = '─'.repeat(60)
const showPrompt = () => {
  out(`\n${RULE}\n❯\u00a0\n${RULE}\n  ⏵⏵ auto mode on (shift+tab to cycle)\n`)
  note({ event: 'idle' })
}
let dialogOpen = false
let dialogLine = ''
/** A permission question like the real program's: a menu with the cursor on "Yes". */
function showPermission() {
  dialogOpen = true
  out(
    " Bash command\n   rm -rf ~/x\n Do you want to proceed?\n ❯ 1. Yes\n   2. Yes, and don't ask again\n   3. No\n Esc to cancel\n"
  )
  note({ event: 'dialog' })
}
/** Busy for `ms` (output keeps flowing, with the "esc to interrupt" mark), then back to the prompt. */
function work(ms, after) {
  busy = true
  note({ event: 'work', ms })
  const spin = setInterval(() => out('fake-ai: working... (esc to interrupt)\n'), 150)
  setTimeout(async () => {
    clearInterval(spin)
    out('fake-ai: finishing\n')
    try {
      await after?.()
    } catch (err) {
      note({ event: 'action-error', error: String(err) })
    }
    busy = false
    out('fake-ai: done\n')
    showPrompt()
  }, ms)
}

const NUDGE_RE = /^\[cadai app\] It is your turn again on run (\S+?):/
const fillRun = (value, run) =>
  typeof value === 'string'
    ? value.replaceAll('{run}', run)
    : Array.isArray(value)
      ? value.map((v) => fillRun(v, run))
      : value && typeof value === 'object'
        ? Object.fromEntries(Object.entries(value).map(([k, v]) => [k, fillRun(v, run)]))
        : value

async function runHttpScript(path, run) {
  const script = JSON.parse(readFileSync(path, 'utf8'))
  for (const a of script.actions) {
    const res = await fetch(`${script.base}${fillRun(a.post, run)}`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${script.token}`,
        'Content-Type': 'application/json',
        'X-Cadai-Client': 'mcp'
      },
      body: JSON.stringify(fillRun(a.body ?? {}, run))
    })
    note({ event: 'action', post: fillRun(a.post, run), status: res.status })
  }
}

function runMcpScript(path, run) {
  const cfgIndex = argv.indexOf('--mcp-config')
  const cfg = cfgIndex >= 0 ? argv[cfgIndex + 1] : null
  const py = process.env.FAKE_AI_PYTHON
  if (!cfg || !py)
    return Promise.resolve(note({ event: 'action-error', error: 'no --mcp-config or FAKE_AI_PYTHON' }))
  const client = join(dirname(fileURLToPath(import.meta.url)), 'mcp_act.py')
  return new Promise((resolve) => {
    const child = spawn(py, [client, cfg, path, run], { stdio: ['ignore', 'pipe', 'pipe'] })
    child.stdout.on('data', (d) => note({ event: 'mcp-act', text: String(d) }))
    child.stderr.on('data', (d) => note({ event: 'mcp-stderr', text: String(d) }))
    child.on('exit', (code) => {
      note({ event: 'mcp-act-exit', code })
      resolve()
    })
  })
}

function onNudge(run) {
  note({ event: 'nudge', run })
  if (process.env.FAKE_AI_IGNORE_NUDGE === '1') return showPrompt()
  work(Number(process.env.FAKE_AI_NUDGE_WORK_MS ?? 300), async () => {
    if (process.env.FAKE_AI_SCRIPT) await runHttpScript(process.env.FAKE_AI_SCRIPT, run)
    if (process.env.FAKE_AI_MCP_SCRIPT) await runMcpScript(process.env.FAKE_AI_MCP_SCRIPT, run)
  })
}

process.stdout.on('resize', () => {
  note({ event: 'resize', cols: process.stdout.columns, rows: process.stdout.rows })
  out(`size:${process.stdout.columns}x${process.stdout.rows}\n`)
})

if (process.stdin.isTTY) process.stdin.setRawMode(true)
process.stdin.setEncoding('utf8')
let line = ''
let helper = null

/** One complete line (typed + Enter, or part of the first message). */
function handleLine(cmd) {
  note({ event: 'line', text: cmd })
  const nudge = NUDGE_RE.exec(cmd)
  if (nudge) return onNudge(nudge[1])
  const w = /^work (\d+)$/.exec(cmd)
  if (w) return work(Number(w[1]))
  return false
}

process.stdin.on('data', (data) => {
  if (dialogOpen) {
    // Everything that arrives while the question is open is recorded; only the user's answer ends it.
    note({ event: 'dialog-input', data })
    for (const ch of data) {
      if (ch !== '\r') {
        dialogLine += ch
        continue
      }
      const answer = dialogLine.trim()
      dialogLine = ''
      if (answer === '1' || answer === 'y') {
        dialogOpen = false
        out('\u001b[2J\u001b[H') // the question is gone; the input box is drawn again
        note({ event: 'dialog-answered' })
        showPrompt()
        return
      }
    }
    return
  }
  note({ event: 'input', data, pasted: data.includes('\u001b[200~') })
  out(`got:${JSON.stringify(data)}\n`)
  // Bracketed paste (mode 2004 is on): the markers are not text.
  // eslint-disable-next-line no-control-regex
  for (const ch of data.replace(/\u001b\[20[01]~/g, '')) {
    if (ch === '\r') {
      const cmd = line.trim()
      line = ''
      const m = /^exit (\d+)$/.exec(cmd)
      if (m) process.exit(Number(m[1]))
      const handled = handleLine(cmd)
      if (cmd === 'link') {
        // OSC 8 hyperlinks (https, and a file: one that must never open) and a plain URL
        out('\u001b]8;;https://example.com/osc8\u001b\\OSC8LINK\u001b]8;;\u001b\\ ')
        out('\u001b]8;;file:///etc/passwd\u001b\\FILELINK\u001b]8;;\u001b\\\n')
        out('plain https://example.org/plain-url end\n')
      }
      if (cmd === 'colors') {
        out('\u001b[1mFake AI\u001b[0m  \u001b[2mçalışma klasörü hazır\u001b[0m\n')
        out('\u001b[32m✓\u001b[0m cadai araçları bağlandı\n')
        out('\u001b[33m!\u001b[0m bir ölçü eksik: delik çapı\n')
        out(
          '\u001b[31m✗\u001b[0m örnek hata satırı  \u001b[34mmavi\u001b[0m \u001b[35mmor\u001b[0m \u001b[36mcam göbeği\u001b[0m\n'
        )
      }
      if (cmd === 'osc') {
        // a title change and a clipboard write: both must have no effect
        out('\u001b]0;PWNED-TITLE\u0007\u001b]2;PWNED-TITLE\u0007\u001b]52;c;ZXZpbA==\u0007')
        out('osc-done\n')
      }
      if (cmd === 'spawn') {
        // a helper in the same process group, like the real program's own child processes
        helper = spawn('sleep', ['600'], { stdio: 'ignore' })
        note({ event: 'helper', pid: helper.pid })
        out(`helper:${helper.pid}\n`)
      }
      if (handled === false && !busy) showPrompt()
    } else if (ch >= ' ') line += ch
  }
})
process.stdin.on('end', () => process.exit(0))

if (process.env.FAKE_AI_MCP === '1') {
  const cfgIndex = argv.indexOf('--mcp-config')
  const cfg = cfgIndex >= 0 ? argv[cfgIndex + 1] : null
  const py = process.env.FAKE_AI_PYTHON
  if (!cfg || !py) {
    out('MCP: no --mcp-config or FAKE_AI_PYTHON\n')
  } else {
    const client = join(dirname(fileURLToPath(import.meta.url)), 'mcp_client.py')
    const child = spawn(py, [client, cfg], { stdio: ['ignore', 'pipe', 'pipe'] })
    child.stdout.on('data', (d) => {
      note({ event: 'mcp', text: String(d) })
      out(String(d))
    })
    child.stderr.on('data', (d) => note({ event: 'mcp-stderr', text: String(d) }))
    child.on('exit', (code) => note({ event: 'mcp-exit', code }))
  }
}

// The first message (a positional argument, never a flag): each of its lines is handled like a typed line.
const first = argv[0] && !argv[0].startsWith('-') ? argv[0] : null
const busyStart = Number(process.env.FAKE_AI_BUSY_START_MS ?? 0)
setImmediate(() => {
  if (process.env.FAKE_AI_PERMISSION === '1') return showPermission()
  if (busyStart > 0) work(busyStart)
  else showPrompt()
  if (first) for (const l of first.split('\n')) handleLine(l.trim())
})

setInterval(() => {}, 1 << 30) // stay alive

// Mock of the cadai daemon (core/API.md): same endpoints, security rules, error shapes, event
// semantics (revision per commit, replay by Last-Event-ID) as the real one, driven by a scenario.
// Used by the unit/integration tests and by the Electron end-to-end tests.
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto'
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { statSync } from 'node:fs'
import { extname, join } from 'node:path'
import { makeBoxGlb } from './glb.mjs'
import { createPrintMock } from './print.mjs'
import { REAL_SKIPS, realArtifactsFor, realDelivery, realFailingGate, realGate } from './real-shape.mjs'

export const STATION_ORDER = [
  'intake',
  'analysis',
  'route',
  'build',
  'numeric_verify',
  'visual_verify',
  'mesh_prep',
  'printability',
  'slice',
  'feedback',
  'deliver'
]
const ADVANCING = new Set(['passed', 'passed_waived', 'skipped'])
const VERSION = '0.0.0-mock'
const PRINT_STATIONS = new Set(['printability', 'slice', 'feedback'])
const DECISION_PREFIXES = ['brief.approve.', 'print_setup_', 'print_bed_', 'feedback.', 'visual_review']
const isDecision = (id) => DECISION_PREFIXES.some((p) => id.startsWith(p))

/**
 * @typedef {object} Scenario
 * @property {number} [stationMs]     time each station takes (default 150)
 * @property {string|null} [failAt]   station whose FIRST attempt fails its gate
 * @property {string|null} [askAt]    station that asks `questions` until they are answered
 * @property {{id:string,text:string,unit?:string|null,options?:string[]}[]} [questions]
 * @property {number} [notReadyMs]    `/v1/health` reports ready:false for this long
 * @property {number} [pingMs]        SSE ping period (default 15000)
 * @property {boolean} [waivable]     the failing check can be accepted (default true)
 * @property {string|null} [fixStation] station the failing check says the fix belongs to (default 'build')
 * @property {boolean} [crashOnAdvance] the process dies when a run is advanced
 * @property {string|null} [agentAt]   station that asks Claude for `agentWork` until it is submitted (`waiting_agent`)
 * @property {{id:string,kind:string,instructions:string}[]} [agentWork] default: one `design_brief`
 * @property {boolean} [reviseAfterAnswer] every answer of the user asks Claude for a NEW version of each agent work (the user's real case: "VALUE CHANGE ... submit the complete updated brief")
 * @property {string} [checkMessage]  message of the failing check (default: a Turkish sentence)
 * @property {string} [fixHint]       fix hint of the failing check
 * @property {number} [maxInputBytes] size limit of an input file (default 200 MiB)
 * @property {boolean} [realArtifacts] artifacts and gates in the shape of the REAL stations (brief.json, geometry.json, real GLB, renders, delivery report; skipped stations)
 * @property {number} [mcp]           1: `GET /v1/clients` lists a connected MCP client (set live via /scenario?mcp=1); 2: one that was seen 5 minutes ago and is gone
 * @property {string} [mcpName]      optional `name` the listed MCP client reports (the real daemon does not send one yet)
 */

const DECISION_ID = '[A-Za-z0-9_-]+'
/** The routes of core/daemon/user_decisions.py (+ the user's inputs) that need the decision key in `required` mode. */
const DECISION_ROUTES = [
  ['POST', new RegExp(`^/v1/runs/${DECISION_ID}/answers$`)],
  ['POST', new RegExp(`^/v1/runs/${DECISION_ID}/waive$`)],
  ['PUT', /^\/v1\/settings$/],
  ['PUT', /^\/v1\/settings\/allowed-folders$/],
  ['PUT', /^\/v1\/print\/setup$/],
  ['PUT', /^\/v1\/print\/calibration$/],
  ['PUT', new RegExp(`^/v1/runs/${DECISION_ID}/options$`)],
  ['POST', /^\/v1\/print\/slicer\/update$/],
  ['POST', new RegExp(`^/v1/runs/${DECISION_ID}/inputs$`)]
]

/**
 * `decisionKeyMode`: null = a daemon that knows no decision key; 'optional' | 'required' like the real one.
 * The key is in `api.decisionKey` (the CLI puts it in the stdout handshake only).
 */
export function createMockDaemon({
  scenario = {},
  origins = ['app://cadai'],
  port = 0,
  decisionKeyMode = null
} = {}) {
  /** @type {Scenario} */
  const sc = {
    stationMs: 150,
    failAt: null,
    askAt: null,
    agentAt: null,
    agentWork: [
      {
        id: 'design_brief',
        kind: 'design_brief',
        instructions: 'Submit the design brief as JSON (cadai_core.brief.DesignBrief) through line.submit.'
      }
    ],
    maxInputBytes: 200 * 1024 * 1024,
    waivable: true,
    fixStation: 'build',
    notReadyMs: 0,
    pingMs: 15_000,
    crashOnAdvance: false,
    questions: [
      {
        id: 'wall_mm',
        text: 'Duvar kalınlığı kaç mm?',
        unit: 'mm',
        options: ['2,0 · ince', '3,5 · standart']
      }
    ],
    ...scenario
  }
  const token = randomBytes(32).toString('base64url')
  const startedAt = Date.now()
  const projects = new Map()
  const runs = new Map()
  const stats = {
    sseConnects: [],
    sseOpen: 0,
    requests: 0,
    decisionsKeyed: 0,
    decisionsRefused: 0,
    keyLeaks: 0
  }
  const decisionKey = randomBytes(32).toString('base64url')
  const allowedFolders = { folders: [], defaults: ['/Users/test/Desktop', '/Users/test/Documents'] }
  const sseSockets = new Set()
  let holdSseUntil = 0
  let idCounter = 0
  const newId = (p) => `${p}${Date.now().toString(36)}${(++idCounter).toString(36)}`
  const glb = makeBoxGlb()
  /** @type {ReturnType<typeof createPrintMock> | null} */
  let printMock = null

  // ------------------------------------------------------------------ engine
  const now = () => new Date().toISOString()
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

  function commit(ctl, mutate, specs) {
    const run = ctl.run
    const before = run.status
    mutate(run)
    const list = [...specs]
    if (run.status !== before) list.push(['run_status', null, null, { status: run.status, previous: before }])
    run.revision += 1
    for (const [type, station, attempt, payload] of list) {
      ctl.events.push({
        seq: ctl.events.length + 1,
        run_id: run.id,
        type,
        at: now(),
        station,
        attempt,
        payload: { ...payload, revision: run.revision }
      })
    }
    run.last_event_seq = ctl.events.length
    publish(ctl)
  }

  function emit(ctl, type, station, attempt, payload) {
    ctl.events.push({
      seq: ctl.events.length + 1,
      run_id: ctl.run.id,
      type,
      at: now(),
      station,
      attempt,
      payload
    })
    ctl.run.last_event_seq = ctl.events.length
    publish(ctl)
  }

  function publish(ctl) {
    for (const sub of ctl.subs) sub()
  }

  function createRun(projectId) {
    const run = {
      schema_version: 3,
      id: newId('run'),
      project_id: projectId,
      created_at: now(),
      status: 'idle',
      route: null,
      stations: STATION_ORDER.map((id) => ({ id, status: 'pending', attempts: [] })),
      revision: 0,
      last_event_seq: 0
    }
    const ctl = {
      run,
      events: [],
      subs: new Set(),
      answers: {},
      artifacts: [],
      submissions: [],
      cancel: false,
      driving: false,
      inputs: 0
    }
    runs.set(run.id, ctl)
    commit(ctl, () => {}, [['run_created', null, null, { project_id: projectId }]])
    return ctl
  }

  const blocking = (run) => run.stations.find((s) => !ADVANCING.has(s.status))

  function summaryOf(run) {
    const halted = run.stations.find(
      (s) => s.status === 'failed' || s.status === 'waiting_user' || s.status === 'waiting_agent'
    )
    let block = null
    if (['halted', 'waiting_user', 'waiting_agent'].includes(run.status) && halted) {
      const attempt = halted.attempts.at(-1)
      block = {
        station: halted.id,
        attempt: attempt?.attempt ?? 0,
        summary: attempt?.gate?.summary ?? `${halted.id} is ${halted.status}`,
        checks: (attempt?.gate?.checks ?? [])
          .filter((c) => c.required && c.status !== 'passed')
          .map(({ id, status, expected, actual, message, fix_hint, fix_station, waivable }) => ({
            id,
            status,
            expected,
            actual,
            message,
            fix_hint,
            fix_station,
            waivable
          })),
        questions: (attempt?.questions ?? []).map((q) => ({ ...q, decision: isDecision(q.id) })),
        work: attempt?.work ?? [],
        error: attempt?.error ?? null
      }
    }
    return {
      human_decisions: printMock?.state.settings.human_decisions ?? 'app_only',
      run_id: run.id,
      project_id: run.project_id,
      status: run.status,
      revision: run.revision,
      route: run.route,
      halted_at: halted?.id ?? null,
      stations: run.stations.map((s) => ({
        id: s.id,
        status: s.status,
        attempts: s.attempts.length,
        ...(s.status === 'passed_waived' ? { waived: s.attempts.at(-1).waivers.length } : {})
      })),
      blocking: block
    }
  }

  function addArtifact(ctl, kind, path, station, attempt, bytes, meta = {}) {
    const art = {
      id: newId('art'),
      kind,
      path,
      sha256: createHash('sha256').update(bytes).digest('hex'),
      size_bytes: bytes.length,
      station,
      attempt,
      meta
    }
    ctl.artifacts.push({ ...art, current: true, bytes })
    emit(ctl, 'artifact_added', station, attempt, { artifact: art })
    return art
  }

  /** Claude's work for a station: still missing -> waiting_agent; a "bad" submission -> the gate fails. */
  function judgeSubmissions(ctl, sid) {
    const all = (workId) => ctl.submissions.filter((x) => x.station === sid && x.work_id === workId)
    const latest = (workId) => all(workId).at(-1)
    const needed = 1 + (sc.reviseAfterAnswer ? (ctl.answerRounds ?? 0) : 0)
    const missing = sc.agentWork.filter((w) => all(w.id).length < needed)
    if (missing.length > 0) return { status: 'waiting_agent', work: missing }
    const bad = sc.agentWork.filter((w) => latest(w.id).content.trim().toLowerCase() === 'bad')
    if (bad.length > 0) {
      return {
        status: 'failed',
        gate: {
          summary: `${sid}: the submission was not accepted`,
          checks: bad.map((w) => ({
            id: `${w.id}.valid`,
            label: 'Gönderim geçerliliği',
            status: 'failed',
            required: true,
            expected: null,
            actual: null,
            tolerance: null,
            unit: null,
            message: "Claude'un gönderdiği iş geçersiz: şemaya uymuyor.",
            fix_hint: 'Claude düzeltilmiş işi yeniden göndermeli, sonra hat yeniden denenmeli.',
            fix_station: null,
            waivable: false
          }))
        }
      }
    }
    return null
  }

  async function attempt(ctl, sid) {
    const run = ctl.run
    const st = run.stations.find((s) => s.id === sid)
    const number = st.attempts.length + 1
    const record = {
      attempt: number,
      started_at: now(),
      finished_at: null,
      status: 'running',
      gate: null,
      questions: [],
      work: [],
      skipped_reason: null,
      error: null,
      artifact_ids: [],
      waivers: [],
      current: true
    }
    commit(ctl, () => {
      st.status = 'running'
      st.attempts.push(record)
      run.status = 'running'
    }, [['station_started', sid, number, {}]])

    for (let step = 1; step <= 3; step++) {
      emit(ctl, 'station_progress', sid, number, { message: `${sid}: adım ${step}/3`, fraction: step / 3 })
      await sleep(sc.stationMs / 3)
    }

    let status = 'passed'
    let gate = null
    let questions = []
    let work = []
    let skippedReason = null
    const agent = sid === sc.agentAt ? judgeSubmissions(ctl, sid) : null
    const pm = sc.print && PRINT_STATIONS.has(sid) ? printMock.station(ctl, sid, number) : null
    const pmIds = pm?.artifacts ?? []
    if (pm) {
      status = pm.status
      gate = pm.gate ?? null
      questions = pm.questions ?? []
      work = pm.work ?? []
      skippedReason = pm.skippedReason ?? null
    } else if (sc.realArtifacts && sid in REAL_SKIPS) {
      status = 'skipped'
      skippedReason = REAL_SKIPS[sid]
    } else if (agent?.status === 'waiting_agent') {
      status = 'waiting_agent'
      work = agent.work
    } else if (agent?.status === 'failed') {
      status = 'failed'
      gate = agent.gate
    } else if (sid === sc.askAt && !sc.questions.every((q) => q.id in ctl.answers)) {
      status = 'waiting_user'
      questions = sc.questions
        .filter((q) => !(q.id in ctl.answers))
        .map((q) => ({ unit: null, options: [], ...q }))
    } else if (
      sid === sc.failAt &&
      number === 1 + st.attempts.filter((a) => a.status === 'passed').length * 0 &&
      !ctl.failedOnce?.has(sid)
    ) {
      ;(ctl.failedOnce ??= new Set()).add(sid)
      status = 'failed'
      gate = {
        summary: `${sid} gate failed (mock)`,
        checks: [
          {
            id: 'hole.2.position',
            label: 'Delik 2 konumu (X)',
            status: 'failed',
            required: true,
            expected: 45,
            actual: 42.4,
            tolerance: 0.1,
            unit: 'mm',
            message: sc.checkMessage ?? 'Delik 2 merkezi 2,60 mm sola kaymış (sapma −2,60 mm).',
            fix_hint: sc.fixHint ?? 'hole_pitch parametresini 30,00 mm yapıp yeniden çalıştır.',
            fix_station: sc.fixStation,
            waivable: sc.waivable
          },
          {
            id: 'wall.min',
            label: 'Duvar kalınlığı (en az)',
            status: 'not_checked',
            required: false,
            expected: null,
            actual: null,
            tolerance: null,
            unit: 'mm',
            message: 'Ölçüm için kesit alınamadı.',
            fix_hint: null,
            fix_station: null,
            waivable: true
          },
          {
            id: 'volume',
            label: 'Hacim',
            status: 'passed',
            required: true,
            expected: 14920,
            actual: 14921.5,
            tolerance: 50,
            unit: 'mm³',
            message: null,
            fix_hint: null,
            fix_station: null,
            waivable: false
          }
        ]
      }
    } else {
      gate = {
        summary: `${sid} gate passed`,
        checks: [
          {
            id: `${sid}.ok`,
            label: `${sid} kontrolü`,
            status: 'passed',
            required: true,
            expected: null,
            actual: null,
            tolerance: null,
            unit: null,
            message: null,
            fix_hint: null,
            fix_station: null,
            waivable: false
          }
        ]
      }
    }

    if (sc.realArtifacts && gate && !pm) {
      // The gates the real stations produced: a numeric stop is the real "two holes 4 mm too high" one.
      const real = status === 'failed' ? realFailingGate(sid) : status === 'passed' ? realGate(sid) : null
      if (real) gate = { summary: real.summary, checks: real.checks }
    }

    const artifactIds = [...pmIds]
    if (
      sc.realArtifacts &&
      (status === 'passed' || (status === 'waiting_agent' && sid === 'visual_verify'))
    ) {
      if (sid === 'deliver') {
        const { doc, copies } = realDelivery(ctl, printMock.deliveryPrint(ctl))
        const json = Buffer.from(JSON.stringify(doc, null, 2))
        artifactIds.push(
          addArtifact(ctl, 'report', 'stations/10-deliver/attempt-1/delivery.json', sid, number, json, {
            role: 'delivery'
          }).id
        )
        artifactIds.push(
          addArtifact(
            ctl,
            'report',
            'stations/10-deliver/attempt-1/delivery.md',
            sid,
            number,
            Buffer.from('# Teslim raporu\n'),
            { role: 'delivery_md' }
          ).id
        )
        if (process.env.CADAI_DATA_DIR) {
          const dir = join(
            process.env.CADAI_DATA_DIR,
            'projects',
            run.project_id,
            'runs',
            run.id,
            'deliverables'
          )
          rmSync(dir, { recursive: true, force: true })
          mkdirSync(dir, { recursive: true })
          for (const c of copies) writeFileSync(join(dir, c.name), c.bytes)
        }
      } else {
        for (const a of realArtifactsFor(sid))
          artifactIds.push(addArtifact(ctl, a.kind, a.path, sid, number, a.bytes, a.meta).id)
      }
    } else if (status === 'passed' && sid === 'build') {
      const art = addArtifact(ctl, 'glb', `${sid}/model.glb`, sid, number, glb)
      artifactIds.push(art.id)
    }
    if (status === 'passed' && sid === 'deliver') {
      artifactIds.push(
        addArtifact(ctl, 'report', `${sid}/rapor.txt`, sid, number, Buffer.from('teslim raporu\n')).id
      )
    }

    commit(ctl, () => {
      const rec = st.attempts.at(-1)
      Object.assign(rec, {
        finished_at: now(),
        status,
        gate,
        questions,
        work,
        artifact_ids: artifactIds,
        skipped_reason: skippedReason
      })
      st.status = status
      if (status === 'passed' && sid === 'route') run.route = 'parametric'
      if (status === 'failed') run.status = 'halted'
      else if (status === 'waiting_user') run.status = 'waiting_user'
      else if (status === 'waiting_agent') run.status = 'waiting_agent'
      else if (run.stations.every((s) => ADVANCING.has(s.status))) run.status = 'completed'
    }, [
      [
        'station_finished',
        sid,
        number,
        { status, error: null, gate_passed: gate ? status === 'passed' : null, will_retry: false }
      ]
    ])
  }

  async function drive(ctl) {
    if (ctl.driving) return
    ctl.driving = true
    try {
      for (;;) {
        const run = ctl.run
        if (ctl.cancel || run.status === 'cancelled') return
        const block = blocking(run)
        if (!block) {
          if (run.status !== 'completed')
            commit(ctl, () => {
              run.status = 'completed'
            }, [])
          return
        }
        if (['failed', 'waiting_user', 'waiting_agent'].includes(block.status)) return
        await attempt(ctl, block.id)
      }
    } finally {
      ctl.driving = false
    }
  }

  function invalidate(ctl, station, reason, extra = {}) {
    printMock?.onInvalidate(ctl, station)
    const run = ctl.run
    const idx = STATION_ORDER.indexOf(station)
    const ids = STATION_ORDER.slice(idx)
    commit(ctl, () => {
      for (const s of run.stations.slice(idx)) {
        s.status = 'pending'
        s.attempts = s.attempts.map((a) => ({ ...a, current: false }))
      }
      for (const a of ctl.artifacts) if (ids.includes(a.station)) a.current = false
      if (idx <= STATION_ORDER.indexOf('route')) run.route = null
      run.status = 'running'
    }, [['run_invalidated', station, null, { from_station: station, reason, stations: ids, ...extra }]])
  }

  // ------------------------------------------------------------------ HTTP
  class HttpError extends Error {
    constructor(status, code, message, hint = null) {
      super(message)
      Object.assign(this, { status, code, hint })
    }
  }
  const conflict = (run) => {
    const hints = {
      idle: 'advance (start the line)',
      running: 'wait for the run to leave running, or cancel',
      halted: 'retry, rerun, or cancel',
      waiting_user: 'answers (POST /answers), or cancel',
      waiting_agent: 'submissions (POST /submissions) then advance, or cancel',
      completed: 'rerun from a station; the run cannot be advanced or retried',
      cancelled: 'nothing: create a new run'
    }
    return new HttpError(409, 'conflict', `run is ${run.status}`, hints[run.status])
  }

  // core/API.md "Input files from the AI": extension allow-list, regular file <= 200 MiB, no credential folders.
  const IMAGE_EXT = ['png', 'jpg', 'jpeg', 'webp', 'heic', 'gif', 'bmp', 'tif', 'tiff']
  const FILE_EXT = [
    'stl',
    'step',
    'stp',
    '3mf',
    'obj',
    'ply',
    'glb',
    'dxf',
    'svg',
    'pdf',
    'txt',
    'md',
    'json',
    'csv'
  ]
  const FORBIDDEN_DIRS = ['.ssh', '.aws', '.gnupg', '.config', '.claude', 'Keychains']
  function checkInputFile(kind, path) {
    const parts = path.split('/').filter(Boolean)
    if (parts.some((c) => FORBIDDEN_DIRS.includes(c) || c.startsWith('.env'))) {
      throw new HttpError(
        400,
        'invalid_request',
        'This location cannot be used as an input: it may hold credentials or settings.',
        'Copy the file to another folder (for example Documents) and add it from there.'
      )
    }
    const ext = extname(path).slice(1).toLowerCase()
    const allowed = kind === 'image' ? IMAGE_EXT : FILE_EXT
    if (!allowed.includes(ext)) {
      throw new HttpError(
        400,
        'invalid_request',
        `File type ".${ext}" is not accepted as ${kind === 'image' ? 'an image' : 'a file'} input.`,
        `Accepted ${kind === 'image' ? 'images' : 'files'}: ${allowed.join(', ')}.`
      )
    }
    let st
    try {
      st = statSync(path)
    } catch {
      throw new HttpError(400, 'invalid_request', 'File not found.', 'Check the path and try again.')
    }
    if (!st.isFile())
      throw new HttpError(
        400,
        'invalid_request',
        'The path is not a regular file.',
        'Pick a file, not a folder.'
      )
    if (st.size > sc.maxInputBytes) {
      throw new HttpError(
        400,
        'invalid_request',
        `The file is larger than ${Math.round(sc.maxInputBytes / 1024 / 1024)} MiB.`,
        'Reduce the file size or split it.'
      )
    }
  }

  const accepted = (run) => ({ run_id: run.id, revision: run.revision, status: run.status })

  function checkSecurity(req, requireToken) {
    const host = req.headers.host ?? ''
    if (!new Set([`127.0.0.1:${actualPort}`, `localhost:${actualPort}`]).has(host))
      throw new HttpError(403, 'forbidden', 'Host not allowed')
    const origin = req.headers.origin
    if (origin !== undefined && !origins.includes(origin))
      throw new HttpError(403, 'forbidden', 'Origin not allowed')
    if (!requireToken) return
    const auth = req.headers.authorization ?? ''
    const given = Buffer.from(auth.startsWith('Bearer ') ? auth.slice(7) : '')
    const want = Buffer.from(token)
    if (given.length !== want.length || !timingSafeEqual(given, want))
      throw new HttpError(401, 'unauthorized', 'Missing or wrong token')
  }

  async function readJson(req) {
    const chunks = []
    for await (const c of req) chunks.push(c)
    if (chunks.length === 0) return {}
    try {
      return JSON.parse(Buffer.concat(chunks).toString('utf8'))
    } catch {
      throw new HttpError(400, 'invalid_request', 'Body is not valid JSON', 'send a JSON object')
    }
  }

  const getCtl = (rid) => {
    const ctl = runs.get(rid)
    if (!ctl) throw new HttpError(404, 'not_found', `unknown run ${rid}`)
    return ctl
  }

  function cors(req, res) {
    const origin = req.headers.origin
    if (origin && origins.includes(origin)) {
      res.setHeader('Access-Control-Allow-Origin', origin)
      res.setHeader('Vary', 'Origin')
      res.setHeader('Access-Control-Allow-Headers', 'Authorization, Content-Type, Last-Event-ID')
      res.setHeader('Access-Control-Allow-Methods', 'GET, POST, PUT, OPTIONS')
    }
  }

  const send = (res, status, body) => {
    res.writeHead(status, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify(body))
  }

  function serveEvents(req, res, ctl, url) {
    if (Date.now() < holdSseUntil)
      throw new HttpError(503, 'internal', 'event stream temporarily unavailable')
    const header = req.headers['last-event-id']
    const after = Number(header ?? url.searchParams.get('after') ?? 0) || 0
    stats.sseConnects.push({ run_id: ctl.run.id, lastEventId: header ?? null })
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      Connection: 'keep-alive'
    })
    res.write(': open\n\n')
    let sent = after
    const flush = () => {
      for (const ev of ctl.events) {
        if (ev.seq > sent) {
          res.write(`id: ${ev.seq}\nevent: ${ev.type}\ndata: ${JSON.stringify(ev)}\n\n`)
          sent = ev.seq
        }
      }
    }
    flush()
    ctl.subs.add(flush)
    stats.sseOpen += 1
    sseSockets.add(res.socket)
    const ping = setInterval(() => res.write(': ping\n\n'), sc.pingMs)
    const done = () => {
      clearInterval(ping)
      if (ctl.subs.delete(flush)) stats.sseOpen -= 1
      sseSockets.delete(res.socket)
    }
    req.on('close', done)
  }

  printMock = createPrintMock(sc, { HttpError, send, readJson, newId, addArtifact })
  const server = createServer(async (req, res) => {
    stats.requests += 1
    try {
      const url = new URL(req.url ?? '/', 'http://x')
      const path = url.pathname
      cors(req, res)
      if (req.method === 'OPTIONS') {
        checkSecurity(req, false)
        res.writeHead(204)
        return res.end()
      }
      const isHealth = path === '/v1/health'
      checkSecurity(req, !isHealth)
      // A request that carries the key anywhere but the header is a leak (the renderer must never hold it).
      if (decisionKeyMode && (req.url ?? '').includes(decisionKey)) stats.keyLeaks += 1
      if (decisionKeyMode && DECISION_ROUTES.some(([mm, re]) => mm === req.method && re.test(path))) {
        const sent = req.headers['x-cadai-decision-key']
        if (sent !== undefined && sent !== decisionKey) {
          stats.decisionsRefused += 1
          throw new HttpError(403, 'forbidden', 'the decision key is wrong', 'send the key of this daemon')
        }
        if (sent === undefined && decisionKeyMode === 'required') {
          stats.decisionsRefused += 1
          throw new HttpError(
            403,
            'decision_key_required',
            'decision not possible: this daemon was not started by the app, so the app has no decision key',
            'start the app first, or restart the daemon from the app'
          )
        }
        if (sent !== undefined) stats.decisionsKeyed += 1
      }
      if (path === '/v1/settings/allowed-folders') {
        if (m0(req) === 'GET') return send(res, 200, allowedFolders)
        if (m0(req) === 'PUT') {
          const body = await readJson(req)
          if (!Array.isArray(body.folders) || body.folders.some((f) => typeof f !== 'string'))
            throw new HttpError(400, 'invalid_request', 'folders must be a list of paths')
          const bad = body.folders.find((f) => /\.ssh|\.aws|\/Library\b/.test(f))
          if (bad)
            throw new HttpError(
              400,
              'invalid_request',
              `This folder cannot be allowed: ${bad} may hold credentials.`,
              'choose a folder of your own files'
            )
          allowedFolders.folders = body.folders
          return send(res, 200, allowedFolders)
        }
      }
      if (path === '/v1/settings' && req.method === 'GET' && decisionKeyMode)
        return send(res, 200, { ...printMock.state.settings, decision_key: decisionKeyMode })
      const m = req.method

      if (isHealth) {
        return send(res, 200, {
          status: 'ok',
          version: VERSION,
          schema_version: 3,
          ready: Date.now() - startedAt >= sc.notReadyMs
        })
      }
      if (path === '/v1/settings' || path.startsWith('/v1/print/')) {
        if (await printMock.handle(req, res, url, m, path)) return
      }
      if (path === '/v1/clients' && m === 'GET') {
        const named = typeof sc.mcpName === 'string' ? { name: sc.mcpName } : {}
        const clients =
          sc.mcp === 1
            ? [{ kind: 'mcp', connected: true, last_seen_at: now(), ...named }]
            : sc.mcp === 2
              ? [
                  {
                    kind: 'mcp',
                    connected: false,
                    last_seen_at: new Date(Date.now() - 300_000).toISOString(),
                    ...named
                  }
                ]
              : []
        return send(res, 200, { clients })
      }
      if (path === '/v1/projects' && m === 'GET') return send(res, 200, { projects: [...projects.values()] })
      if (path === '/v1/projects' && m === 'POST') {
        const body = await readJson(req)
        if (typeof body.name !== 'string' || body.name.trim() === '') {
          throw new HttpError(
            400,
            'invalid_request',
            'name must be a non-empty string',
            'example: {"name": "L braket"}'
          )
        }
        const p = {
          schema_version: 3,
          id: newId('prj'),
          name: body.name.trim(),
          created_at: now(),
          run_ids: []
        }
        projects.set(p.id, p)
        return send(res, 201, p)
      }
      let mm = /^\/v1\/projects\/([^/]+)(\/runs)?$/.exec(path)
      if (mm) {
        const p = projects.get(decodeURIComponent(mm[1]))
        if (!p) throw new HttpError(404, 'not_found', `unknown project ${mm[1]}`)
        if (!mm[2] && m === 'GET') return send(res, 200, p)
        if (mm[2] && m === 'POST') {
          const ctl = createRun(p.id)
          p.run_ids.push(ctl.run.id)
          return send(res, 201, ctl.run)
        }
      }
      mm = /^\/v1\/runs\/([^/]+)(?:\/(.*))?$/.exec(path)
      if (mm) {
        const ctl = getCtl(decodeURIComponent(mm[1]))
        const run = ctl.run
        const sub = mm[2] ?? ''
        if (sub === '' && m === 'GET') return send(res, 200, run)
        if (sub === 'summary' && m === 'GET') return send(res, 200, summaryOf(run))
        if (sub === 'events' && m === 'GET') return serveEvents(req, res, ctl, url)
        if (sub === 'options' && (await printMock.options(ctl, req, res, m))) return
        if (sub === 'inputs' && m === 'POST') {
          const body = await readJson(req)
          const first = run.stations[0]
          if (ADVANCING.has(first.status))
            throw new HttpError(409, 'conflict', 'intake has already passed', 'start a new run')
          if (body.kind === 'text') {
            if (typeof body.text !== 'string' || !body.text.trim())
              throw new HttpError(400, 'invalid_request', 'text must be non-empty')
            addArtifact(ctl, 'input_text', `inputs/${++ctl.inputs}.txt`, 'intake', 1, Buffer.from(body.text))
          } else if (body.kind === 'image' || body.kind === 'file') {
            if (typeof body.path !== 'string' || !body.path.startsWith('/')) {
              throw new HttpError(
                400,
                'invalid_request',
                'path must be an absolute path',
                'example: {"kind":"file","path":"/home/me/part.step"}'
              )
            }
            checkInputFile(body.kind, body.path)
            addArtifact(
              ctl,
              body.kind === 'image' ? 'input_image' : 'input_file',
              `inputs/${body.path.split('/').pop()}`,
              'intake',
              1,
              Buffer.from(body.path)
            )
          } else throw new HttpError(400, 'invalid_request', 'kind must be text, image or file')
          return send(res, 201, { input_id: newId('inp') })
        }
        if (sub === 'advance' && m === 'POST') {
          if (
            !['idle', 'halted', 'waiting_agent'].includes(run.status) ||
            (run.status === 'halted' && !ctl.run.stations.some((s) => s.status === 'pending'))
          )
            throw conflict(run)
          if (sc.crashOnAdvance) process.exit(1)
          // Advancing a run that waits for Claude re-runs that station with what Claude has submitted.
          const waitingAgent = run.stations.find((s) => s.status === 'waiting_agent')
          if (run.status === 'waiting_agent' && waitingAgent) invalidate(ctl, waitingAgent.id, 'advance')
          const out = accepted(run)
          void drive(ctl)
          return send(res, 202, out)
        }
        if ((sub === 'retry' || sub === 'rerun') && m === 'POST') {
          const body = await readJson(req)
          if (run.status === 'running' || run.status === 'cancelled') throw conflict(run)
          const halted = run.stations.find(
            (s) => s.status === 'failed' || s.status === 'waiting_user' || s.status === 'waiting_agent'
          )
          const target = body.station ?? halted?.id
          if (sub === 'retry' && run.status !== 'halted') throw conflict(run)
          if (!STATION_ORDER.includes(target))
            throw new HttpError(
              400,
              'invalid_request',
              'station is required',
              'example: {"station": "build"}'
            )
          const block = blocking(run)
          if (block && STATION_ORDER.indexOf(target) > STATION_ORDER.indexOf(block.id)) {
            throw new HttpError(409, 'conflict', `${target} has not run yet`, `the line stops at ${block.id}`)
          }
          invalidate(ctl, target, sub === 'retry' ? 'retry' : 'rerun_from')
          const out = accepted(ctl.run)
          void drive(ctl)
          return send(res, 202, out)
        }
        if (sub === 'answers' && m === 'POST') {
          const body = await readJson(req)
          if (run.status !== 'waiting_user') throw conflict(run)
          const waiting = run.stations.find((s) => s.status === 'waiting_user')
          const asked = new Set(waiting.attempts.at(-1).questions.map((q) => q.id))
          const given = body.answers
          if (typeof given !== 'object' || given === null || Object.keys(given).length === 0) {
            throw new HttpError(
              400,
              'invalid_request',
              'answers must be a non-empty object',
              'example: {"answers": {"wall_mm": "3.5"}}'
            )
          }
          if (
            (req.headers['x-cadai-client'] ?? '').toLowerCase() === 'mcp' &&
            printMock.state.settings.human_decisions === 'app_only' &&
            Object.keys(given).some(isDecision)
          )
            throw new HttpError(
              403,
              'forbidden',
              'this question is a decision only the user answers',
              'ask the user to answer it in the app'
            )
          const unknown = Object.keys(given).filter((k) => !asked.has(k))
          if (unknown.length > 0)
            throw new HttpError(400, 'invalid_request', `unknown question ids: ${unknown.join(', ')}`)
          Object.assign(ctl.answers, given)
          ctl.lastAnswers = { ...ctl.answers }
          ctl.answerRounds = (ctl.answerRounds ?? 0) + 1
          invalidate(ctl, waiting.id, 'answer', { answered: Object.keys(given).sort() })
          const out = accepted(ctl.run)
          void drive(ctl)
          return send(res, 202, out)
        }
        if (sub === 'submissions' && m === 'POST') {
          const body = await readJson(req)
          if (!STATION_ORDER.includes(body.station))
            throw new HttpError(
              400,
              'invalid_request',
              'station is required',
              'example: {"station": "analysis"}'
            )
          if (typeof body.work_id !== 'string' || body.work_id === '')
            throw new HttpError(400, 'invalid_request', 'work_id is required')
          if (typeof body.content !== 'string' || Buffer.byteLength(body.content) > 1024 * 1024)
            throw new HttpError(400, 'invalid_request', 'content must be a UTF-8 string of at most 1 MiB')
          if (['running', 'completed', 'cancelled'].includes(run.status)) throw conflict(run)
          const kind = sc.agentWork.find((w) => w.id === body.work_id)?.kind ?? 'other'
          const mine = ctl.submissions.filter((x) => x.station === body.station && x.work_id === body.work_id)
          const submissionId = newId('sub')
          const bytes = Buffer.from(body.content)
          ctl.submissions.push({
            id: submissionId,
            station: body.station,
            work_id: body.work_id,
            content: body.content
          })
          const art = addArtifact(
            ctl,
            'submission',
            `submissions/${submissionId}.txt`,
            body.station,
            1,
            bytes,
            { submission: true, work_id: body.work_id, version: mine.length + 1 }
          )
          commit(ctl, () => {}, [
            [
              'submission_added',
              body.station,
              null,
              {
                submission_id: submissionId,
                work_id: body.work_id,
                kind,
                version: mine.length + 1,
                submission_revision: mine.length + 1,
                size_bytes: bytes.length,
                artifact_id: art.id
              }
            ]
          ])
          return send(res, 201, { submission_id: submissionId, revision: mine.length + 1 })
        }
        if (sub === 'waive' && m === 'POST') {
          const body = await readJson(req)
          const halted = run.stations.find((s) => s.status === 'failed' || s.status === 'waiting_user')
          if (
            run.status !== 'halted' ||
            !halted ||
            halted.id !== body.station ||
            !halted.attempts.at(-1)?.gate
          ) {
            throw new HttpError(
              409,
              'conflict',
              'the run is not halted at that station by a failed gate',
              'retry or rerun instead'
            )
          }
          const record = halted.attempts.at(-1)
          const ids = Array.isArray(body.check_ids) ? [...new Set(body.check_ids)] : []
          const reason = typeof body.reason === 'string' ? body.reason.trim() : ''
          if (reason.length < 3)
            throw new HttpError(400, 'invalid_request', 'reason needs at least 3 characters')
          if (ids.length === 0) throw new HttpError(400, 'invalid_request', 'no check ids given')
          const blockingIds = new Set(
            record.gate.checks.filter((c) => c.required && c.status !== 'passed').map((c) => c.id)
          )
          for (const id of ids) {
            const check = record.gate.checks.find((c) => c.id === id)
            if (!check) throw new HttpError(400, 'invalid_request', `unknown check ${JSON.stringify(id)}`)
            if (!blockingIds.has(id))
              throw new HttpError(400, 'invalid_request', `check ${JSON.stringify(id)} is not blocking`)
            if (!check.waivable)
              throw new HttpError(400, 'invalid_request', `check ${JSON.stringify(id)} cannot be waived`)
          }
          const waived = new Set([...record.waivers.map((w) => w.check_id), ...ids])
          const remaining = [...blockingIds].filter((id) => !waived.has(id)).sort()
          const status = remaining.length === 0 ? 'passed_waived' : 'failed'
          commit(ctl, () => {
            record.waivers.push(...ids.map((check_id) => ({ check_id, reason, at: now() })))
            record.status = status
            halted.status = status
          }, [['station_waived', halted.id, record.attempt, { check_ids: ids, reason, status, remaining }]])
          return send(res, 200, run)
        }
        if (sub === 'cancel' && m === 'POST') {
          ctl.cancel = true
          if (!['completed', 'cancelled'].includes(run.status))
            commit(ctl, () => {
              run.status = 'cancelled'
            }, [])
          return send(res, 200, run)
        }
        if (sub === 'artifacts' && m === 'GET') {
          const kind = url.searchParams.get('kind')
          const station = url.searchParams.get('station')
          const current = url.searchParams.get('current') === 'true'
          const list = ctl.artifacts
            .filter(
              (a) =>
                (!kind || a.kind === kind) && (!station || a.station === station) && (!current || a.current)
            )
            .map(({ current: _c, bytes: _b, ...art }) => art)
          return send(res, 200, { artifacts: list })
        }
        const am = /^artifacts\/([^/]+)\/content$/.exec(sub)
        if (am && m === 'GET') {
          const art = ctl.artifacts.find((a) => a.id === decodeURIComponent(am[1]))
          if (!art) throw new HttpError(404, 'not_found', `unknown artifact ${am[1]}`)
          res.writeHead(200, {
            'Content-Type': art.kind === 'glb' ? 'model/gltf-binary' : 'application/octet-stream',
            ETag: `"${art.sha256}"`,
            'Content-Length': art.bytes.length
          })
          return res.end(art.bytes)
        }
      }
      throw new HttpError(404, 'not_found', `no route for ${m} ${path}`)
    } catch (err) {
      if (res.headersSent) return
      if (err instanceof HttpError)
        return send(res, err.status, { error: { code: err.code, message: err.message, hint: err.hint } })
      send(res, 500, { error: { code: 'internal', message: 'unexpected error', hint: null } })
    }
  })

  const m0 = (req) => req.method
  let actualPort = 0
  const api = {
    token,
    decisionKey: decisionKeyMode ? decisionKey : null,
    get port() {
      return actualPort
    },
    scenario: sc,
    /** Destroys every open SSE connection (the daemon stays up). */
    dropSse() {
      for (const s of sseSockets) s.destroy()
    },
    /** Refuses new SSE connections for `ms`, so events pile up while the client is offline. */
    holdSse(ms) {
      holdSseUntil = Date.now() + ms
    },
    stats: () => ({
      pid: process.pid,
      sseConnects: stats.sseConnects,
      sseOpen: stats.sseOpen,
      requests: stats.requests,
      decisionsKeyed: stats.decisionsKeyed,
      decisionsRefused: stats.decisionsRefused,
      keyLeaks: stats.keyLeaks,
      allowedFolders: allowedFolders.folders,
      runs: [...runs.values()].map((c) => ({
        id: c.run.id,
        status: c.run.status,
        revision: c.run.revision,
        lastSeq: c.events.length,
        answers: c.answers,
        submissions: c.submissions.length
      }))
    }),
    start: () =>
      new Promise((resolve) => {
        server.listen(port, '127.0.0.1', () => {
          actualPort = server.address().port
          resolve(actualPort)
        })
      }),
    stop: () =>
      new Promise((resolve) => {
        for (const s of sseSockets) s.destroy()
        printMock?.dispose()
        server.close(() => resolve())
        server.closeAllConnections?.()
      })
  }
  return api
}

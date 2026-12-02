// The print side of the mock daemon (core/API.md "phase 3"): /v1/print/*, /v1/runs/{rid}/options,
// /v1/settings and the three print stations (printability, slice, feedback) in the shape of the real ones.
//
// Switched on by the scenario key `print` (any truthy value); everything else is a scenario knob:
//   slicer       'ready' (default) | 'missing'   the slicer is installed / has to be installed (POST update)
//   slicerFail   null | 'offline' | 'checksum' | 'smoke'   how the next install/update ends (clear it to retry)
//   slicerNew    a version string: `?check=true` reports it as an update
//   downloadMs   how long the fake download takes (default 1200)
//   printFlow    'ok' (default) | 'blocking' | 'needs_setting' | 'verify_mismatch' | 'suggest'
//   setupSaved   0/1: a confirmed default setup exists at start
//   badTemps     1: the setup card carries a plausibility warning (PETG on a 45 degree plate)
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const FIXTURE = join(
  new URL('../fixtures/real-lbracket', import.meta.url).pathname,
  'projects/p_0488e9bfb82805107b4fc178/runs/r_2f51aaf48db23f94db7dacbf/stations/03-build/attempt-3/geometry.json'
)

const MACHINES = [
  ['Prusa', 'Prusa MK4S 0.4 nozzle', 0.4, [250, 210, 220]],
  ['Prusa', 'Prusa MK4S 0.6 nozzle', 0.6, [250, 210, 220]],
  ['Prusa', 'Prusa MK3S 0.4 nozzle', 0.4, [250, 210, 210]],
  ['Prusa', 'Prusa MINI 0.4 nozzle', 0.4, [180, 180, 180]],
  ['BBL', 'Bambu Lab X1 Carbon 0.4 nozzle', 0.4, [256, 256, 256]],
  ['BBL', 'Bambu Lab A1 mini 0.4 nozzle', 0.4, [180, 180, 180]],
  ['Creality', 'Creality Ender-3 V3 SE 0.4 nozzle', 0.4, [220, 220, 250]],
  ['Creality', 'Creality K1 0.4 nozzle', 0.4, [220, 220, 250]],
  ['Voron', 'Voron 2.4 350 0.4 nozzle', 0.4, [350, 350, 330]]
].map(([vendor, name, nozzle, volume]) => ({ vendor, name, nozzle, volume }))

// material -> [nozzle, nozzle first layer, plates [plate, temp, first layer]]
const MATERIALS = {
  PLA: [
    215,
    220,
    [
      ['Cool Plate', 35, 35],
      ['Textured PEI Plate', 60, 60]
    ]
  ],
  PETG: [
    240,
    245,
    [
      ['Textured PEI Plate', 70, 70],
      ['High Temp Plate', 90, 85]
    ]
  ],
  ABS: [260, 260, [['Textured PEI Plate', 100, 100]]],
  TPU: [230, 230, [['Textured PEI Plate', 50, 50]]]
}
const FILAMENTS = [
  ['Generic', 'Generic PLA', 'PLA'],
  ['Generic', 'Generic PETG', 'PETG'],
  ['Generic', 'Generic ABS', 'ABS'],
  ['Generic', 'Generic TPU', 'TPU'],
  ['Prusa', 'Prusament PETG @MK4S', 'PETG'],
  ['Prusa', 'Prusament PLA @MK4S', 'PLA'],
  ['BBL', 'Bambu PLA Basic', 'PLA'],
  ['Polymaker', 'Polymaker PolyLite PETG', 'PETG']
].map(([vendor, name, material]) => ({ vendor, name, material }))
const PROCESSES = [
  ['Prusa', '0.15mm QUALITY @MK4S 0.4', 0.15],
  ['Prusa', '0.20mm SPEED @MK4S 0.4', 0.2],
  ['Prusa', '0.28mm DRAFT @MK4S 0.4', 0.28],
  ['BBL', '0.20mm Standard @BBL X1C', 0.2],
  ['Creality', '0.20mm Standard @Creality', 0.2],
  ['Voron', '0.20mm Standard @Voron 2.4', 0.2]
].map(([vendor, name, layer]) => ({ vendor, name, layer }))

const key = (vendor, name) => `${vendor}/${name}`
const find = (list, ref) => list.find((p) => key(p.vendor, p.name) === ref)
const hash8 = (text) => createHash('sha256').update(text).digest('hex').slice(0, 8)
const num = (n, d = 1) => String(Number(n.toFixed(d))).replace('.', ',')

/** A filament is "known to fit" a machine for the same vendor family or a Generic one; others are unknown. */
function compatOf(machine, filament) {
  if (filament.vendor === 'Generic') return 'yes'
  if (filament.vendor === machine.vendor) return 'yes'
  return 'unknown'
}
function processFits(machine, process) {
  return process.vendor === machine.vendor
}

function temperaturesFor(filament, plate) {
  const [noz, nozFirst, plates] = MATERIALS[filament.material]
  const p = plates.find(([name]) => name === plate)
  const warnings = []
  if (p && filament.material === 'PETG' && p[1] < 60)
    warnings.push({
      id: 'bed_range',
      message: `Tabla ${p[1]} °C; PETG için alışılmış 70–90 °C.`,
      hint: 'Tabla tipi yanlış seçilmiş olabilir.'
    })
  return {
    nozzle_c: noz,
    nozzle_initial_c: nozFirst,
    plate: plate ?? null,
    bed_c: p ? p[1] : null,
    bed_initial_c: p ? p[2] : null,
    plate_source: p ? filament.name : null,
    plate_level: p ? 'profile' : null,
    filament_type: filament.material,
    material: filament.material,
    warnings
  }
}

function bedFor(machine, filament) {
  const [, , plates] = MATERIALS[filament.material]
  const options = plates.map(([plate, temp, first]) => ({
    plate,
    temp_c: temp,
    initial_layer_c: first,
    source: filament.name,
    level: 'profile'
  }))
  const chosen = options.length === 1 ? options[0].plate : null
  return {
    chosen: chosen !== null,
    bed_type: chosen,
    reason: chosen
      ? `tabla tipi: ${chosen} — filament profili yalnızca bunu tanımlıyor`
      : 'filament profili birden çok tabla tipi tanımlıyor',
    options
  }
}

export function createPrintMock(sc, h) {
  const { HttpError, send, readJson, addArtifact } = h
  const st = {
    active: null,
    previous: null,
    job: { state: 'idle', message: '', progress: null, started_at: null, finished_at: null, result: null },
    update: { checked: false, update_available: null, latest: null, error: null, at: null },
    setup: null,
    settings: { human_decisions: 'app_only' },
    calibration: null,
    initialised: false,
    timers: new Set(),
    installs: 0
  }
  const init = () => {
    if (st.initialised) return
    st.initialised = true
    if ((sc.slicer ?? 'ready') === 'ready') st.active = '2.5.3'
    if (sc.setupSaved) {
      st.setup = {
        schema_version: 1,
        machine: { kind: 'machine', vendor: 'Prusa', name: 'Prusa MK4S 0.4 nozzle' },
        filament: { kind: 'filament', vendor: 'Generic', name: 'Generic PETG' },
        process: { kind: 'process', vendor: 'Prusa', name: '0.20mm SPEED @MK4S 0.4' },
        bed_type: 'Textured PEI Plate',
        confirmed: true,
        note: null
      }
    }
  }

  const statusBody = () => {
    const smokeOk = st.active !== null
    return {
      ready: st.active !== null,
      slicer: {
        engine: 'orca',
        platform: 'darwin',
        platform_tested: true,
        active: st.active,
        previous: st.previous,
        installed: st.active
          ? [
              {
                version: st.active,
                kind: 'managed',
                path: '/x',
                smoke_ok: smokeOk,
                smoke_at: '2026-12-02T08:00:00+00:00'
              }
            ]
          : [],
        last_smoke: st.active
          ? { version: st.active, at: '2026-12-02T08:00:00+00:00', ok: true, result: { ok: true, sets: [] } }
          : null,
        known_bad: {},
        last_activation_error: null,
        warnings: []
      },
      update: { ...st.update },
      update_job: { ...st.job }
    }
  }

  function later(ms, fn) {
    const t = setTimeout(() => {
      st.timers.delete(t)
      fn()
    }, ms)
    st.timers.add(t)
  }

  function startInstall() {
    st.installs += 1
    const total = sc.downloadMs ?? 1200
    const fail = sc.slicerFail ?? null
    const target = sc.slicerNew && st.active ? String(sc.slicerNew) : '2.5.3'
    st.job = {
      state: 'running',
      message: 'Güncelleme denetleniyor',
      progress: null,
      started_at: Date.now() / 1000,
      finished_at: null,
      result: null
    }
    const steps = 8
    for (let i = 1; i <= steps; i++) {
      later((total / steps) * i, () => {
        if (st.job.state !== 'running') return
        if (fail === 'offline' && i === 2) {
          st.job = {
            ...st.job,
            state: 'failed',
            progress: null,
            finished_at: Date.now() / 1000,
            message: `Güncelleme olmadı: URLError: <urlopen error [Errno 8] nodename nor servname provided>. Önceki sürüm kalıyor (${st.active ?? 'yok'}).`,
            result: {
              ok: false,
              active: st.active,
              error: 'URLError: <urlopen error [Errno 8] nodename nor servname provided>',
              changed: false
            }
          }
          return
        }
        if (fail === 'checksum' && i === steps) {
          st.job = {
            ...st.job,
            state: 'failed',
            progress: null,
            finished_at: Date.now() / 1000,
            message: `Güncelleme olmadı: sha256 uyuşmuyor. Önceki sürüm kalıyor (${st.active ?? 'yok'}).`,
            result: { ok: false, active: st.active, error: 'sha256 mismatch', changed: false }
          }
          return
        }
        st.job = {
          ...st.job,
          message: 'Dilimleyici indiriliyor, doğrulanıyor ve duman testinden geçiriliyor',
          progress: i < steps ? Number((i / steps).toFixed(3)) : null
        }
      })
    }
    later(total + 500, () => {
      if (st.job.state !== 'running') return
      if (fail === 'smoke') {
        st.job = {
          ...st.job,
          state: 'failed',
          finished_at: Date.now() / 1000,
          message: `Güncelleme olmadı: smoke: bed_temperature_plausible beklenenle uyuşmuyor. Önceki sürüm kalıyor (${st.active ?? 'yok'}).`,
          result: { ok: false, active: st.active, error: 'smoke test failed', changed: false }
        }
        return
      }
      const changed = st.active !== target
      if (changed) {
        st.previous = st.active
        st.active = target
      }
      st.update = { ...st.update, update_available: false }
      st.job = {
        ...st.job,
        state: 'done',
        progress: null,
        finished_at: Date.now() / 1000,
        message: `Dilimleyici ${target} etkin.`,
        result: { ok: true, active: target, changed }
      }
    })
  }

  const needSlicer = () => {
    if (st.active === null)
      throw new HttpError(
        409,
        'slicer_not_ready',
        'the slicer is not ready: no slicer is active',
        'install it: POST /v1/print/slicer/update'
      )
  }

  const refOf = (kind, p) => ({ kind, vendor: p.vendor, name: p.name })

  function setupResponse(setup) {
    const machine = find(MACHINES, key(setup.machine.vendor, setup.machine.name))
    const filament = find(FILAMENTS, key(setup.filament.vendor, setup.filament.name))
    const body = { setup }
    if (machine && filament) {
      body.bed = bedFor(machine, filament)
      body.temperatures = temperaturesFor(filament, setup.bed_type || body.bed.bed_type)
    }
    return body
  }

  const asRef = (text) => {
    const i = text.indexOf('/')
    return { vendor: text.slice(0, i), name: text.slice(i + 1) }
  }

  /** Returns true when the request was handled. */
  async function handle(req, res, url, m, path) {
    if (path === '/v1/settings') {
      if (m === 'GET') return (send(res, 200, st.settings), true)
      if (m === 'PUT') {
        if ((req.headers['x-cadai-client'] ?? '').toLowerCase() === 'mcp')
          throw new HttpError(403, 'forbidden', "settings are the user's: the app changes them")
        const body = await readJson(req)
        if (!['app_only', 'relay'].includes(body.human_decisions))
          throw new HttpError(400, 'invalid_request', 'human_decisions must be app_only or relay')
        st.settings = { human_decisions: body.human_decisions }
        return (send(res, 200, st.settings), true)
      }
    }
    if (!path.startsWith('/v1/print/')) return false
    if (!sc.print) throw new HttpError(503, 'unavailable', 'printing is not configured in this daemon')
    init()
    if (path === '/v1/print/status' && m === 'GET') {
      if (url.searchParams.get('check') === 'true') {
        const newer = sc.slicerNew && st.active && sc.slicerNew !== st.active ? String(sc.slicerNew) : null
        st.update = {
          checked: true,
          update_available: newer !== null || st.active === null,
          latest: newer ?? '2.5.3',
          error: sc.updateCheckFails ? 'URLError: offline' : null,
          at: Date.now() / 1000,
          size: 100_000_000
        }
      }
      return (send(res, 200, statusBody()), true)
    }
    if (path === '/v1/print/slicer/update' && m === 'POST') {
      if (st.job.state === 'running')
        throw new HttpError(409, 'conflict', 'a slicer update is already running', 'see GET /v1/print/status')
      startInstall()
      return (send(res, 202, { state: 'running' }), true)
    }
    if (path === '/v1/print/profiles' && m === 'GET') {
      needSlicer()
      const q = url.searchParams
      const kind = q.get('kind')
      if (!['machine', 'filament', 'process'].includes(kind))
        throw new HttpError(400, 'invalid_request', `invalid query parameter 'kind': ${JSON.stringify(kind)}`)
      const text = (q.get('q') ?? '').toLowerCase()
      const limit = Math.min(Number(q.get('limit') ?? 20) || 20, 100)
      const machine = q.get('machine') ? find(MACHINES, q.get('machine')) : null
      if (q.get('machine') && !machine)
        throw new HttpError(400, 'invalid_request', `unknown machine profile: ${q.get('machine')}`)
      const list = { machine: MACHINES, filament: FILAMENTS, process: PROCESSES }[kind]
      const items = list
        .filter((p) => `${p.vendor} ${p.name}`.toLowerCase().includes(text))
        .filter((p) => !q.get('vendor') || p.vendor === q.get('vendor'))
        .filter(
          (p) => !machine || kind === 'machine' || (kind === 'process' ? processFits(machine, p) : true)
        )
        .slice(0, limit)
        .map((p) => ({
          vendor: p.vendor,
          name: p.name,
          compat: machine && kind === 'filament' ? compatOf(machine, p) : machine ? 'yes' : null
        }))
      return (send(res, 200, { kind, items, count: items.length, limit }), true)
    }
    if (path === '/v1/print/profiles/resolve' && m === 'GET') {
      needSlicer()
      const q = url.searchParams
      const out = {}
      const machine = q.get('machine') ? find(MACHINES, q.get('machine')) : null
      const filament = q.get('filament') ? find(FILAMENTS, q.get('filament')) : null
      const process = q.get('process') ? find(PROCESSES, q.get('process')) : null
      for (const k of ['machine', 'filament', 'process'])
        if (q.get(k) && !{ machine, filament, process }[k])
          throw new HttpError(400, 'invalid_request', `cannot resolve ${k} profile: unknown`)
      if (!machine && !filament && !process)
        throw new HttpError(400, 'invalid_request', 'give at least one of machine, filament, process')
      if (machine)
        out.machine = {
          ...asRef(q.get('machine')),
          values: {
            nozzle_diameter: machine.nozzle,
            bed_size_mm: [machine.volume[0], machine.volume[1]],
            printable_height: machine.volume[2]
          }
        }
      if (filament)
        out.filament = { ...asRef(q.get('filament')), values: { filament_type: filament.material } }
      if (process) out.process = { ...asRef(q.get('process')), values: { layer_height: process.layer } }
      if (machine && process) {
        out.limits = {
          build_volume_mm: machine.volume,
          nozzle_diameter_mm: machine.nozzle,
          line_width_mm: Number((machine.nozzle * 1.125).toFixed(3)),
          layer_height_mm: process.layer,
          bed_type: null
        }
      }
      if (filament) {
        const bed = machine ? bedFor(machine, filament) : null
        const plate = q.get('bed_type') || bed?.bed_type || null
        out.temperatures = temperaturesFor(filament, plate)
        if (bed) {
          out.bed = { bed_type: bed.bed_type, reason: bed.reason, options: bed.options }
          if (out.limits) out.limits.bed_type = bed.bed_type
        }
      }
      if (machine && filament && process) out.compat = compatOf(machine, filament)
      return (send(res, 200, out), true)
    }
    if (path === '/v1/print/setup' && m === 'GET') {
      return (send(res, 200, st.setup ? setupResponse(st.setup) : { setup: null }), true)
    }
    if (path === '/v1/print/setup' && m === 'PUT') {
      const body = await readJson(req)
      const asMcp = (req.headers['x-cadai-client'] ?? '').toLowerCase() === 'mcp'
      if (body.confirmed === true && asMcp)
        throw new HttpError(403, 'forbidden', 'only the user can confirm a print setup')
      const machine = find(MACHINES, key(body.machine?.vendor, body.machine?.name))
      const filament = find(FILAMENTS, key(body.filament?.vendor, body.filament?.name))
      const process = find(PROCESSES, key(body.process?.vendor, body.process?.name))
      if (!machine || !filament || !process)
        throw new HttpError(400, 'invalid_request', 'invalid setup: unknown profile')
      let bed = body.bed_type
      if (!bed) bed = bedFor(machine, filament).bed_type ?? ''
      st.setup = {
        schema_version: 1,
        machine: refOf('machine', machine),
        filament: refOf('filament', filament),
        process: refOf('process', process),
        bed_type: bed,
        confirmed: body.confirmed === true,
        note: body.note ?? null
      }
      return (send(res, 200, setupResponse(st.setup)), true)
    }
    if (path === '/v1/print/calibration' && m === 'GET') {
      return (send(res, 200, { calibration: st.calibration ?? {}, stored: st.calibration !== null }), true)
    }
    throw new HttpError(404, 'not_found', `no route for ${m} ${path}`)
  }

  /** `/v1/runs/{rid}/options`. */
  async function options(ctl, req, res, m) {
    if (m === 'GET') return (send(res, 200, { print: ctl.print !== false }), true)
    if (m === 'PUT') {
      if (!sc.print) throw new HttpError(503, 'unavailable', 'printing is not configured in this daemon')
      const body = await readJson(req)
      if (typeof body.print !== 'boolean')
        throw new HttpError(
          400,
          'invalid_request',
          'print must be true or false',
          'example: {"print": false}'
        )
      ctl.print = body.print
      ctl.optionsStats = (ctl.optionsStats ?? 0) + 1
      return (send(res, 200, { print: ctl.print }), true)
    }
    return false
  }

  // ------------------------------------------------------------------ the stations

  const geometry = (() => {
    try {
      const g = JSON.parse(readFileSync(FIXTURE, 'utf8')).measurements
      return { min: g.bbox_min, max: g.bbox_max }
    } catch {
      return { min: [0, 0, 0], max: [60, 40, 34] }
    }
  })()

  /** Rotates the model bbox by `rpy` (degrees, Rz·Ry·Rx) and drops it to Z=0: the oriented model's box. */
  function orientedBox(rpy) {
    const [rx, ry, rz] = rpy.map((d) => (d * Math.PI) / 180)
    const [cx, sx, cy, sy, cz, sz] = [
      Math.cos(rx),
      Math.sin(rx),
      Math.cos(ry),
      Math.sin(ry),
      Math.cos(rz),
      Math.sin(rz)
    ]
    const rot = ([x, y, z]) => {
      const y1 = cx * y - sx * z
      const z1 = sx * y + cx * z
      const x2 = cy * x + sy * z1
      const z2 = -sy * x + cy * z1
      return [cz * x2 - sz * y1, sz * x2 + cz * y1, z2]
    }
    const pts = []
    for (const x of [geometry.min[0], geometry.max[0]])
      for (const y of [geometry.min[1], geometry.max[1]])
        for (const z of [geometry.min[2], geometry.max[2]]) pts.push(rot([x, y, z]))
    const lo = [0, 1, 2].map((i) => Math.min(...pts.map((p) => p[i])))
    const hi = [0, 1, 2].map((i) => Math.max(...pts.map((p) => p[i])))
    return { min: [lo[0], lo[1], 0], max: [hi[0], hi[1], hi[2] - lo[2]] }
  }

  const ORIENTED = [90, 0, 0]
  const json = (obj) => Buffer.from(JSON.stringify(obj, null, 2))

  function setupCard(setup, warn) {
    const machine = find(MACHINES, key(setup.machine.vendor, setup.machine.name))
    const filament = find(FILAMENTS, key(setup.filament.vendor, setup.filament.name))
    const process = find(PROCESSES, key(setup.process.vendor, setup.process.name))
    const t = temperaturesFor(filament, warn ? null : setup.bed_type)
    if (warn) Object.assign(t, { plate: 'Cool Plate', bed_c: 45, bed_initial_c: 45 })
    if (warn)
      t.warnings = [
        {
          id: 'bed_range',
          message: 'Tabla 45 °C; PETG için alışılmış 70–90 °C.',
          hint: 'Tabla tipi yanlış seçilmiş olabilir.'
        }
      ]
    const first = (a, b) => (b !== null && b !== a ? ` (ilk katman ${num(b, 0)} °C)` : '')
    return [
      setup.confirmed
        ? 'Geçen seferki baskı kurulumu (onaylanmış):'
        : 'Önerilen baskı kurulumu (henüz onaylanmadı):',
      `- Yazıcı: ${machine.name} (${machine.vendor})`,
      `- Nozül: ${num(machine.nozzle)} mm`,
      `- Tabla hacmi: ${machine.volume.join(' x ')} mm`,
      `- Filament: ${filament.name} (${filament.vendor})`,
      `- Süreç: ${process.name} (katman ${num(process.layer)} mm)`,
      `- Tabla tipi: ${warn ? 'Cool Plate' : setup.bed_type}`,
      `- Nozül sıcaklığı: ${num(t.nozzle_c, 0)} °C${first(t.nozzle_c, t.nozzle_initial_c)}`,
      `- Tabla sıcaklığı (${t.plate}): ${num(t.bed_c, 0)} °C${first(t.bed_c, t.bed_initial_c)}`,
      ...t.warnings.map((w) => `Uyarı: ${w.message} ${w.hint}`),
      '',
      'Bu kurulumla devam edilsin mi?'
    ].join('\n')
  }

  const setupIdentity = (s) => hash8(`${s.machine.name}|${s.filament.name}|${s.process.name}|${s.bed_type}`)

  const passGate = (id, label, summary) => ({
    summary,
    checks: [
      {
        id,
        label,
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
  })
  const failCheck = (id, label, message, hint, fix_station, over = {}) => ({
    id,
    label,
    status: 'failed',
    required: true,
    expected: null,
    actual: null,
    tolerance: null,
    unit: null,
    message,
    fix_hint: hint,
    fix_station,
    waivable: false,
    ...over
  })

  function printabilityDoc(ctl, setup) {
    const flow = sc.printFlow ?? 'ok'
    const box = orientedBox(ORIENTED)
    const mid = (a, b) => (a + b) / 2
    const machine = find(MACHINES, key(setup.machine.vendor, setup.machine.name))
    const process = find(PROCESSES, key(setup.process.vendor, setup.process.name))
    const region = (cx, cy, cz, sx, sy, sz, measure, unit) => ({
      center: [cx, cy, cz],
      size: [sx, sy, sz],
      measure,
      measure_unit: unit
    })
    const wx = box.max[0] - box.min[0]
    const wy = box.max[1] - box.min[1]
    // Inside the solid of the L bracket in its print orientation: the upright plate (overhang), the foot (thin wall).
    const overhangRegion = region(
      mid(box.min[0], box.max[0]),
      box.max[1] - 2,
      box.max[2] - 10,
      wx * 0.8,
      4,
      20,
      312,
      'mm²'
    )
    const findings = []
    if (flow === 'blocking') {
      findings.push({
        id: 'build_volume.1',
        kind: 'build_volume',
        severity: 'blocking',
        value: 310,
        threshold: machine.volume[0],
        unit: 'mm',
        regions: [],
        message: `Parça hiçbir yönde tabla hacmine sığmıyor: en uzun kenar 310 mm, tabla ${machine.volume[0]} mm.`,
        suggestion_ids: [],
        method: 'bounding box',
        approximate: false
      })
    }
    if (flow === 'needs_setting' || flow === 'suggest' || flow === 'verify_mismatch' || flow === 'ok') {
      findings.push({
        id: 'overhang.2',
        kind: 'overhang',
        severity: flow === 'ok' ? 'warning' : 'needs_setting',
        value: 12,
        threshold: 8,
        unit: 'mm',
        regions: [overhangRegion],
        message: 'Altı boş bir çıkıntı var: 12 mm uzunlukta, kalibrasyon sınırı 8 mm.',
        suggestion_ids: [],
        method: 'mesh normals',
        approximate: true
      })
    }
    findings.push(
      {
        id: 'thin_wall.1',
        kind: 'thin_wall',
        severity: 'warning',
        value: 0.4,
        threshold: 0.45,
        unit: 'mm',
        regions: [region(box.min[0] + 4, mid(box.min[1], box.max[1]), 2, 4, wy * 0.6, 4, 40, 'mm²')],
        message: 'Bir duvar 0,40 mm kalınlığında; yazıcınızın hat genişliği 0,45 mm.',
        suggestion_ids: [],
        method: 'ray thickness sampling',
        approximate: false
      },
      {
        id: 'bed_contact.1',
        kind: 'bed_contact',
        severity: 'info',
        value: 1450,
        threshold: 300,
        unit: 'mm²',
        regions: [],
        message: 'Tabla teması 1450 mm²; yeterli.',
        suggestion_ids: [],
        method: 'mesh normals',
        approximate: false
      }
    )
    const needsSupport = flow !== 'blocking'
    const orientations = [
      {
        rpy_deg: ORIENTED,
        label: 'Uzun yüz tablada',
        support_volume_mm3: 2100,
        overhang_area_mm2: 312,
        bed_contact_mm2: 1450,
        height_mm: box.max[2],
        fits: flow !== 'blocking',
        score: 0.21,
        reason: 'En az destek hacmi ve geniş tabla teması.'
      },
      {
        rpy_deg: [0, 0, 0],
        label: 'Modellendiği gibi',
        support_volume_mm3: 5400,
        overhang_area_mm2: 640,
        bed_contact_mm2: 900,
        height_mm: 34,
        fits: true,
        score: 0.44,
        reason: 'Daha fazla destek gerekir.'
      },
      {
        rpy_deg: [0, 90, 0],
        label: 'Yan yüz tablada',
        support_volume_mm3: 3900,
        overhang_area_mm2: 480,
        bed_contact_mm2: 700,
        height_mm: 60,
        fits: true,
        score: 0.6,
        reason: 'Tabla teması küçük.'
      }
    ]
    return {
      schema_version: 1,
      setup: { ...setup, confirmed: true },
      limits: {
        build_volume_mm: machine.volume,
        nozzle_diameter_mm: machine.nozzle,
        line_width_mm: Number((machine.nozzle * 1.125).toFixed(3)),
        layer_height_mm: process.layer,
        bed_type: setup.bed_type
      },
      calibration: {
        machine: setup.machine,
        filament: setup.filament,
        max_overhang_deg: 45,
        max_bridge_mm: 10,
        min_clearance_mm: 0.3,
        hole_shrink_mm: 0,
        measured: false
      },
      orientations,
      chosen: orientations[0],
      findings,
      suggestions: [],
      overrides: needsSupport && flow !== 'ok' ? { enable_support: 1, support_type: 'tree(auto)' } : {},
      override_reasons:
        needsSupport && flow !== 'ok'
          ? {
              enable_support: 'Destek açılacak: 12 mm’lik sarkma.',
              support_type: 'Ağaç destek az iz bırakır.'
            }
          : {}
    }
  }

  function printabilityStation(ctl, number) {
    const setup = st.setup
    if (!setup) {
      return {
        status: 'waiting_agent',
        work: [
          {
            id: 'print_setup',
            kind: 'other',
            instructions:
              'There is no print setup yet. ASK THE USER which printer and which material they will print with. Then propose with project print_setup and call line advance.'
          }
        ]
      }
    }
    const qid = `print_setup_${setupIdentity(setup)}`
    const reply = (ctl.answers[qid] ?? '').trim().toLowerCase()
    if (!reply)
      return {
        status: 'waiting_user',
        questions: [{ id: qid, text: setupCard(setup, sc.badTemps), options: ['Onayla'], unit: null }]
      }
    if (!['onayla', 'onay', 'evet', 'tamam'].includes(reply)) {
      return {
        status: 'waiting_agent',
        work: [
          { id: 'print_setup', kind: 'other', instructions: `The user answered the card with: ${reply}` }
        ]
      }
    }
    const doc = printabilityDoc(ctl, setup)
    ctl.printDoc = doc
    const arts = []
    const add = (kind, name, bytes, meta) =>
      arts.push(
        addArtifact(
          ctl,
          kind,
          `stations/08-printability/attempt-${number}/${name}`,
          'printability',
          number,
          bytes,
          meta
        ).id
      )
    add('report', 'printability.json', json(doc), {
      role: 'printability',
      rpy_deg: doc.chosen.rpy_deg,
      orientation: doc.chosen.label,
      overrides: doc.overrides
    })
    add('report', 'printability.md', Buffer.from('# Basılabilirlik raporu\n'), { role: 'printability_md' })
    add(
      'report',
      'printability_heatmap.json',
      json({
        schema_version: 1,
        orientation: { label: doc.chosen.label, rpy_deg: doc.chosen.rpy_deg },
        findings: doc.findings
          .filter((f) => f.regions.length)
          .map((f) => ({
            id: f.id,
            kind: f.kind,
            severity: f.severity,
            message: f.message,
            regions: f.regions
          }))
      }),
      { role: 'printability_heatmap' }
    )
    add('report', 'print_setup.json', json({ ...setup, confirmed: true }), { role: 'print_setup' })
    const blocking = doc.findings.filter((f) => f.severity === 'blocking')
    if (blocking.length) {
      return {
        status: 'failed',
        artifacts: arts,
        gate: {
          summary: 'Basılabilirlik: 1 kontrolden 1’i kaldı: Parça tablaya sığıyor.',
          checks: [
            failCheck(
              'printability.fits',
              'Parça tablaya sığıyor',
              blocking[0].message,
              'Ölçüleri küçültmek için analiz istasyonuna dönün.',
              'analysis',
              {
                expected: 250,
                actual: 310,
                unit: 'mm'
              }
            )
          ]
        }
      }
    }
    return {
      status: 'passed',
      artifacts: arts,
      gate: passGate(
        'printability.fits',
        'Parça tablaya sığıyor',
        'Basılabilirlik: 4 kontrolün tümü geçti; yön: Uzun yüz tablada.'
      )
    }
  }

  function sliceDoc(ctl) {
    const pd = ctl.printDoc
    const setup = pd.setup
    const machine = find(MACHINES, key(setup.machine.vendor, setup.machine.name))
    const filament = find(FILAMENTS, key(setup.filament.vendor, setup.filament.name))
    const t = temperaturesFor(filament, setup.bed_type)
    const support = pd.overrides.enable_support === 1 && !ctl.noSupport
    const mismatch = (sc.printFlow ?? 'ok') === 'verify_mismatch'
    const layerH = ctl.layerHeight ?? pd.limits.layer_height_mm
    return {
      schema_version: 1,
      report: {
        print_time_s: ctl.noSupport ? 4020 : 4320,
        filament_mm: 5200,
        filament_g: 15.5,
        layers: Math.round(pd.chosen.height_mm / layerH),
        support_used: support,
        support_filament_mm: support ? 640 : 0,
        warnings: [],
        effective: {
          nozzle_temperature: t.nozzle_c,
          nozzle_temperature_initial_layer: t.nozzle_initial_c,
          bed_temperature: t.bed_c,
          bed_temperature_initial_layer: t.bed_initial_c,
          layer_height: layerH
        }
      },
      slicer_version: st.active ?? '2.5.3',
      machine: setup.machine.name,
      filament: setup.filament.name,
      process: setup.process.name,
      bed_type: setup.bed_type,
      overrides: pd.overrides,
      override_reasons: pd.override_reasons,
      orientation_rpy_deg: pd.chosen.rpy_deg,
      stl_sha256: 'a'.repeat(64),
      gcode_sha256: 'b'.repeat(64),
      verified: !mismatch,
      mismatches: mismatch
        ? [{ key: 'nozzle_temperature', expected: t.nozzle_c, actual: t.nozzle_c - 10 }]
        : [],
      warnings: [],
      height_mm: pd.chosen.height_mm,
      layer_height_mm: layerH,
      _machine: machine.name
    }
  }

  function sliceStation(ctl, number) {
    const { _machine, ...doc } = sliceDoc(ctl)
    void _machine
    ctl.sliceDoc = doc
    const arts = []
    const add = (kind, name, bytes, meta) =>
      arts.push(
        addArtifact(ctl, kind, `stations/09-slice/attempt-${number}/${name}`, 'slice', number, bytes, meta).id
      )
    add('gcode', 'model.gcode', Buffer.from('; generated by the mock\nM104 S240\nM140 S70\nG28\n'), {
      role: 'gcode',
      verified: doc.verified
    })
    add('3mf', 'model_project.3mf', Buffer.from('PK\u0003\u0004 mock 3mf'), { role: 'slice_project' })
    add('report', 'slice.json', json(doc), { role: 'slice', overrides: doc.overrides })
    add('report', 'slice.md', Buffer.from('# Dilimleme raporu\n'), { role: 'slice_md' })
    if (!doc.verified) {
      const mm = doc.mismatches[0]
      return {
        status: 'failed',
        artifacts: arts,
        gate: {
          summary: 'Dilimleme: 5 kontrolden 1’i kaldı: G-code, profillerle uyumlu.',
          checks: [
            failCheck(
              `slice.verify.${mm.key}`,
              'G-code, profillerle uyumlu',
              `G-code'da ${mm.key} beklenenle uyuşmuyor: beklenen ${mm.expected}, ölçülen ${mm.actual}. Bu G-code yanlış ayarla basılırdı, teslim edilmez.`,
              'line rerun station=slice; sürerse profili ve dilimleyici sürümünü kontrol edin.',
              'slice',
              { expected: mm.expected, actual: mm.actual }
            )
          ]
        }
      }
    }
    return {
      status: 'passed',
      artifacts: arts,
      gate: passGate('slice.ok', 'Dilimleme', 'Dilimleme: 5 kontrolün tümü geçti.')
    }
  }

  function suggestionsFor(ctl) {
    if ((sc.printFlow ?? 'ok') !== 'suggest' || (ctl.fbRound ?? 1) > 1) return []
    return [
      {
        id: 'orient.1',
        kind: 'orientation',
        title: 'Parçayı "Yan yüz tablada" yönünde basın',
        why: 'Destek filamentin %12’sini oluşturuyor.',
        change: { rpy_deg: [0, 90, 0] },
        effect: 'Destek hacmi (yön analizi, ölçülen): 2,1 cm³ -> 0 cm³ (desteksiz); yön: Yan yüz tablada.',
        applied: false
      },
      {
        id: 'layer.1',
        kind: 'setting',
        title: 'Katman yüksekliğini 0,2 mm yerine 0,28 mm yapın',
        why: 'Baskı 1 sa 12 dk sürüyor (1 sa eşiğinin üstünde).',
        change: { key: 'layer_height', value: 0.28 },
        effect: 'Tahmini süre ~52 dk (tahmin); yüzey daha pürüzlü olur.',
        applied: false
      }
    ]
  }

  function rerunResult(ctl, arts) {
    return {
      status: 'failed',
      artifacts: arts,
      gate: {
        summary: 'Geri besleme: kabul edilen öneriler henüz uygulanmadı.',
        checks: [
          failCheck(
            'feedback.rerun',
            'Kabul edilen öneriler uygulanmadı',
            `Kullanıcı önerileri kabul etti: ${ctl.fbPending.titles.join('; ')}. Uygulanması için ${ctl.fbPending.station === 'printability' ? 'Basılabilirlik' : 'Dilimleme'} istasyonundan \`rerun\` gerekiyor.`,
            `line rerun station=${ctl.fbPending.station}.`,
            ctl.fbPending.station
          )
        ]
      }
    }
  }

  function feedbackStation(ctl, number) {
    const doc = ctl.sliceDoc
    const suggestions = suggestionsFor(ctl)
    const round = ctl.fbRound ?? 1
    const digest = hash8(suggestions.map((s) => s.id).join('|')).slice(0, 6)
    const qid = `feedback.r${round}.${digest}`
    const summary = `Dilimleme sonucu: süre 1 sa 12 dk, filament 5,2 m (15,5 g), destek filamentin %12'si.`
    const report = {
      schema_version: 1,
      print_time_s: doc.report.print_time_s,
      filament_g: doc.report.filament_g,
      support_fraction: 0.12,
      suggestions,
      summary
    }
    const arts = []
    const add = (kind, name, bytes, meta) =>
      arts.push(
        addArtifact(
          ctl,
          kind,
          `stations/10-feedback/attempt-${number}/${name}`,
          'feedback',
          number,
          bytes,
          meta
        ).id
      )
    add('report', 'feedback.json', json(report), { role: 'feedback' })
    add('report', 'feedback.md', Buffer.from('# Geri besleme\n'), { role: 'feedback_md' })
    if (ctl.fbPending) return rerunResult(ctl, arts)
    if (suggestions.length === 0)
      return {
        status: 'passed',
        artifacts: arts,
        gate: passGate('feedback.suggestions', 'Geri besleme önerisi', `Geri besleme: öneri yok. ${summary}`)
      }
    const reply = (ctl.answers[qid] ?? '').trim()
    if (!reply) {
      const items = suggestions.map((s, i) => `${i + 1}. ${s.title}. ${s.why} ${s.effect}`)
      return {
        status: 'waiting_user',
        artifacts: arts,
        questions: [
          {
            id: qid,
            text: [
              summary,
              '',
              'Öneriler:',
              ...items,
              '',
              'Ne yapalım? ("Önerileri uygula: 1, 2" gibi seçin ya da kendi sözlerinizle yazın.)'
            ].join('\n'),
            options: [
              'Böyle bas',
              `Önerileri uygula: ${suggestions.map((_, i) => i + 1).join(', ')}`,
              'Durdur'
            ],
            unit: null
          }
        ]
      }
    }
    const low = reply.toLowerCase()
    if (low.startsWith('durdur'))
      return {
        status: 'failed',
        artifacts: arts,
        gate: {
          summary: 'Geri besleme: kullanıcı durdurdu.',
          checks: [
            failCheck(
              'feedback.stopped',
              'Kullanıcı durdurdu',
              'Kullanıcı hattı geri besleme aşamasında durdurdu.',
              'Yeni bir koşu başlatın.',
              null
            )
          ]
        }
      }
    if (low.startsWith('böyle bas') || low.startsWith('boyle bas'))
      return {
        status: 'passed',
        artifacts: arts,
        gate: passGate('feedback.decision', 'Geri besleme kararı', 'Geri besleme: böyle basılacak.')
      }
    const picks = [...reply.matchAll(/\d+/g)].map((x) => Number(x[0]))
    const chosen = suggestions.filter((_, i) => picks.includes(i + 1))
    const orientation = chosen.some((s) => s.kind === 'orientation')
    ctl.fbPending = { titles: chosen.map((s) => s.title), station: orientation ? 'printability' : 'slice' }
    ctl.fbApplied = chosen.map((s) => s.id)
    return rerunResult(ctl, arts)
  }

  /** Called by the mock engine instead of its generic station body. */
  function station(ctl, sid, number) {
    if (ctl.print === false) return { status: 'skipped', skippedReason: 'Kullanıcı yalnızca model istedi' }
    if (sid === 'printability') return printabilityStation(ctl, number)
    if (sid === 'slice') {
      if (ctl.fbPending) {
        // The accepted suggestions are in effect from this slice on.
        if (ctl.fbApplied?.includes('layer.1')) ctl.layerHeight = 0.28
        if (ctl.fbApplied?.includes('orient.1')) ctl.noSupport = true
      }
      return sliceStation(ctl, number)
    }
    if (sid === 'feedback') {
      if (ctl.fbPending && ctl.fbPendingSeen) {
        // The re-run happened (printability or slice passed again): the next round starts clean.
        ctl.fbPending = null
        ctl.fbRound = (ctl.fbRound ?? 1) + 1
      }
      const out = feedbackStation(ctl, number)
      if (ctl.fbPending) ctl.fbPendingSeen = false
      return out
    }
    return null
  }

  /** The invalidate hook: a re-run from printability or slice counts as "the accepted suggestions were applied". */
  function onInvalidate(ctl, station) {
    if (ctl.fbPending && (station === 'printability' || station === 'slice')) ctl.fbPendingSeen = true
  }

  /** Print block and files of delivery.json. */
  function deliveryPrint(ctl) {
    if (!sc.print) return null
    if (ctl.print === false) return { status: 'skipped', reason: 'Kullanıcı yalnızca model istedi' }
    if (!ctl.sliceDoc) return null
    const d = ctl.sliceDoc
    return {
      status: 'sliced',
      machine: d.machine,
      filament: d.filament,
      process: d.process,
      bed_type: d.bed_type,
      orientation: ctl.printDoc.chosen.label,
      slicer_version: d.slicer_version,
      print_time_s: d.report.print_time_s,
      filament_mm: d.report.filament_mm,
      filament_g: d.report.filament_g,
      layers: d.report.layers,
      layer_height_mm: d.layer_height_mm,
      support_used: d.report.support_used,
      overrides: Object.entries(d.overrides).map(([k, v]) => ({
        key: k,
        value: v,
        reason: d.override_reasons[k] ?? null
      })),
      verification: { ok: d.verified, mismatches: d.mismatches },
      temperatures: {
        nozzle_temperature: d.report.effective.nozzle_temperature,
        nozzle_temperature_initial_layer: d.report.effective.nozzle_temperature_initial_layer,
        bed_temperature: d.report.effective.bed_temperature,
        bed_temperature_initial_layer: d.report.effective.bed_temperature_initial_layer
      },
      gcode_sha256: d.gcode_sha256,
      feedback: { accepted: [], not_accepted: [] }
    }
  }

  return {
    handle,
    options,
    station,
    onInvalidate,
    deliveryPrint,
    state: st,
    dispose() {
      for (const t of st.timers) clearTimeout(t)
    }
  }
}

// Artifacts and gates in the shape the REAL stations produce (core/src/cadai_core/stations/*.py), taken from a
// completed trial run (tests/fixtures/real-lbracket): brief.json, geometry.json, a real GLB (metres, Y-up root
// rotation), contact-sheet PNGs, the delivery report. The mock serves them when `scenario.realArtifacts` is set.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const RUN = join(
  new URL('../fixtures/real-lbracket', import.meta.url).pathname,
  'projects',
  'p_0488e9bfb82805107b4fc178',
  'runs',
  'r_2f51aaf48db23f94db7dacbf'
)
const bytes = (...p) => readFileSync(join(RUN, ...p))
const text = (...p) => readFileSync(join(RUN, ...p), 'utf8')

export const REAL_STEM = 'l_braket_60x40x34_m4'
const realRun = JSON.parse(text('run.json'))
const realArtifacts = Object.values(JSON.parse(text('artifacts.json')))
const meta = (path) => realArtifacts.find((a) => a.path === path)?.meta ?? {}

/** Stations the real line skips today, with the reasons the real stations give. */
export const REAL_SKIPS = {
  mesh_prep: 'Yalnızca mesh yolunda çalışır',
  printability: "Faz 3'te eklenecek",
  slice: "Faz 3'te eklenecek",
  feedback: "Faz 3'te eklenecek"
}

const A1 = (station, n, name) => `stations/${station}/attempt-${n}/${name}`
const files = {
  brief: ['01-analysis', 5, 'brief.json'],
  briefMd: ['01-analysis', 5, 'brief.md'],
  geometry: ['03-build', 3, 'geometry.json'],
  numeric: ['04-numeric_verify', 2, 'numeric.json'],
  overview: ['05-visual_verify', 2, 'overview.png'],
  section: ['05-visual_verify', 2, 'section.png']
}
const file = (k) => {
  const [s, n, name] = files[k]
  return {
    path: A1(s, n, name),
    bytes: bytes('stations', s, `attempt-${n}`, name),
    meta: meta(A1(s, n, name))
  }
}

/** The gate the real station produced at its last attempt (passing), or null. */
export function realGate(sid) {
  const st = realRun.stations.find((s) => s.id === sid)
  return st?.attempts.findLast((a) => a.gate)?.gate ?? null
}

/** The gate of the real FAILED numeric attempt: two holes 4 mm too high (hole.kanat1/2.position). */
export function realFailingGate(sid) {
  const st = realRun.stations.find((s) => s.id === sid)
  return st?.attempts.find((a) => a.gate && a.status === 'failed')?.gate ?? null
}

/** Artifacts a passing station adds (`{kind, path, bytes, meta}`), before the deliver station. */
export function realArtifactsFor(sid) {
  switch (sid) {
    case 'analysis':
      return [
        { kind: 'design_brief', ...file('brief'), meta: {} },
        { kind: 'report', ...file('briefMd') }
      ]
    case 'build':
      return [
        {
          kind: 'cad_source',
          path: A1('03-build', 3, 'build/model.py'),
          bytes: bytes('stations', '03-build', 'attempt-3', 'build', 'model.py'),
          meta: {}
        },
        {
          kind: 'step',
          path: A1('03-build', 3, 'build/model.step'),
          bytes: bytes('stations', '03-build', 'attempt-3', 'build', 'model.step'),
          meta: {}
        },
        {
          kind: 'stl',
          path: A1('03-build', 3, 'build/model.stl'),
          bytes: bytes('stations', '03-build', 'attempt-3', 'build', 'model.stl'),
          meta: {}
        },
        {
          kind: 'glb',
          path: A1('03-build', 3, 'build/model.glb'),
          bytes: bytes('stations', '03-build', 'attempt-3', 'build', 'model.glb'),
          meta: {}
        },
        { kind: 'report', ...file('geometry') }
      ]
    case 'numeric_verify':
      return [{ kind: 'report', ...file('numeric') }]
    case 'visual_verify':
      return [
        { kind: 'render', ...file('overview') },
        { kind: 'render', ...file('section') }
      ]
    default:
      return []
  }
}

const EXT = { cad_source: '.py', step: '.step', stl: '.stl', glb: '.glb' }
const LABEL = { cad_source: 'CAD kaynağı', step: 'STEP', stl: 'STL', glb: 'GLB (önizleme)' }

/**
 * The delivery report for a run: the files are the build artifacts the mock really holds (so the artifact ids the
 * UI sends back resolve), the station notes come from the run (skip reasons, accepted checks).
 * @returns {{ doc: object, copies: {name: string, bytes: Buffer}[] }}
 */
export function realDelivery(ctl, printBlock = null) {
  const latest = (kind) => ctl.artifacts.filter((a) => a.kind === kind && a.station === 'build').at(-1)
  const copies = []
  const delivered = []
  for (const kind of ['cad_source', 'step', 'stl', 'glb']) {
    const art = latest(kind)
    if (!art) continue
    const name = `${REAL_STEM}${EXT[kind]}`
    copies.push({ name, bytes: art.bytes })
    delivered.push({
      name,
      label: LABEL[kind],
      kind,
      artifact: art.id,
      path: `deliverables/${name}`,
      sha256: art.sha256,
      size_bytes: art.bytes.length
    })
  }
  if (printBlock?.status === 'sliced') {
    const slice = (kind, role) =>
      ctl.artifacts
        .filter(
          (a) => a.kind === kind && a.station === 'slice' && (!role || a.meta?.role === role) && a.current
        )
        .at(-1)
    for (const [art, suffix, kind, label] of [
      [slice('gcode'), '.gcode', 'gcode', 'G-code'],
      [slice('3mf'), '_project.3mf', '3mf', 'Dilimleyici proje dosyası (3MF)'],
      [slice('report', 'slice_md'), '_slice_report.md', 'report', 'Dilimleme raporu']
    ]) {
      if (!art) continue
      const name = `${REAL_STEM}${suffix}`
      copies.push({ name, bytes: art.bytes })
      delivered.push({
        name,
        label,
        kind,
        artifact: art.id,
        path: `deliverables/${name}`,
        sha256: art.sha256,
        size_bytes: art.bytes.length
      })
    }
  }
  const stations = ctl.run.stations
    .filter((s) => s.id !== 'deliver')
    .flatMap((s) => {
      const a = s.attempts.at(-1)
      if (!a) return []
      return [
        {
          id: s.id,
          status: s.status,
          skipped_reason: a.skipped_reason ?? null,
          waivers: a.waivers.map((w) => ({ check: w.check_id, reason: w.reason })),
          warnings: (a.gate?.checks ?? [])
            .filter((c) => c.status !== 'passed' && !c.required)
            .map((c) => ({ check: c.id, label: c.label, message: c.message }))
        }
      ]
    })
  return {
    doc: {
      title: 'L braket 60x40x34, M4',
      directory: 'deliverables',
      files: delivered,
      volume_mm3: { measured: 16545.53099505922, expected: 16545.53 },
      stations,
      print: printBlock,
      ok: true
    },
    copies
  }
}

export const realVerdictText = () => text('submissions', '05-visual_verify', 'visual_verdict', 'v1.txt')
export const realBriefText = () => text('stations', '01-analysis', 'attempt-5', 'brief.json')

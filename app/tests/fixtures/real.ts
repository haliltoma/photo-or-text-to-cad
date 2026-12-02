// A completed L-bracket run produced by the REAL stations (core, no demo stations): the data every
// "real shape" test reads. Copied from a live trial; never edited by hand.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Event, Run } from '../../src/renderer/api'
import { initialRunState, runReducer } from '../../src/renderer/state/runState'

export const REAL_DATA_DIR = join(__dirname, 'real-lbracket')
export const REAL_PROJECT = 'p_0488e9bfb82805107b4fc178'
export const REAL_RUN = 'r_2f51aaf48db23f94db7dacbf'
export const REAL_RUN_DIR = join(REAL_DATA_DIR, 'projects', REAL_PROJECT, 'runs', REAL_RUN)

export const realPath = (...parts: string[]): string => join(REAL_RUN_DIR, ...parts)
export const realText = (...parts: string[]): string => readFileSync(realPath(...parts), 'utf8')
export const realBytes = (...parts: string[]): Buffer => readFileSync(realPath(...parts))

export const realBrief = (): string => realText('stations', '01-analysis', 'attempt-5', 'brief.json')
export const realGeometry = (): string => realText('stations', '03-build', 'attempt-3', 'geometry.json')
export const realDelivery = (): string => realText('stations', '10-deliver', 'attempt-1', 'delivery.json')
export const realVerdict = (): string => realText('submissions', '05-visual_verify', 'visual_verdict', 'v1.txt')
export const realGlb = (): ArrayBuffer => {
  const b = realBytes('deliverables', 'l_braket_60x40x34_m4.glb')
  // A copy made in the caller's realm (jsdom's ArrayBuffer differs from Node's Buffer pool).
  return new Uint8Array(b).buffer as ArrayBuffer
}

export const realEvents = (): Event[] =>
  realText('events.jsonl')
    .split('\n')
    .filter(Boolean)
    .map((l) => JSON.parse(l) as Event)

export const realRunJson = (): Run => JSON.parse(realText('run.json')) as Run

/** The run state the app builds from the real event log (and, optionally, the snapshot). */
export function realRunState(withDetail = true) {
  let s = initialRunState(REAL_RUN)
  for (const event of realEvents()) s = runReducer(s, { type: 'event', event })
  return withDetail ? runReducer(s, { type: 'detail', run: realRunJson() }) : s
}

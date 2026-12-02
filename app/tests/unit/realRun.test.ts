// The app's state built from the REAL event log of a completed run (not from scripted events).
import { describe, expect, it } from 'vitest'
import {
  attemptStat,
  briefArtifact,
  deliveryArtifact,
  geometryArtifact,
  latestVerdictSubmission,
  renderSheets
} from '../../src/renderer/state/artifacts'
import { currentGlb } from '../../src/renderer/state/selectors'
import { parseVerdict } from '../../src/renderer/state/runDocs'
import { realRunState, realVerdict } from '../fixtures/real'

describe('real run: artifacts the panels read', () => {
  const run = realRunState()

  it('finds the newest brief, geometry report, delivery report and GLB', () => {
    expect(briefArtifact(run)?.path).toBe('stations/01-analysis/attempt-5/brief.json')
    expect(geometryArtifact(run)?.path).toBe('stations/03-build/attempt-3/geometry.json')
    expect(deliveryArtifact(run)?.path).toBe('stations/10-deliver/attempt-1/delivery.json')
    expect(currentGlb(run)?.id).toBe('a_228f60972f97349a00bd2b5d')
  })

  it("keeps Claude's verdict reachable although the line was invalidated after it was handed in", () => {
    // run_invalidated removes the station's artifacts from the "current" list; the submission list survives.
    expect(run.artifacts.some((a) => a.kind === 'submission' && a.station === 'visual_verify')).toBe(false)
    const sub = latestVerdictSubmission(run)
    expect(sub).toMatchObject({
      artifactId: 'a_23690ec3b95fbe3fef7e0958',
      version: 1,
      workId: 'visual_verdict'
    })
  })

  it('picks the newest contact sheets and matches them to the verdict render id', () => {
    const verdict = parseVerdict(realVerdict())!
    const sheets = renderSheets(run, verdict.renderId)
    expect(sheets.overview?.path).toBe('stations/05-visual_verify/attempt-2/overview.png')
    expect(sheets.section?.path).toBe('stations/05-visual_verify/attempt-2/section.png')
    expect(sheets.matchesVerdict).toBe(true)
    expect(renderSheets(run, 'rv_0000000000').matchesVerdict).toBe(false)
  })
})

describe('real run: attempts do not count waiting rounds', () => {
  const stat = (id: string, withDetail: boolean) => {
    const run = realRunState(withDetail)
    return attemptStat(
      run,
      run.stations.find((s) => s.id === id)!
    )
  }

  it.each([true, false])('(detail=%s) analysis had 5 rounds but one evaluated gate', (withDetail) => {
    expect(stat('analysis', withDetail)).toMatchObject({ attempts: 1, failed: 0, waits: 4 })
  })
  it.each([true, false])('(detail=%s) numeric verification: 2 attempts, the first failed', (withDetail) => {
    expect(stat('numeric_verify', withDetail)).toMatchObject({ attempts: 2, failed: 1, waits: 0 })
  })
  it.each([true, false])('(detail=%s) build: waited once, then 2 evaluated attempts', (withDetail) => {
    expect(stat('build', withDetail)).toMatchObject({ attempts: 2, failed: 0, waits: 1 })
  })
  it.each([true, false])('(detail=%s) skipped stations have no attempts', (withDetail) => {
    expect(stat('printability', withDetail)).toMatchObject({ attempts: 0, failed: 0, waits: 0 })
  })

  it('prefers the daemon summary counters when it sends them', () => {
    let run = realRunState()
    run = {
      ...run,
      summaryGates: { numeric_verify: { gateAttempts: 7, failedGates: 3 } }
    }
    expect(
      attemptStat(
        run,
        run.stations.find((s) => s.id === 'numeric_verify')!
      )
    ).toMatchObject({
      attempts: 7,
      failed: 3
    })
  })
})

import { describe, expect, it } from 'vitest'
import {
  buildGauge,
  formatDuration,
  formatMeasured,
  formatNumber,
  formatTolerance,
  formatValue,
  parseDecimal
} from '../../src/renderer/state/format'

describe('parseDecimal', () => {
  it.each([
    ['4,5', 4.5],
    ['4.5', 4.5],
    [' 4,5 ', 4.5],
    ['-0,25', -0.25],
    ['+3', 3],
    ['12', 12],
    [',5', 0.5],
    ['.5', 0.5],
    ['7.', 7]
  ])('accepts %j', (input, value) => expect(parseDecimal(input)).toBe(value))

  it.each(['', '  ', 'abc', '1.234,5', '1,2,3', '1..2', '4,5 mm', '--1', '1e3', '0x10', '4 5'])(
    'rejects %j',
    (input) => expect(parseDecimal(input)).toBeNull()
  )
})

describe('formatting', () => {
  it('uses decimal comma and thin-space grouping from five digits', () => {
    expect(formatNumber(14920)).toBe('14 920')
    expect(formatNumber(1234)).toBe('1234')
    expect(formatNumber(45, { minFraction: 2 })).toBe('45,00')
    expect(formatNumber(-42.4, { minFraction: 2 })).toBe('-42,40')
  })
  it('formats check values of any wire type', () => {
    expect(formatValue(42.4)).toBe('42,40')
    expect(formatValue(14920)).toBe('14 920')
    expect(formatValue('M4')).toBe('M4')
    expect(formatValue(null)).toBe('—')
    expect(formatValue([1, 2])).toBe('[1,2]')
    expect(formatTolerance(0.1)).toBe('±0,10')
  })
  it('formats durations', () => {
    expect(formatDuration(400)).toBe('0,4 sn')
    expect(formatDuration(38_000)).toBe('38 sn')
    expect(formatDuration(72_000)).toBe('1 dk 12 sn')
    expect(formatDuration(120_000)).toBe('2 dk')
  })
})

describe('buildGauge', () => {
  it('places expected right of a smaller measured value and labels the deviation', () => {
    const g = buildGauge(45, 42.4, 0.1, 'mm')!
    expect(g.actual).toBeLessThan(g.expected)
    expect(g.deviationLabel).toBe('−2,60 mm')
    expect(g.bandWidth).toBeGreaterThan(0)
    expect(g.ticks.length).toBeGreaterThan(1)
  })
  it('returns null for non-numeric values', () => {
    expect(buildGauge('a', 1, 0, 'mm')).toBeNull()
    expect(buildGauge(1, null, 0, 'mm')).toBeNull()
  })
  it('does not break when measured equals expected', () => {
    expect(buildGauge(5, 5, 0, 'mm')!.deviationWidth).toBe(0)
  })

  it('formatMeasured writes a measured position as a point, not as JSON', () => {
    expect(formatMeasured([15, 0, 26], 'mm')).toBe('(15; 0; 26)')
    expect(formatMeasured([1.234, -0.001, 22], 'mm')).toBe('(1,23; 0; 22)')
    expect(formatMeasured([], 'mm')).toBe('[]')
    expect(formatMeasured(['a'], 'mm')).toBe('["a"]')
  })
})

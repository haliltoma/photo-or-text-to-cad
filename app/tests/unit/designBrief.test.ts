import { describe, expect, it } from 'vitest'
import { SOURCE_TEXT, isUnconfirmedGuess, parseBrief } from '../../src/renderer/state/designBrief'
import { realBrief } from '../fixtures/real'

describe('parseBrief (real brief.json)', () => {
  const result = parseBrief(realBrief())
  if (!result.ok) throw new Error(result.reason)
  const brief = result.brief

  it('reads title, summary, placement and intent', () => {
    expect(brief.title).toBe('L braket 60x40x34, M4')
    expect(brief.summary).toContain('4 mm et kalınlıklı L braket')
    expect(brief.placement).toContain('Base plate on Z=0')
    expect(brief.purpose).toBe('Raf ya da panel sabitlemek için M4 vidalı köşe braketi')
    expect(brief.material).toBe('PLA ya da PETG')
    expect(brief.route).toBe('parametric')
  })

  it('reads the three sizes with tolerance and source', () => {
    expect(brief.size.map((d) => d?.value)).toEqual([60, 40, 34])
    expect(brief.size[0]).toMatchObject({ tol: 0.2, unit: 'mm', source: 'user', confirmed: true })
    expect(brief.volumeMm3).toBeCloseTo(16545.53, 2)
  })

  it('reads the parameters', () => {
    expect(brief.parameters.map((p) => [p.name, p.dim.value, p.dim.source])).toEqual([
      ['hole_x', 15, 'user'],
      ['base_hole_y', 28, 'user'],
      ['flange_hole_z', 22, 'user']
    ])
  })

  it('reads four holes: diameter source, position, axis, through', () => {
    expect(brief.holes.map((h) => h.id)).toEqual(['taban1', 'taban2', 'kanat1', 'kanat2'])
    const kanat1 = brief.holes[2]!
    expect(kanat1.diameter).toMatchObject({ value: 4.5, source: 'standard', confirmed: false })
    expect(kanat1.diameter?.note).toBe('ISO 273 orta geçiş, M4')
    expect(kanat1.position).toEqual([15, 0, 22])
    expect(kanat1.axis).toEqual([0, 1, 0])
    expect(kanat1.through).toBe(true)
  })

  it('reads assumptions; an unconfirmed standard value is not a guess, an unconfirmed inference is', () => {
    expect(brief.assumptions).toEqual(['Delikler M4 geçiş deliği (Ø4,5 mm)', 'İç köşede yuvarlatma yok'])
    expect(isUnconfirmedGuess(brief.holes[0]!.diameter!)).toBe(false)
    const guess = { ...brief.holes[0]!.diameter!, source: 'inferred' as const, confirmed: false }
    expect(isUnconfirmedGuess(guess)).toBe(true)
    expect(isUnconfirmedGuess({ ...guess, confirmed: true })).toBe(false)
  })

  it('names the four sources in Turkish', () => {
    expect(SOURCE_TEXT).toEqual({
      user: 'Kullanıcı',
      standard: 'Standart',
      derived: 'Hesaplandı',
      inferred: 'Tahmin'
    })
  })
})

describe('parseBrief (damaged files never throw)', () => {
  it.each([
    ['not JSON', '{oops'],
    ['an array', '[1,2,3]'],
    ['null', 'null'],
    ['an empty object', '{}'],
    ['a string', '"hello"']
  ])('%s -> a reason, no brief', (_name, text) => {
    const r = parseBrief(text)
    expect(r.ok).toBe(false)
    if (!r.ok) expect(r.reason).toMatch(/Tasarım özeti/)
  })

  it('keeps what is readable and drops what is not', () => {
    const r = parseBrief(
      JSON.stringify({
        title: 'Yarım özet',
        summary: 42,
        expectations: {
          size: [{ value: 'altmış' }, { value: 40, source: 'nonsense' }, null],
          holes: [
            { id: 7, position: [1, 2] },
            'x',
            { id: 'h1', position: [1, 2, 3], diameter: { value: 4, source: 'user' } }
          ]
        },
        parameters: [{ name: 'a' }, { name: 'b', dim: { value: 2, source: 'derived' } }]
      })
    )
    expect(r.ok).toBe(true)
    if (!r.ok) return
    expect(r.brief.title).toBe('Yarım özet')
    expect(r.brief.summary).toBe('')
    expect(r.brief.size[0]).toBeNull()
    expect(r.brief.size[1]).toMatchObject({ value: 40, source: null })
    expect(r.brief.holes.map((h) => h.id)).toEqual(['delik 1', 'h1'])
    expect(r.brief.holes[0]!.position).toBeNull()
    expect(r.brief.holes[1]!.diameter).toMatchObject({ value: 4, confirmed: true }) // user values are confirmed
    expect(r.brief.parameters.map((p) => p.name)).toEqual(['b'])
  })
})

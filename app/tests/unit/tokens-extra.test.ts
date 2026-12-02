import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const app = resolve(__dirname, '../..')
const read = (p: string): string => readFileSync(resolve(app, p), 'utf8')

type Pair = { light: string; dark: string }
function tokens(css: string): Record<string, Pair> {
  const out: Record<string, Pair> = {}
  for (const m of css.matchAll(/--([\w-]+):\s*light-dark\(\s*(#[0-9a-f]{6})\s*,\s*(#[0-9a-f]{6})\s*\)/gi))
    out[m[1]!] = { light: m[2]!.toLowerCase(), dark: m[3]!.toLowerCase() }
  return out
}
const base = tokens(read('design/tokens.css'))
const extra = tokens(read('src/renderer/styles/tokens-extra.css'))

const lin = (c: number): number => ((c /= 255) <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
const lum = (h: string): number =>
  0.2126 * lin(parseInt(h.slice(1, 3), 16)) +
  0.7152 * lin(parseInt(h.slice(3, 5), 16)) +
  0.0722 * lin(parseInt(h.slice(5, 7), 16))
function hue(h: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255) as [number, number, number]
  const max = Math.max(r, g, b)
  const d = max - Math.min(r, g, b)
  const deg = d === 0 ? 0 : max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  return (deg * 60 + 360) % 360
}
function ratio(a: string, b: string): number {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x)
  return (hi! + 0.05) / (lo! + 0.05)
}

describe('"Yapay zekâ bekleniyor" semantic tokens', () => {
  it('defines the three tokens in light and dark, outside design/tokens.css', () => {
    for (const n of ['status-agent', 'status-agent-bg', 'status-agent-edge']) {
      expect(extra[n], n).toBeDefined()
      expect(base[n], `${n} must not shadow a design token`).toBeUndefined()
    }
  })

  for (const theme of ['light', 'dark'] as const) {
    it(`status-agent text reaches 4.5:1 on every surface it can sit on (${theme})`, () => {
      const fg = extra['status-agent']![theme]
      const grounds = ['surface-panel', 'surface-raised', 'surface-canvas', 'surface-sunken'].map(
        (n) => [n, base[n]![theme]] as const
      )
      grounds.push(['status-agent-bg', extra['status-agent-bg']![theme]])
      for (const [name, bg] of grounds) {
        const r = ratio(fg, bg)
        expect(r, `${theme}: status-agent on ${name} = ${r.toFixed(2)}`).toBeGreaterThanOrEqual(4.5)
      }
    })

    it(`has its own hue, at least 20 degrees from every other status colour (${theme})`, () => {
      const fg = extra['status-agent']![theme]
      for (const n of ['status-failed', 'status-waiting', 'accent', 'status-unchecked', 'status-passed']) {
        const d = Math.abs(hue(base[n]![theme]) - hue(fg))
        const gap = Math.min(d, 360 - d)
        expect(gap, `${n}: ${gap.toFixed(0)} degrees`).toBeGreaterThanOrEqual(20)
      }
    })
  }
})

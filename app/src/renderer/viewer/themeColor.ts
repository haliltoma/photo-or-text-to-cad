import { Color } from 'three'

/**
 * Resolves a design token to a three.js colour in the CURRENT theme. Tokens are `light-dark(a, b)` values:
 * reading the custom property itself returns that unresolved text (which three.js cannot parse), so the
 * token is applied to a probe element and the browser's computed `color` is read instead.
 */
export function themeColor(name: string, fallback: string): Color {
  try {
    const probe = document.createElement('span')
    probe.style.color = `var(${name})`
    document.documentElement.appendChild(probe)
    const value = getComputedStyle(probe).color
    probe.remove()
    const color = new Color()
    color.setStyle(value || fallback)
    return value ? color : new Color(fallback)
  } catch {
    return new Color(fallback)
  }
}

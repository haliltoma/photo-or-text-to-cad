/**
 * Short highlight of a screen region ("Ekranda göster"). Not only colour: a solid ring plus a text label
 * (CSS `::after` reads the attribute). The pulse is switched off by `prefers-reduced-motion` in the CSS.
 */
export const SPOT_ATTR = 'data-guide-spot'
const SPOT_MS = 3200

export type SpotTarget = 'dock' | 'side'

const SELECTORS: Record<SpotTarget, string> = {
  dock: '[data-region="dock"]:not([hidden])',
  side: '[data-region="side"]'
}

/** The first target that is on screen right now, or null. */
export function findSpot(targets: readonly SpotTarget[]): { el: HTMLElement; target: SpotTarget } | null {
  for (const target of targets) {
    const el = document.querySelector<HTMLElement>(SELECTORS[target])
    if (el) return { el, target }
  }
  return null
}

/** Marks `el` for a moment; returns a function that clears the mark early. */
export function spot(el: HTMLElement, label: string): () => void {
  for (const old of document.querySelectorAll(`[${SPOT_ATTR}]`)) old.removeAttribute(SPOT_ATTR)
  el.setAttribute(SPOT_ATTR, label)
  const timer = setTimeout(() => el.removeAttribute(SPOT_ATTR), SPOT_MS)
  return () => {
    clearTimeout(timer)
    el.removeAttribute(SPOT_ATTR)
  }
}

/** Removes every mark (the guide folds away). */
export function clearSpots(): void {
  for (const el of document.querySelectorAll(`[${SPOT_ATTR}]`)) el.removeAttribute(SPOT_ATTR)
}

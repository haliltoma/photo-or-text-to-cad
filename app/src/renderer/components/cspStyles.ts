/**
 * xterm.js styles its rows by writing CSS text into `<style>` elements it creates itself (palette classes,
 * cell size, scrollbar). The app's policy is `style-src 'self'` with no `unsafe-inline`, which refuses exactly
 * those elements, so without help the terminal shows no colours and no bold. Rather than weaken the policy
 * for the whole page, the text of such elements inside the terminal's host is mirrored into constructed
 * stylesheets (`adoptedStyleSheets`), which the policy does not treat as inline style. The rules are xterm's own,
 * scoped by its per-terminal class; nothing from outside the terminal is ever mirrored.
 */
export function mirrorInlineStyles(host: HTMLElement): () => void {
  const sheets = new Map<HTMLStyleElement, CSSStyleSheet>()

  const sync = (el: HTMLStyleElement): void => {
    let sheet = sheets.get(el)
    if (!sheet) {
      sheet = new CSSStyleSheet()
      sheets.set(el, sheet)
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet]
    }
    try {
      sheet.replaceSync(el.textContent ?? '')
    } catch {
      /* a rule the browser does not understand: the rest still applies */
    }
  }
  const drop = (el: HTMLStyleElement): void => {
    const sheet = sheets.get(el)
    if (!sheet) return
    sheets.delete(el)
    document.adoptedStyleSheets = document.adoptedStyleSheets.filter((s) => s !== sheet)
  }
  const styleOf = (node: Node | null): HTMLStyleElement | null => {
    const el = node instanceof HTMLElement ? node : (node?.parentElement ?? null)
    return el instanceof HTMLStyleElement && host.contains(el) ? el : null
  }
  const eachStyle = (node: Node, fn: (el: HTMLStyleElement) => void): void => {
    if (node instanceof HTMLStyleElement) fn(node)
    else if (node instanceof HTMLElement) node.querySelectorAll('style').forEach(fn)
  }

  const observer = new MutationObserver((records) => {
    for (const r of records) {
      r.addedNodes.forEach((n) => {
        eachStyle(n, sync)
        const owner = styleOf(n) // text added inside an existing <style>
        if (owner && n.nodeType === Node.TEXT_NODE) sync(owner)
      })
      r.removedNodes.forEach((n) => eachStyle(n, drop))
      if (r.type === 'characterData') {
        const owner = styleOf(r.target)
        if (owner) sync(owner)
      }
    }
  })
  observer.observe(host, { childList: true, subtree: true, characterData: true })
  host.querySelectorAll('style').forEach(sync)

  return () => {
    observer.disconnect()
    for (const el of [...sheets.keys()]) drop(el)
  }
}

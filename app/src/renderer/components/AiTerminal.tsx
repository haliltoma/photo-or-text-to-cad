import { FitAddon } from '@xterm/addon-fit'
import { WebLinksAddon } from '@xterm/addon-web-links'
import { type ITheme, Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import { useEffect, useRef } from 'react'
import type { CadaiBridge } from '../../shared/bridge'
import { AI_TEXT } from '../state/aiText'
import type { AiOutputBuffer } from '../state/aiOutput'
import { sanitizePaste } from '../state/aiPaste'
import { writeInChunks } from '../state/aiWrite'
import { mirrorInlineStyles } from './cspStyles'

export type TerminalBridge = Pick<CadaiBridge, 'aiWrite' | 'aiResize' | 'aiOpenLink' | 'copyText'>

interface Props {
  sessionId: string
  /** The session accepts input. An ended session only shows what is left. */
  live: boolean
  buffer: AiOutputBuffer
  bridge: TerminalBridge
  /** Moves keyboard focus into the terminal once (the user just pressed "Başlat"). */
  focusNow: boolean
  /** Asks the app to confirm a multi-line paste; resolves true when the user agrees. */
  confirmPaste: (text: string) => Promise<boolean>
  /** F6 / Ctrl+Shift+Esc inside the terminal: leave it (the terminal swallows most keys). */
  onEscape: () => void
}

/** Reads a design token as a concrete colour in the CURRENT theme (tokens are `light-dark()` values). */
function tokenColor(name: string, fallback: string): string {
  try {
    const probe = document.createElement('span')
    probe.style.color = `var(${name})`
    document.documentElement.appendChild(probe)
    const value = getComputedStyle(probe).color
    probe.remove()
    return value || fallback
  } catch {
    return fallback
  }
}

export function terminalTheme(): ITheme {
  const t = tokenColor
  return {
    background: t('--surface-sunken', '#0c100f'),
    foreground: t('--text-primary', '#e8eeeb'),
    cursor: t('--accent', '#4fc3d6'),
    cursorAccent: t('--surface-sunken', '#0c100f'),
    selectionBackground: t('--accent-subtle', '#12343b'),
    selectionForeground: t('--text-primary', '#e8eeeb'),
    black: t('--text-tertiary', '#56635d'),
    red: t('--status-failed', '#ff8a80'),
    green: t('--status-passed', '#5fd48c'),
    yellow: t('--status-waiting', '#f4b94a'),
    blue: t('--accent', '#4fc3d6'),
    magenta: t('--status-unchecked', '#bca4f2'),
    cyan: t('--accent', '#4fc3d6'),
    white: t('--text-secondary', '#bac5bf'),
    brightBlack: t('--text-tertiary', '#93a09a'),
    brightRed: t('--status-failed', '#ff8a80'),
    brightGreen: t('--status-passed', '#5fd48c'),
    brightYellow: t('--status-waiting', '#f4b94a'),
    brightBlue: t('--accent-hover', '#7ad3e2'),
    brightMagenta: t('--status-unchecked', '#bca4f2'),
    brightCyan: t('--accent-hover', '#7ad3e2'),
    brightWhite: t('--text-primary', '#e8eeeb')
  }
}

/**
 * The xterm view of one AI session. Security rules (xterm.js security guide, research 09 §4):
 * the output is untrusted text; titles (OSC 0/2) are never read, there is no clipboard add-on (OSC 52 does
 * nothing), links open only through the main process after a native confirmation (http/https only), and a
 * multi-line paste is confirmed first. The terminal never sends a command: it only forwards keystrokes to
 * the one live session by id.
 */
export function AiTerminal({ sessionId, live, buffer, bridge, focusNow, confirmPaste, onEscape }: Props) {
  const host = useRef<HTMLDivElement>(null)
  const liveRef = useRef(live)
  const escapeRef = useRef(onEscape)
  const confirmRef = useRef(confirmPaste)
  useEffect(() => {
    liveRef.current = live
    escapeRef.current = onEscape
    confirmRef.current = confirmPaste
  })

  useEffect(() => {
    const el = host.current
    if (!el) return
    Terminal.strings.promptLabel = AI_TEXT.terminalInputLabel
    const style = getComputedStyle(document.documentElement)
    const t = new Terminal({
      allowProposedApi: false,
      cursorBlink: true,
      fontFamily: style.getPropertyValue('--font-mono').trim() || 'monospace',
      fontSize: 13,
      scrollback: 5000,
      screenReaderMode: true, // xterm's accessibility mode: output is mirrored for assistive technology
      minimumContrastRatio: 4.5,
      theme: terminalTheme(),
      // OSC 8 hyperlinks from the program: http(s) only, confirmed by the main process.
      linkHandler: {
        allowNonHttpProtocols: false,
        activate: (_e, uri) => void bridge.aiOpenLink(uri)
      }
    })
    const fit = new FitAddon()
    t.loadAddon(fit)
    t.loadAddon(new WebLinksAddon((_e, uri) => void bridge.aiOpenLink(uri)))
    const stopStyles = mirrorInlineStyles(el) // before open(): xterm writes its style text while opening
    t.open(el)

    const doFit = (): void => {
      if (el.clientWidth < 40 || el.clientHeight < 20) return // hidden or collapsed
      try {
        fit.fit()
      } catch {
        /* not measurable yet */
      }
    }
    doFit()

    // What is already there, then everything that follows.
    const snap = buffer.snapshot()
    if (snap.sessionId === sessionId && snap.data) t.write(snap.data)
    const off = buffer.subscribe((d) => t.write(d))

    // Keystrokes -> the live session (ignored when it ended).
    const dataSub = t.onData((d) => {
      if (liveRef.current) void writeInChunks((piece) => bridge.aiWrite(sessionId, piece), d)
    })
    const resizeSub = t.onResize(({ cols, rows }) => {
      if (liveRef.current) void bridge.aiResize(sessionId, cols, rows)
    })
    if (liveRef.current && t.cols > 1) void bridge.aiResize(sessionId, t.cols, t.rows)

    // Keys the terminal must NOT swallow: the way out, and copy of a selection.
    t.attachCustomKeyEventHandler((e) => {
      if (e.type !== 'keydown') return true
      if (e.key === 'F6' || (e.key === 'Escape' && e.ctrlKey && e.shiftKey)) {
        if (e.key === 'Escape') {
          e.preventDefault()
          escapeRef.current()
        }
        return false // F6 bubbles to the app's region cycling
      }
      const mod = e.ctrlKey || e.metaKey
      if (mod && e.key.toLowerCase() === 'c' && t.hasSelection()) {
        // Ctrl+C with a selection copies; without one it is the program's interrupt key.
        void bridge.copyText(t.getSelection())
        t.clearSelection()
        return false
      }
      return true
    })

    // Paste: cleaned, and a multi-line text asks first. Capture phase: before xterm sees it.
    const onPaste = (e: ClipboardEvent): void => {
      const text = e.clipboardData?.getData('text/plain') ?? ''
      e.preventDefault()
      e.stopPropagation()
      if (text === '' || !liveRef.current) return
      const clean = sanitizePaste(text)
      if (clean === '') return
      if (!/[\r\n]/.test(clean)) return t.paste(clean)
      void confirmRef.current(clean).then((ok) => ok && t.paste(clean))
    }
    el.addEventListener('paste', onPaste, true)

    const ro = new ResizeObserver(() => doFit())
    ro.observe(el)

    const retheme = (): void => {
      t.options.theme = terminalTheme()
    }
    const mo = new MutationObserver(retheme)
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    mq.addEventListener('change', retheme)

    if (focusNow) t.focus()

    return () => {
      off()
      dataSub.dispose()
      resizeSub.dispose()
      ro.disconnect()
      mo.disconnect()
      mq.removeEventListener('change', retheme)
      el.removeEventListener('paste', onPaste, true)
      t.dispose()
      stopStyles()
    }
    // One terminal per session; props that change over time go through refs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId])

  return (
    <div
      className="ai-term"
      ref={host}
      data-testid="ai-terminal"
      role="group"
      aria-label={AI_TEXT.terminalLabel}
    />
  )
}

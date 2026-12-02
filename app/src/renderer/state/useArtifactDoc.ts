import { useEffect, useState } from 'react'

/** A JSON document an artifact holds, as the UI sees it. */
export type Doc<T> =
  | { status: 'none' }
  | { status: 'loading' }
  | { status: 'error'; reason: string }
  | { status: 'ready'; value: T }

export type Parsed<T> = { ok: true; value: T } | { ok: false; reason: string }

const NONE: Doc<never> = { status: 'none' }
const LOADING: Doc<never> = { status: 'loading' }

export interface TextSource {
  artifactText(artifactId: string): Promise<string>
}

/**
 * Loads the text of an artifact and parses it. `scope` (the run id) keeps a document of another run from being
 * shown while the next one loads; inside one run the previous document stays on screen until the new one is
 * ready (a re-run replaces the artifact, the panel must not flash empty). `parse` must be a stable function.
 */
export function useArtifactDoc<T>(
  source: TextSource | null,
  scope: string | null,
  artifact: { id: string } | null,
  parse: (text: string) => Parsed<T>
): Doc<T> {
  const [state, setState] = useState<{ scope: string | null; id: string; doc: Doc<T> } | null>(null)
  const id = artifact?.id ?? null

  useEffect(() => {
    if (!id || !source) return
    let cancelled = false
    source
      .artifactText(id)
      .then((text) => {
        if (!cancelled) setState({ scope, id, doc: toDoc(parse, text) })
      })
      .catch(() => {
        if (!cancelled) setState({ scope, id, doc: { status: 'error', reason: 'Dosya yüklenemedi.' } })
      })
    return () => {
      cancelled = true
    }
  }, [id, scope, source, parse])

  if (!id) return NONE
  if (state?.scope === scope && state.id === id) return state.doc
  if (state?.scope === scope && state.doc.status === 'ready') return state.doc
  return LOADING
}

function toDoc<T>(parse: (text: string) => Parsed<T>, text: string): Doc<T> {
  try {
    const result = parse(text)
    return result.ok ? { status: 'ready', value: result.value } : { status: 'error', reason: result.reason }
  } catch {
    return { status: 'error', reason: 'Dosya okunamadı.' }
  }
}

/** Object URL of a binary artifact (an image), revoked when it is replaced or the component goes away. */
export function useArtifactImageUrl(
  source: { artifactContent(id: string): Promise<ArrayBuffer> } | null,
  artifact: { id: string } | null,
  mime = 'image/png'
): { url: string | null; status: 'none' | 'loading' | 'error' | 'ready' } {
  const [state, setState] = useState<{ id: string; url: string | null; failed: boolean } | null>(null)
  const id = artifact?.id ?? null
  useEffect(() => {
    if (!id || !source) return
    let cancelled = false
    let url: string | null = null
    source
      .artifactContent(id)
      .then((bytes) => {
        if (cancelled) return
        url = URL.createObjectURL(new Blob([bytes], { type: mime }))
        setState({ id, url, failed: false })
      })
      .catch(() => {
        if (!cancelled) setState({ id, url: null, failed: true })
      })
    return () => {
      cancelled = true
      if (url) URL.revokeObjectURL(url)
    }
  }, [id, source, mime])
  if (!id) return { url: null, status: 'none' }
  if (state?.id !== id) return { url: null, status: 'loading' }
  return state.failed ? { url: null, status: 'error' } : { url: state.url, status: 'ready' }
}

export const asParsed =
  <T>(parse: (text: string) => T | null, reason: string) =>
  (text: string): Parsed<T> => {
    const value = parse(text)
    return value === null ? { ok: false, reason } : { ok: true, value }
  }

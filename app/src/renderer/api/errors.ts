/** API.md error table; `network` and `unexpected_response` are client-side only (status 0 / any). */
export type ApiErrorCode =
  | 'invalid_request'
  | 'unauthorized'
  | 'forbidden'
  | 'not_found'
  | 'conflict'
  | 'attempt_limit'
  | 'internal'
  | 'unavailable'
  | 'slicer_not_ready'
  | 'decision_key_required'
  | 'corrupt'
  | 'network'
  | 'unexpected_response'

const KNOWN: ReadonlySet<string> = new Set([
  'invalid_request',
  'unauthorized',
  'forbidden',
  'not_found',
  'conflict',
  'attempt_limit',
  'internal',
  'unavailable',
  'slicer_not_ready',
  'decision_key_required',
  'corrupt'
])

/** The daemon was not started by this app, so the app holds no decision key for it (its own text is English/mixed). */
export const DECISION_KEY_TEXT =
  'Bu karar şu an verilemez: arka plan hizmetini bu uygulama başlatmadığı için karar anahtarı yok. ' +
  'Hizmeti yeniden başlatın (üstteki uyarıdaki "Şimdi yeniden başlat" düğmesi); çalışan iş yoksa uygulama bunu kendisi yapar.'

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: ApiErrorCode,
    message: string,
    readonly hint: string | null = null
  ) {
    super(message)
    this.name = 'ApiError'
  }

  /** User-facing text: message plus the daemon's hint when there is one. */
  get display(): string {
    if (this.code === 'decision_key_required') return DECISION_KEY_TEXT
    return this.hint ? `${this.message} ${this.hint}` : this.message
  }
}

const FALLBACK_CODE: Record<number, ApiErrorCode> = {
  400: 'invalid_request',
  401: 'unauthorized',
  403: 'forbidden',
  404: 'not_found',
  409: 'conflict',
  429: 'attempt_limit'
}

/** Maps a non-2xx response to an ApiError. Never throws; tolerates non-JSON bodies. */
export async function errorFromResponse(res: Response): Promise<ApiError> {
  let body: unknown = null
  try {
    body = await res.json()
  } catch {
    /* not JSON */
  }
  const err = (body as { error?: { code?: unknown; message?: unknown; hint?: unknown } } | null)?.error
  if (err && typeof err.message === 'string') {
    const code: ApiErrorCode =
      typeof err.code === 'string' && KNOWN.has(err.code)
        ? (err.code as ApiErrorCode)
        : (FALLBACK_CODE[res.status] ?? 'internal')
    return new ApiError(res.status, code, err.message, typeof err.hint === 'string' ? err.hint : null)
  }
  return new ApiError(
    res.status,
    FALLBACK_CODE[res.status] ?? (res.status >= 500 ? 'internal' : 'unexpected_response'),
    `Daemon beklenmeyen bir yanıt verdi (HTTP ${res.status}).`
  )
}

export function networkError(cause: unknown): ApiError {
  const detail = cause instanceof Error ? cause.message : String(cause)
  return new ApiError(0, 'network', `Daemon'a ulaşılamadı. ${detail}`)
}

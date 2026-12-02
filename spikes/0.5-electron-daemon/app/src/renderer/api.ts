import type { DaemonInfo } from '../shared'

export type StationStatus = 'pending' | 'running' | 'passed' | 'failed'
export type RunStatus = 'created' | 'running' | 'failed' | 'completed'

export interface Station {
  index: number
  name: string
  status: StationStatus
  reason: string | null
  suggestion: string | null
}

export interface RunSnapshot {
  id: string
  status: RunStatus
  attempt: number
  model_ready: boolean
  stations: Station[]
}

export interface RunEvent {
  seq: number
  type: 'station' | 'run'
  run_status: RunStatus
  attempt: number
  station?: Station
}

export class DaemonClient {
  constructor(private readonly info: DaemonInfo) {}

  // The token travels in the Authorization header only, never in a URL (EventSource can not do that,
  // so SSE is read with fetch + ReadableStream).
  private headers(extra: Record<string, string> = {}): Record<string, string> {
    return { Authorization: `Bearer ${this.info.token}`, ...extra }
  }

  private async request(path: string, init: RequestInit = {}): Promise<Response> {
    const res = await fetch(this.info.baseUrl + path, { ...init, headers: this.headers(init.headers as Record<string, string>) })
    if (!res.ok) throw new Error(`${init.method ?? 'GET'} ${path} -> HTTP ${res.status}`)
    return res
  }

  async createRun(failAt: number | null): Promise<RunSnapshot> {
    const res = await this.request('/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ fail_at: failAt, delay: 0.4 })
    })
    return (await res.json()) as RunSnapshot
  }

  async retry(runId: string): Promise<RunSnapshot> {
    const res = await this.request(`/runs/${runId}/retry`, { method: 'POST' })
    return (await res.json()) as RunSnapshot
  }

  async model(runId: string): Promise<ArrayBuffer> {
    const res = await this.request(`/runs/${runId}/model.glb`)
    return res.arrayBuffer()
  }

  /** Streams run events until the run completes or `signal` aborts. Throws if the connection breaks. */
  async streamEvents(runId: string, onEvent: (event: RunEvent) => void, signal: AbortSignal): Promise<void> {
    const res = await this.request(`/runs/${runId}/events`, { signal, headers: { Accept: 'text/event-stream' } })
    if (!res.body) throw new Error('no response body')
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
    let buffer = ''
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return
      buffer += value
      let end: number
      while ((end = buffer.indexOf('\n\n')) >= 0) {
        const block = buffer.slice(0, end)
        buffer = buffer.slice(end + 2)
        const data = block.split('\n').filter((l) => l.startsWith('data: ')).map((l) => l.slice(6)).join('\n')
        if (data) onEvent(JSON.parse(data) as RunEvent)
      }
    }
  }
}

import type { AiDataEvent } from '../../shared/aiSession'

/**
 * The renderer's copy of the session output. It lives outside the terminal component on purpose: output
 * that arrives while no terminal is mounted (panel just opened, page reloaded) is kept, and a terminal that
 * mounts later starts from `snapshot()` and then follows. Offsets make "replay + live events" exact: a live
 * event that overlaps what the replay already holds only contributes its new tail.
 */
export class AiOutputBuffer {
  private id: string | null = null
  private parts: string[] = []
  private size = 0
  private end = 0
  private listeners = new Set<(data: string) => void>()
  /** Events of a session whose start result has not been seen yet. */
  private early = new Map<string, AiDataEvent[]>()

  constructor(private readonly maxChars = 128 * 1024) {}

  get sessionId(): string | null {
    return this.id
  }

  /** Begins (or re-syncs to) a session from the main process's replay. */
  reset(sessionId: string, replay: string, replayEnd: number): void {
    this.id = sessionId
    this.parts = replay === '' ? [] : [replay]
    this.size = replay.length
    this.end = replayEnd
    const early = this.early.get(sessionId) ?? []
    this.early.clear()
    for (const e of early) this.push(e)
  }

  clear(): void {
    this.id = null
    this.parts = []
    this.size = 0
    this.end = 0
    this.early.clear()
  }

  push(e: AiDataEvent): void {
    if (e.sessionId !== this.id) {
      const list = this.early.get(e.sessionId) ?? []
      if (list.length < 256) list.push(e)
      if (this.early.size > 4) this.early.delete(this.early.keys().next().value as string)
      this.early.set(e.sessionId, list)
      return
    }
    if (e.end <= this.end) return
    const data = e.start < this.end ? e.data.slice(this.end - e.start) : e.data
    if (data === '') return
    this.parts.push(data)
    this.size += data.length
    this.end = e.end
    while (this.size > this.maxChars && this.parts.length > 1) this.size -= this.parts.shift()!.length
    for (const l of this.listeners) l(data)
  }

  snapshot(): { sessionId: string | null; data: string } {
    return { sessionId: this.id, data: this.parts.join('') }
  }

  /** Live output after the snapshot. Returns an unsubscribe function. */
  subscribe(listener: (data: string) => void): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }
}

import { useCallback, useEffect, useRef, useState } from 'react'
import { DaemonClient, type RunEvent, type RunSnapshot, type Station, type StationStatus } from './api'
import { Viewer } from './Viewer'

const STATUS_LABEL: Record<StationStatus, string> = {
  pending: 'bekliyor',
  running: 'çalışıyor',
  passed: 'geçti',
  failed: 'kaldı'
}

const STATION_NAMES = ['Kabul', 'Analiz', 'Yol seçimi', 'Üretim', 'Sayısal doğrulama', 'Görsel doğrulama', 'Mesh hazırlığı', 'Basılabilirlik', 'Dilimleme', 'Geri besleme', 'Teslim']

const emptyStations = (): Station[] =>
  STATION_NAMES.map((name, i) => ({ index: i + 1, name, status: 'pending', reason: null, suggestion: null }))

export function App(): React.JSX.Element {
  const [client, setClient] = useState<DaemonClient | null>(null)
  const [daemonError, setDaemonError] = useState<string | null>(null)
  const [stations, setStations] = useState<Station[]>(emptyStations)
  const [runId, setRunId] = useState<string | null>(null)
  const [runStatus, setRunStatus] = useState<string>('hazır')
  const [failAt, setFailAt] = useState<string>('5')
  const [glb, setGlb] = useState<ArrayBuffer | null>(null)
  const abort = useRef<AbortController | null>(null)

  useEffect(() => {
    const off = window.cadai.onDaemonExit(setDaemonError)
    void window.cadai.getDaemon().then((state) => {
      if (state.status === 'up') setClient(new DaemonClient(state.info))
      else setDaemonError(state.message)
    })
    return off
  }, [])

  const applyEvent = useCallback(
    (runIdNow: string, c: DaemonClient, event: RunEvent) => {
      setRunStatus(event.run_status)
      const st = event.station
      if (!st) return
      setStations((prev) => prev.map((s) => (s.index === st.index ? st : s)))
      if (st.index === 4 && st.status === 'passed') {
        c.model(runIdNow).then(setGlb, (err) => setDaemonError(`Model alınamadı: ${String(err)}`))
      }
    },
    []
  )

  const listen = useCallback(
    (id: string, c: DaemonClient) => {
      abort.current?.abort()
      const controller = new AbortController()
      abort.current = controller
      c.streamEvents(id, (e) => applyEvent(id, c, e), controller.signal).catch((err) => {
        if (!controller.signal.aborted) setDaemonError(`Daemon bağlantısı koptu: ${String(err)}`)
      })
    },
    [applyEvent]
  )

  const start = async (): Promise<void> => {
    if (!client) return
    setGlb(null)
    setStations(emptyStations())
    try {
      const run: RunSnapshot = await client.createRun(failAt === '' ? null : Number(failAt))
      setRunId(run.id)
      setRunStatus(run.status)
      listen(run.id, client)
    } catch (err) {
      setDaemonError(`Hat başlatılamadı: ${String(err)}`)
    }
  }

  const retry = async (): Promise<void> => {
    if (!client || !runId) return
    try {
      await client.retry(runId)
    } catch (err) {
      setDaemonError(`Yeniden deneme başarısız: ${String(err)}`)
    }
  }

  const failed = stations.find((s) => s.status === 'failed')
  const busy = runStatus === 'running' || runStatus === 'created'

  return (
    <div className="app">
      {daemonError && (
        <div role="alert" className="banner" data-testid="daemon-error">
          {daemonError}
        </div>
      )}
      <aside className="line">
        <h1>Fabrika hattı</h1>
        <div className="controls">
          <label>
            Kasıtlı hata
            <select data-testid="fail-select" value={failAt} onChange={(e) => setFailAt(e.target.value)}>
              <option value="">yok</option>
              {STATION_NAMES.map((n, i) => (
                <option key={n} value={i + 1}>
                  {i + 1}. {n}
                </option>
              ))}
            </select>
          </label>
          <button data-testid="start-button" onClick={() => void start()} disabled={!client || busy || daemonError !== null}>
            Hattı başlat
          </button>
        </div>
        <p>
          Hat durumu: <strong data-testid="run-status">{runStatus}</strong>
        </p>
        <ol className="stations">
          {stations.map((s) => (
            <li key={s.index} data-testid={`station-${s.index}`} data-status={s.status} className={`station ${s.status}`}>
              <span className="num">{s.index}</span>
              <span className="name">{s.name}</span>
              <span className="state">{STATUS_LABEL[s.status]}</span>
            </li>
          ))}
        </ol>
        {failed && (
          <div className="failure" data-testid="failure">
            <p data-testid="failure-reason">{failed.reason}</p>
            {failed.suggestion && <p>{failed.suggestion}</p>}
            <button data-testid="retry-button" onClick={() => void retry()}>
              Yeniden dene
            </button>
          </div>
        )}
      </aside>
      <main>
        <Viewer glb={glb} />
      </main>
    </div>
  )
}

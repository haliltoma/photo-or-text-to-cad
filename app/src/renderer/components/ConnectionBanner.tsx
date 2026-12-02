import { type ConnectionState, connectionStatus, daemonDead } from '../state/connection'
import { Icon } from './Icon'

interface Props {
  connection: ConnectionState
  onRestart: () => void
  restarting: boolean
}

/** Shown above the dock while the link is not healthy. A dead daemon offers "Yeniden başlat". */
export function ConnectionBanner({ connection, onRestart, restarting }: Props) {
  const status = connectionStatus(connection)
  if (status === 'connected') return null
  if (status === 'connecting') {
    return (
      <div className="conn-banner" role="status" data-testid="conn-banner" data-kind="connecting">
        <Icon name="running" className="st-running spin" />
        <span>Daemon&rsquo;a bağlanıyor…</span>
      </div>
    )
  }
  if (status === 'preparing') {
    return (
      <div className="conn-banner" role="status" data-testid="conn-banner" data-kind="preparing">
        <Icon name="running" className="st-running spin" />
        <span>Daemon hazırlanıyor: ağır kütüphaneler yükleniyor. Hazır olunca devam edilir.</span>
      </div>
    )
  }
  const dead = daemonDead(connection)
  return (
    <div
      className="conn-banner conn-lost"
      role="alert"
      data-testid="conn-banner"
      data-kind={dead ? 'down' : 'lost'}
    >
      <Icon name="failed" className="st-failed" />
      <span>
        {dead
          ? (connection.message ?? 'Daemon yanıt vermiyor; kapanmış olabilir.')
          : 'Daemon ile bağlantı koptu; yeniden bağlanılıyor. Hat çalışmaya devam eder, olaylar kaybolmaz.'}
      </span>
      {dead ? (
        <button
          type="button"
          className="btn btn-primary btn-sm"
          data-testid="restart-daemon"
          onClick={onRestart}
          disabled={restarting}
        >
          <Icon name="retry" />
          Yeniden başlat
        </button>
      ) : null}
    </div>
  )
}

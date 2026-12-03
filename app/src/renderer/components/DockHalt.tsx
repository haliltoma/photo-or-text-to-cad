import { useState } from 'react'
import type { Blocking } from '../state/selectors'
import { STATION_NAMES, stationNumber } from '../state/labels'
import { Gauge } from './Gauge'
import { Icon } from './Icon'
import { Measure } from './Measure'
import { WaiveDialog } from './WaiveDialog'

interface Props {
  blocking: Blocking | null
  /** Station that stopped the line, known from events even before the snapshot arrives. */
  station: Blocking['station']
  /** The connection allows sending commands. */
  enabled: boolean
  onRetry: () => Promise<boolean>
  /** Receives the station to restart from (the check's `fix_station`, else the halted one). */
  onRerun: (station: Blocking['station']) => Promise<boolean>
  onWaive: (checkIds: string[], reason: string) => Promise<boolean>
  /** Why accepting a warning is passive right now (the app has no decision key); `null` when it works. */
  decisionBlock?: string | null
}

/**
 * The check label comes from the daemon. It sits in the middle of our own words, so it is isolated
 * (`<bdi>`): a stray right-to-left override in it cannot reorder the text around it.
 */
function titleFor(b: Blocking, first: Blocking['checks'][number] | undefined): React.ReactNode {
  if (b.error) return 'Hat durdu: istasyon hata verdi'
  if (!first) return 'Hat durdu'
  return first.status === 'not_checked' ? (
    <>
      Hat durdu: <bdi>{first.label}</bdi> kontrol edilemedi
    </>
  ) : (
    <>
      Hat durdu: <bdi>{first.label}</bdi> tutmadı
    </>
  )
}

/** The stop strip: what stopped the line, the numbers, and the decisions (SPEC §3, face "durdu"). */
export function DockHalt({
  blocking,
  station,
  enabled,
  onRetry,
  onRerun,
  onWaive,
  decisionBlock = null
}: Props) {
  // Block double submits until the run leaves "halted" (the parent re-keys this component per attempt).
  const [sent, setSent] = useState(false)
  const disabled = !enabled || sent
  const act = (fn: () => Promise<boolean>) => () => {
    setSent(true)
    // A rejected command (409, network) leaves the line halted: allow another try.
    void fn().then((ok) => !ok && setSent(false))
  }

  const no = stationNumber(station)
  const first = blocking?.checks[0]
  const [waiveOpen, setWaiveOpen] = useState(false)
  const rerunTarget = first?.fix_station ?? station
  const rerunNo = stationNumber(rerunTarget)

  // "Uyarıyı kabul et" needs a gate failure (not a crash) whose blocking checks are ALL waivable.
  let waiveBlocked: string | null = null
  if (!blocking) waiveBlocked = 'Ayrıntılar yükleniyor.'
  else if (blocking.error || blocking.checks.length === 0)
    waiveBlocked =
      'İstasyon kapı hatasıyla değil, bir hatayla durdu; kabul edilemez, yalnız yeniden denenebilir.'
  else if (blocking.checks.some((c) => !c.waivable))
    waiveBlocked = 'Engelleyen kontrollerden en az biri kabul edilemez; önce düzeltilmeli.'
  if (waiveBlocked === null) waiveBlocked = decisionBlock
  const rest = blocking ? blocking.checks.length - 1 : 0

  return (
    <section
      className="dock-halt"
      aria-labelledby="haltTitle"
      role="alert"
      style={{ paddingTop: 0 }}
      data-testid="dock-halt"
    >
      <div
        className="stopbar"
        aria-hidden="true"
        style={{ margin: '0 calc(var(--space-4) * -1) var(--space-3)' }}
      />
      <div className="dock-head">
        <Icon name="failed" size={28} className="st-failed" />
        <div className="ttl">
          <h2 id="haltTitle">{blocking ? titleFor(blocking, first) : 'Hat durdu'}</h2>
          <span className="where">
            İstasyon{' '}
            <b>
              {no} · {STATION_NAMES[station]}
            </b>
            {first ? (
              <>
                . Kontrol <b data-testid="halt-check-label">{first.label}</b>
              </>
            ) : null}
          </span>
        </div>
        {blocking ? (
          <div className="attempts">
            <span>
              <b>{blocking.attempt.attempt}. deneme</b> kaldı.
            </span>
          </div>
        ) : null}
      </div>

      {!blocking ? (
        <div className="skeleton" aria-label="Ayrıntılar yükleniyor" />
      ) : (
        <>
          {blocking.error ? (
            <p className="qctx" data-testid="halt-error">
              {blocking.error}
            </p>
          ) : null}
          {first ? (
            <div className="halt-grid">
              <div>
                {first.expected !== null && first.expected !== undefined ? (
                  <>
                    <Measure check={first} big />
                    <Gauge
                      expected={first.expected}
                      actual={first.actual}
                      tolerance={first.tolerance}
                      unit={first.unit ?? ''}
                    />
                  </>
                ) : null}
                {first.message ? (
                  <p className="qctx" data-testid="halt-message">
                    {first.message}
                  </p>
                ) : null}
              </div>
              {first.fix_hint ? (
                <div className="fixbox">
                  <p>
                    <Icon name="bulb" size={16} className="" /> <b>Önerilen düzeltme:</b>{' '}
                    <span data-testid="halt-fix">{first.fix_hint}</span>
                  </p>
                </div>
              ) : null}
            </div>
          ) : null}
          {rest > 0 ? (
            <p className="help" style={{ marginTop: 'var(--space-2)' }}>
              Bu istasyonda {rest} kontrol daha kaldı; ayrıntı Rapor sekmesinde.
            </p>
          ) : null}
        </>
      )}

      <div className="actions" role="group" aria-label="Kapıdaki karar seçenekleri">
        <button
          type="button"
          className="btn btn-primary"
          data-testid="retry"
          disabled={disabled}
          onClick={act(onRetry)}
          aria-keyshortcuts="Control+R Meta+R"
        >
          <Icon name="retry" />
          Yeniden dene{' '}
          <span className="kbd-hint">
            <kbd>Ctrl/⌘ R</kbd>
          </span>
        </button>
        <button
          type="button"
          className="btn"
          data-testid="rerun"
          disabled={disabled}
          onClick={act(() => onRerun(rerunTarget))}
          aria-label={`${rerunNo}. istasyondan yeniden çalıştır: ${STATION_NAMES[rerunTarget]}`}
          aria-keyshortcuts="Control+Shift+R Meta+Shift+R"
        >
          <Icon name="rerun" />
          {rerunNo}. istasyondan yeniden çalıştır ({STATION_NAMES[rerunTarget]}){' '}
          <span className="kbd-hint">
            <kbd>Ctrl/⌘ ⇧ R</kbd>
          </span>
        </button>
        <span className="spacer" />
        <span title={waiveBlocked ?? 'Sapmayı gerekçeyle kabul et ve hattı sürdür'}>
          <button
            type="button"
            className="btn btn-caution"
            data-testid="accept"
            disabled={disabled || waiveBlocked !== null}
            aria-describedby="accept-why"
            onClick={() => setWaiveOpen(true)}
          >
            <Icon name="accept" />
            Uyarıyı kabul et…
          </button>
        </span>
        <span className="help" id="accept-why" style={{ alignSelf: 'center' }} data-testid="accept-why">
          {waiveBlocked ?? ''}
        </span>
      </div>
      <WaiveDialog
        open={waiveOpen}
        checks={blocking?.checks.map((c) => c.label) ?? []}
        onCancel={() => setWaiveOpen(false)}
        onConfirm={async (reason) => {
          const ok = await onWaive(blocking?.checks.map((c) => c.id) ?? [], reason)
          if (ok) setWaiveOpen(false)
          return ok
        }}
      />
    </section>
  )
}

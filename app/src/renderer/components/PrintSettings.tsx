import { useEffect, useState } from 'react'
import type { ProfileResolve } from '../api'
import type { AppController } from '../state/controller'
import { formatTemp } from '../state/printFormat'
import { PRINT_TEXT as T } from '../state/printText'
import { summaryFromResolve } from '../state/setupSummary'
import { usePrint } from '../state/usePrint'
import { useDecisionBlock } from '../state/useDecisionBlock'
import { useNow } from '../state/useNow'
import { PrinterPicker } from './PrinterPicker'
import { SetupSummaryView } from './SetupSummaryView'
import { SlicerSection } from './SlicerSetup'
import type { PrintSetup, SetupResponse } from '../api'

/** The saved default setup as numbers: resolves it once so bed volume, nozzle and layer show. */
export function SavedSetup({ controller, setup }: { controller: AppController; setup: SetupResponse }) {
  const s = setup.setup as PrintSetup
  const [resolved, setResolved] = useState<ProfileResolve | null>(null)
  const machine = `${s.machine.vendor}/${s.machine.name}`
  const filament = `${s.filament.vendor}/${s.filament.name}`
  const process = `${s.process.vendor}/${s.process.name}`
  useEffect(() => {
    let cancelled = false
    controller.print
      .resolve({ machine, filament, process, ...(s.bed_type ? { bed_type: s.bed_type } : {}) })
      .then((r) => !cancelled && setResolved(r))
      .catch(() => !cancelled && setResolved(null))
    return () => {
      cancelled = true
    }
  }, [controller, machine, filament, process, s.bed_type])
  const base = summaryFromResolve(resolved, { machine, filament, process, plate: s.bed_type || null })
  // Until the lookup answers, the saved response's own temperatures stand in.
  const t = setup.temperatures
  const summary = {
    ...base,
    machine: s.machine.name,
    filament: s.filament.name,
    process: s.process.name,
    nozzleTemp: base.nozzleTemp ?? (t ? formatTemp(t.nozzle_c, t.nozzle_initial_c) : null),
    bedTemp: base.bedTemp ?? (t?.plate ? formatTemp(t.bed_c, t.bed_initial_c) : null)
  }
  return (
    <>
      <SetupSummaryView summary={summary} testId="saved-setup" />
      {s.bed_type === '' ? (
        <p className="help" data-testid="saved-setup-plate">
          Tabla tipi seçilmedi; hat çalışırken sana soracak.
        </p>
      ) : null}
    </>
  )
}

/** Ayarlar: Dilimleyici, Yazıcı ve malzeme, Kararlar. */
export function PrintSettings({ controller, onClose }: { controller: AppController; onClose?: () => void }) {
  const print = usePrint(controller)
  const blocked = useDecisionBlock(controller)
  const now = useNow()
  const view = controller.print.view(now / 1000)
  const [editing, setEditing] = useState(false)
  const setup = print.setup
  if (print.support === 'no') return null
  const ready = view.phase === 'ready' || view.phase === 'working' ? view.active !== null : false
  return (
    <div className="cn ps-settings" data-testid="print-settings">
      <SlicerSection
        view={view}
        print={print}
        now={now}
        onInstall={() => void controller.print.install()}
        onCheck={() => void controller.print.checkNow()}
        onAuto={(on) => controller.print.setAutoUpdate(on)}
      />
      <section className="cn-sec" aria-labelledby="pr-title" data-testid="printer-section">
        <h3 id="pr-title">{T.printer.heading}</h3>
        <p className="help">{T.printer.intro}</p>
        {setup && !editing ? (
          <>
            <SavedSetup controller={controller} setup={setup} />
            <button
              type="button"
              className="btn btn-sm"
              data-testid="printer-change"
              onClick={() => setEditing(true)}
            >
              {T.printer.change}
            </button>
          </>
        ) : (
          <>
            {!setup ? (
              <p className="help" data-testid="printer-none">
                {T.printer.none}
              </p>
            ) : null}
            <PrinterPicker
              service={controller.print}
              initial={setup?.setup ?? null}
              slicerReady={ready}
              onSaved={() => {
                setEditing(false)
                onClose?.()
              }}
              {...(setup ? { onCancel: () => setEditing(false) } : {})}
            />
          </>
        )}
      </section>
      <section className="cn-sec" aria-labelledby="dc-title">
        <h3 id="dc-title">{T.decision.settingsHeading}</h3>
        <label className="sl-auto">
          <input
            type="checkbox"
            checked={print.humanDecisions === 'app_only'}
            data-testid="human-decisions"
            disabled={blocked !== null}
            title={blocked ?? undefined}
            onChange={(e) => void controller.print.setHumanDecisions(e.target.checked ? 'app_only' : 'relay')}
          />
          <span>
            {T.decision.settingsLabel}
            <span className="help sl-auto-help">{T.decision.settingsHelp}</span>
          </span>
        </label>
      </section>
    </div>
  )
}

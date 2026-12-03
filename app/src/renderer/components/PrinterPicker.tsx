import { useContext, useEffect, useId, useMemo, useRef, useState } from 'react'
import { ControllerContext } from '../state/context'
import { useDecisionBlock } from '../state/useDecisionBlock'
import { ApiError, type PrintSetup, type ProfileItem, type ProfileResolve, type SetupResponse } from '../api'
import type { PrintService } from '../state/printService'
import { PRINT_TEXT as T } from '../state/printText'
import { formatLayer, formatTemp } from '../state/printFormat'
import { groupFilaments, layerFromName, summaryFromResolve } from '../state/setupSummary'
import { Icon } from './Icon'
import { SetupSummaryView } from './SetupSummaryView'

type Load<T> =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'error'; message: string; notReady: boolean }
  | { status: 'ready'; items: T }

/** A result is kept with the key it answers, so a stale answer never shows and no state is set inside an effect. */
type Keyed<T> = { key: string; load: Load<T> } | null
const LOADING = { status: 'loading' } as const

const ref = (p: { vendor: string; name: string }): string => `${p.vendor}/${p.name}`
const same = (a: ProfileItem | null, b: { vendor: string; name: string }): boolean =>
  a !== null && a.vendor === b.vendor && a.name === b.name

function errorState(err: unknown): { status: 'error'; message: string; notReady: boolean } {
  const notReady = err instanceof ApiError && err.code === 'slicer_not_ready'
  return {
    status: 'error',
    notReady,
    message: notReady ? T.printer.waitSlicer : err instanceof ApiError ? err.display : T.printer.loadFailed
  }
}

interface Props {
  service: PrintService
  /** The setup to start from (the saved default), or null. */
  initial: PrintSetup | null
  /** After a successful save. */
  onSaved?: (res: SetupResponse) => void
  onCancel?: () => void
  /** The slicer is ready: lists can be asked for. */
  slicerReady: boolean
  /** Label of the save button (default: "Varsayılan yazıcım olarak kaydet"). */
  saveLabel?: string
  idPrefix?: string
}

/**
 * Printer, filament, quality and plate picker. A machine is searched as you type; filaments and quality
 * profiles are then asked for THAT machine only (the daemon lists what fits). The summary at the bottom shows
 * the numbers the choice leads to: bed volume, nozzle, layer height, nozzle and bed temperature.
 */
export function PrinterPicker({
  service,
  initial,
  onSaved,
  onCancel,
  slicerReady,
  saveLabel,
  idPrefix = 'pp'
}: Props) {
  const uid = useId()
  const blocked = useDecisionBlock(useContext(ControllerContext))
  const [query, setQuery] = useState('')
  const [machinesRes, setMachines] = useState<Keyed<ProfileItem[]>>(null)
  const [machine, setMachine] = useState<ProfileItem | null>(
    initial ? { ...initial.machine, compat: null } : null
  )
  const [filamentsRes, setFilaments] = useState<Keyed<ProfileItem[]>>(null)
  const [filament, setFilament] = useState<ProfileItem | null>(
    initial ? { ...initial.filament, compat: null } : null
  )
  const [processesRes, setProcesses] = useState<Keyed<ProfileItem[]>>(null)
  const [process, setProcess] = useState<ProfileItem | null>(
    initial ? { ...initial.process, compat: null } : null
  )
  const [plate, setPlate] = useState<string | null>(initial?.bed_type ? initial.bed_type : null)
  const [resolvedRes, setResolved] = useState<{
    key: string
    base: string
    value: ProfileResolve | null
  } | null>(null)
  const [saving, setSaving] = useState(false)
  const [savedAt, setSavedAt] = useState<number | null>(null)
  const filamentHead = useRef<HTMLHeadingElement>(null)

  // Machine search: debounced, newest answer wins.
  const machineKey = `${query.trim()}|${slicerReady}`
  useEffect(() => {
    if (!slicerReady || machine) return
    let cancelled = false
    const t = setTimeout(
      () => {
        service
          .searchProfiles({ kind: 'machine', q: query.trim(), limit: 30 })
          .then(
            (r) => !cancelled && setMachines({ key: machineKey, load: { status: 'ready', items: r.items } })
          )
          .catch((e: unknown) => !cancelled && setMachines({ key: machineKey, load: errorState(e) }))
      },
      query ? 180 : 0
    )
    return () => {
      cancelled = true
      clearTimeout(t)
    }
  }, [service, query, machine, slicerReady, machineKey])
  const machines: Load<ProfileItem[]> = machinesRes?.key === machineKey ? machinesRes.load : LOADING

  // Filaments and quality profiles that fit the chosen machine.
  const machineRef = machine ? ref(machine) : null
  useEffect(() => {
    if (!machineRef || !slicerReady) return
    let cancelled = false
    service
      .searchProfiles({ kind: 'filament', machine: machineRef, limit: 100 })
      .then((r) => !cancelled && setFilaments({ key: machineRef, load: { status: 'ready', items: r.items } }))
      .catch((e: unknown) => !cancelled && setFilaments({ key: machineRef, load: errorState(e) }))
    service
      .searchProfiles({ kind: 'process', machine: machineRef, limit: 100 })
      .then((r) => !cancelled && setProcesses({ key: machineRef, load: { status: 'ready', items: r.items } }))
      .catch((e: unknown) => !cancelled && setProcesses({ key: machineRef, load: errorState(e) }))
    return () => {
      cancelled = true
    }
  }, [service, machineRef, slicerReady])
  const filaments: Load<ProfileItem[]> = filamentsRes?.key === machineRef ? filamentsRes.load : LOADING
  const processes: Load<ProfileItem[]> = processesRes?.key === machineRef ? processesRes.load : LOADING

  // What the choice leads to (numbers, plates, plausibility warnings).
  const filamentRef = filament ? ref(filament) : null
  const processRef = process ? ref(process) : null
  const resolveBase = `${machineRef}|${filamentRef}|${processRef}`
  const resolveKey = `${resolveBase}|${plate}`
  useEffect(() => {
    if (!machineRef || !filamentRef || !slicerReady) return
    let cancelled = false
    service
      .resolve({
        machine: machineRef,
        filament: filamentRef,
        ...(processRef ? { process: processRef } : {}),
        ...(plate ? { bed_type: plate } : {})
      })
      .then((r) => !cancelled && setResolved({ key: resolveKey, base: resolveBase, value: r }))
      .catch(() => !cancelled && setResolved({ key: resolveKey, base: resolveBase, value: null }))
    return () => {
      cancelled = true
    }
  }, [service, machineRef, filamentRef, processRef, plate, slicerReady, resolveKey, resolveBase])
  // While a new plate is being looked up, the last answer for the same printer and filament stays on screen.
  const resolved =
    resolvedRes && (resolvedRes.key === resolveKey || resolvedRes.base === resolveBase)
      ? resolvedRes.value
      : null

  // A plate the profile decides itself is taken; several plates are the user's choice.
  const plates = useMemo(() => resolved?.bed?.options ?? [], [resolved])
  const decided = resolved?.bed?.bed_type ?? null
  const shownPlate =
    plate !== null && (plates.length === 0 || plates.some((p) => p.plate === plate)) ? plate : decided

  const summary = useMemo(
    () =>
      summaryFromResolve(resolved, {
        ...(machineRef ? { machine: machineRef } : {}),
        ...(filamentRef ? { filament: filamentRef } : {}),
        ...(processRef ? { process: processRef } : {}),
        plate: shownPlate
      }),
    [resolved, machineRef, filamentRef, processRef, shownPlate]
  )
  const complete = machine && filament && process && shownPlate
  const grouped = filaments.status === 'ready' ? groupFilaments(filaments.items) : null

  async function save(): Promise<void> {
    if (!machine || !filament || !process || !shownPlate || saving) return
    setSaving(true)
    const res = await service.saveSetup({
      machine: { vendor: machine.vendor, name: machine.name },
      filament: { vendor: filament.vendor, name: filament.name },
      process: { vendor: process.vendor, name: process.name },
      bed_type: shownPlate
    })
    setSaving(false)
    if (res) {
      setSavedAt(Date.now())
      onSaved?.(res)
    }
  }

  const pickMachine = (m: ProfileItem): void => {
    setMachine(m)
    setFilament(null)
    setProcess(null)
    setPlate(null)
    setResolved(null)
    setSavedAt(null)
    setTimeout(() => filamentHead.current?.focus(), 0)
  }
  const pickFilament = (f: ProfileItem): void => {
    setFilament(f)
    setPlate(null)
    setSavedAt(null)
  }

  return (
    <div className="pp" data-testid={`${idPrefix}-picker`}>
      <section aria-labelledby={`${uid}-m`}>
        <h4 id={`${uid}-m`}>{T.printer.machineHeading}</h4>
        {machine ? (
          <p className="pp-chosen">
            <Icon name="printer" size={16} />
            <b data-testid={`${idPrefix}-machine`}>{machine.name}</b>
            <span className="help">({machine.vendor})</span>
            <button
              type="button"
              className="btn btn-quiet btn-sm"
              data-testid={`${idPrefix}-machine-change`}
              onClick={() => {
                setMachine(null)
                setQuery('')
              }}
            >
              {T.printer.change}
            </button>
          </p>
        ) : !slicerReady ? (
          <p className="help" data-testid={`${idPrefix}-wait`}>
            {T.printer.waitSlicer}
          </p>
        ) : (
          <>
            <label className="fl" htmlFor={`${uid}-q`}>
              {T.printer.machineSearch}
            </label>
            <input
              id={`${uid}-q`}
              type="search"
              className="field"
              autoComplete="off"
              data-testid={`${idPrefix}-search`}
              value={query}
              aria-describedby={`${uid}-qh`}
              onChange={(e) => setQuery(e.target.value)}
            />
            <span className="help" id={`${uid}-qh`}>
              {T.printer.machineHint}
            </span>
            {machines.status === 'error' ? (
              <p className="help" role="alert">
                {machines.message}
              </p>
            ) : machines.status === 'ready' && machines.items.length === 0 ? (
              <p className="help" data-testid={`${idPrefix}-noresult`}>
                {T.printer.noResult}
              </p>
            ) : (
              <ul
                className="pp-list"
                aria-label="Yazıcılar"
                data-testid={`${idPrefix}-machines`}
                aria-busy={machines.status === 'loading'}
              >
                {machines.status === 'ready'
                  ? machines.items.map((m) => (
                      <li key={ref(m)}>
                        <button
                          type="button"
                          className="pp-item"
                          data-testid="pp-machine-item"
                          onClick={() => pickMachine(m)}
                        >
                          <b>{m.name}</b>
                          <span className="help">{m.vendor}</span>
                        </button>
                      </li>
                    ))
                  : null}
              </ul>
            )}
          </>
        )}
      </section>

      {machine ? (
        <section aria-labelledby={`${uid}-f`}>
          <h4 id={`${uid}-f`} tabIndex={-1} ref={filamentHead}>
            {T.printer.filamentHeading}
          </h4>
          {filament ? (
            <p className="pp-chosen">
              <b data-testid={`${idPrefix}-filament`}>{filament.name}</b>
              <button
                type="button"
                className="btn btn-quiet btn-sm"
                onClick={() => {
                  setFilament(null)
                  setPlate(null)
                }}
              >
                {T.printer.change}
              </button>
            </p>
          ) : filaments.status === 'loading' ? (
            <div className="skeleton" role="status" aria-label="Filamentler yükleniyor" />
          ) : filaments.status === 'error' ? (
            <p className="help" role="alert">
              {filaments.message}
            </p>
          ) : grouped ? (
            <div data-testid={`${idPrefix}-filaments`}>
              {grouped.known.map((g) => (
                <fieldset key={g.material} className="pp-group">
                  <legend>{g.material}</legend>
                  <ul className="pp-list">
                    {g.items.map((f) => (
                      <li key={ref(f)}>
                        <button
                          type="button"
                          className="pp-item"
                          data-testid="pp-filament-item"
                          aria-pressed={same(filament, f)}
                          onClick={() => pickFilament(f)}
                        >
                          <b>{f.name}</b>
                          <span className="help">{f.vendor}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </fieldset>
              ))}
              {grouped.unknown.length > 0 ? (
                <fieldset className="pp-group pp-unknown" data-testid={`${idPrefix}-unknown`}>
                  <legend>{T.printer.unknownHeading}</legend>
                  <p className="help">{T.printer.unknownHelp}</p>
                  <ul className="pp-list">
                    {grouped.unknown.map((f) => (
                      <li key={ref(f)}>
                        <button
                          type="button"
                          className="pp-item"
                          data-testid="pp-filament-item"
                          onClick={() => pickFilament(f)}
                        >
                          <b>{f.name}</b>
                          <span className="help">{f.vendor}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </fieldset>
              ) : null}
            </div>
          ) : null}
        </section>
      ) : null}

      {machine && filament ? (
        <section aria-labelledby={`${uid}-p`}>
          <h4 id={`${uid}-p`}>{T.printer.processHeading}</h4>
          {processes.status === 'ready' ? (
            <ul className="pp-list" data-testid={`${idPrefix}-processes`}>
              {processes.items.map((p) => {
                const layer = layerFromName(p.name)
                return (
                  <li key={ref(p)}>
                    <button
                      type="button"
                      className="pp-item"
                      data-testid="pp-process-item"
                      aria-pressed={same(process, p)}
                      onClick={() => {
                        setProcess(p)
                        setSavedAt(null)
                      }}
                    >
                      <b>{layer !== null ? `${formatLayer(layer)} mm` : p.name}</b>
                      <span className="help">{p.name}</span>
                    </button>
                  </li>
                )
              })}
            </ul>
          ) : processes.status === 'error' ? (
            <p className="help" role="alert">
              {processes.message}
            </p>
          ) : (
            <div className="skeleton" role="status" aria-label="Kalite listesi yükleniyor" />
          )}
        </section>
      ) : null}

      {machine && filament && plates.length > 0 ? (
        <fieldset className="pp-plates" aria-describedby={`${uid}-ph`}>
          <legend>{T.printer.plateHeading}</legend>
          <p className="help" id={`${uid}-ph`}>
            {plates.length === 1 && decided
              ? T.printer.plateAuto(resolved?.bed?.reason ?? plates[0]!.plate)
              : T.printer.platePick}
          </p>
          {plates.map((p) => (
            <label key={p.plate} className="pp-plate">
              <input
                type="radio"
                name={`${uid}-plate`}
                value={p.plate}
                checked={shownPlate === p.plate}
                data-testid="pp-plate-item"
                onChange={() => {
                  setPlate(p.plate)
                  setSavedAt(null)
                }}
              />
              <b>{p.plate}</b>
              <span className="help">
                {p.temp_c !== null && p.temp_c > 0
                  ? `Tabla ${formatTemp(p.temp_c, p.initial_layer_c)}`
                  : 'Sıcaklık tanımsız (dilimleyicinin varsayılanı kullanılır)'}
              </span>
            </label>
          ))}
        </fieldset>
      ) : null}

      {machine && filament ? (
        <section aria-labelledby={`${uid}-s`} className="pp-summary">
          <h4 id={`${uid}-s`}>{T.printer.summaryHeading}</h4>
          <SetupSummaryView summary={{ ...summary, machine: machine.name }} testId={`${idPrefix}-summary`} />
        </section>
      ) : null}

      <div className="actions pp-actions">
        <button
          type="button"
          className="btn btn-primary"
          data-testid={`${idPrefix}-save`}
          disabled={!complete || saving || blocked !== null}
          title={blocked ?? undefined}
          aria-describedby={complete ? undefined : `${uid}-need`}
          onClick={() => void save()}
        >
          {saving ? T.printer.saving : (saveLabel ?? T.printer.save)}
        </button>
        {onCancel ? (
          <button type="button" className="btn" onClick={onCancel}>
            {T.printer.cancel}
          </button>
        ) : null}
        {savedAt !== null ? (
          <span className="help" role="status" data-testid={`${idPrefix}-saved`}>
            {T.printer.saved}
          </span>
        ) : null}
        {!complete ? (
          <span className="help" id={`${uid}-need`}>
            {machine ? T.printer.needAll : T.printer.pickFirst}
          </span>
        ) : null}
      </div>
    </div>
  )
}

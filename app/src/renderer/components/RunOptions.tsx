import { useContext, useEffect, useId, useState } from 'react'
import { ControllerContext } from '../state/context'
import { PRINT_TEXT as T } from '../state/printText'
import { usePrint } from '../state/usePrint'
import { useDecisionBlock } from '../state/useDecisionBlock'

/**
 * "Dilimleme yapma, yalnızca model dosyalarını ver": a per-run switch. It is saved at once (the line reads it
 * when it reaches the printability station), so there is nothing to confirm. Not shown when the daemon has no
 * print support. `onChanged` lets a caller restart the printability station after a late change.
 */
export function RunOptions({
  runId,
  onChanged
}: {
  runId: string
  onChanged?: (modelOnly: boolean) => void
}) {
  const controller = useContext(ControllerContext)
  if (!controller) return null
  return <RunOptionsBody runId={runId} onChanged={onChanged} controller={controller} />
}

function RunOptionsBody({
  runId,
  onChanged,
  controller
}: {
  runId: string
  onChanged: ((modelOnly: boolean) => void) | undefined
  controller: NonNullable<React.ContextType<typeof ControllerContext>>
}) {
  const print = usePrint(controller)
  const blocked = useDecisionBlock(controller)
  const id = useId()
  const [modelOnly, setModelOnly] = useState<boolean | null>(null)
  const [busy, setBusy] = useState(false)
  const supported = print.support === 'yes'
  useEffect(() => {
    if (!supported) return
    let cancelled = false
    void controller.print.getRunPrint(runId).then((p) => !cancelled && p !== null && setModelOnly(!p))
    return () => {
      cancelled = true
    }
  }, [controller, runId, supported])
  if (!supported) return null
  return (
    <div className="run-options" data-testid="run-options">
      <label className="sl-auto" htmlFor={id}>
        <input
          id={id}
          type="checkbox"
          checked={modelOnly === true}
          disabled={busy || modelOnly === null || blocked !== null}
          title={blocked ?? undefined}
          data-testid="model-only"
          aria-describedby={`${id}-h`}
          onChange={(e) => {
            const next = e.target.checked
            setModelOnly(next) // shown at once; undone when the daemon refuses
            setBusy(true)
            void controller.print.setRunPrint(runId, !next).then((ok) => {
              setBusy(false)
              if (ok) {
                if (next) controller.inform(T.options.saved)
                onChanged?.(next)
              } else setModelOnly(!next)
            })
          }}
        />
        <span>
          {T.options.label}
          <span className="help sl-auto-help" id={`${id}-h`}>
            {T.options.help}
          </span>
        </span>
      </label>
    </div>
  )
}

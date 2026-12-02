import { useState } from 'react'
import type { AppController } from '../state/controller'
import { PRINT_TEXT as T } from '../state/printText'
import { usePrint } from '../state/usePrint'
import { Icon } from './Icon'
import { RunOptions } from './RunOptions'
import { PrinterPicker } from './PrinterPicker'

/**
 * While the line waits for the AI to propose a printer, the user does not have to wait: "Yazıcımı kendim
 * seçeyim" opens the picker right here. The choice is saved as the default setup (the user confirms it by
 * choosing) and the line is asked to look again; it then shows the confirmation card.
 */
export function SelfPick({ controller, runId }: { controller: AppController; runId?: string | null }) {
  const print = usePrint(controller)
  const [open, setOpen] = useState(false)
  const ready = (print.status?.slicer.active ?? null) !== null
  if (print.support === 'no') return null
  if (!open)
    return (
      <div className="selfpick" data-testid="selfpick">
        <p className="help">{T.printer.selfPickHelp}</p>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          data-testid="selfpick-open"
          onClick={() => setOpen(true)}
        >
          <Icon name="printer" size={16} />
          {T.printer.selfPick}
        </button>
        {runId ? <RunOptions runId={runId} onChanged={() => void controller.rerun('printability')} /> : null}
      </div>
    )
  return (
    <div className="selfpick selfpick-open" data-testid="selfpick">
      <PrinterPicker
        service={controller.print}
        initial={print.setup?.setup ?? null}
        slicerReady={ready}
        idPrefix="sp"
        saveLabel="Bu kurulumu kullan"
        onCancel={() => setOpen(false)}
        onSaved={() => {
          setOpen(false)
          controller.inform('Kurulum kaydedildi. Hat onayını istiyor.')
          void controller.advance()
        }}
      />
    </div>
  )
}

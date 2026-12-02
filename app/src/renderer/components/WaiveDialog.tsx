import { useEffect, useRef, useState } from 'react'

export const MIN_REASON = 3

interface Props {
  open: boolean
  /** Labels of the checks being accepted. */
  checks: string[]
  onCancel: () => void
  onConfirm: (reason: string) => Promise<boolean>
}

/** Confirmation with a mandatory reason (at least 3 characters) before accepting failed checks. */
export function WaiveDialog({ open, checks, onCancel, onConfirm }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) {
      setReason('')
      d.showModal()
    }
    if (!open && d.open) d.close()
  }, [open])
  const valid = reason.trim().length >= MIN_REASON

  return (
    <dialog ref={ref} aria-labelledby="waiveTitle" onClose={onCancel} data-testid="waive-dialog">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (!valid || busy) return
          setBusy(true)
          void onConfirm(reason.trim()).finally(() => setBusy(false))
        }}
      >
        <h2 id="waiveTitle">Bu sapmayı kabul etmek istediğine emin misin?</h2>
        <p style={{ maxWidth: '62ch' }}>
          Kontrol &quot;kaldı&quot; olarak kalır; kabul, gerekçenle birlikte kayda geçer ve teslim raporunda
          görünür. İstasyon &quot;Uyarıyla geçti&quot; olarak işaretlenir ve hat devam eder.
        </p>
        <ul className="help" style={{ margin: 'var(--space-2) 0 var(--space-3) var(--space-4)' }}>
          {checks.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
        <label className="fl" htmlFor="waiveReason">
          Gerekçe (en az {MIN_REASON} karakter)
        </label>
        <input
          id="waiveReason"
          className="field"
          data-testid="waive-reason"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="Örnek: delik 2 ayar vidasıyla düzeltilecek"
          autoComplete="off"
          required
          aria-required="true"
        />
        <div className="actions">
          <button
            type="submit"
            className="btn btn-caution"
            data-testid="waive-confirm"
            disabled={!valid || busy}
          >
            Sapmayı kabul et ve devam et
          </button>
          <button type="button" className="btn btn-quiet" onClick={onCancel}>
            Vazgeç
          </button>
        </div>
      </form>
    </dialog>
  )
}

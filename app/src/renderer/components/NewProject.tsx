import { useState } from 'react'

/** Empty state: no project yet. Creates a project and its first run. */
export function NewProject({
  enabled,
  onCreate,
  before
}: {
  enabled: boolean
  onCreate: (name: string) => Promise<void>
  /** Shown above the form ("Başlamak için" card). */
  before?: React.ReactNode
}) {
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const ok = enabled && !busy && name.trim() !== ''
  return (
    <div className="dropzone" data-testid="new-project">
      <div className="dz-stack">
        {before}
        <form
          className="dz-inner"
          onSubmit={(e) => {
            e.preventDefault()
            if (!ok) return
            setBusy(true)
            void onCreate(name).finally(() => setBusy(false))
          }}
        >
          <h2>Yeni proje</h2>
          <p>Her proje birden çok çalıştırma içerir. Önce bir ad ver.</p>
          <div className="dz-form">
            <label className="fl" htmlFor="projectName">
              Proje adı
            </label>
            <input
              id="projectName"
              className="field"
              data-testid="project-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Örnek: L braket, M4"
              autoComplete="off"
              maxLength={120}
            />
          </div>
          <div className="dz-actions">
            <button type="submit" className="btn btn-primary" data-testid="create-project" disabled={!ok}>
              Proje oluştur
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

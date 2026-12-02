import { useEffect, useRef, useState } from 'react'
import type { Project } from '../api'
import { GUIDE_TEXT } from '../state/guideText'

function useModal(open: boolean, onClose: () => void) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])
  return { ref, onClose }
}

export function ShortcutsDialog({
  open,
  onClose,
  onOpenGuide
}: {
  open: boolean
  onClose: () => void
  onOpenGuide: () => void
}) {
  const { ref } = useModal(open, onClose)
  const rows: [string, string][] = [
    ['F6 / Shift+F6', 'Bölgeler arasında geç: hat, 3D, dock, yapay zekâ, sağ panel'],
    ['Ctrl+Shift+Esc', 'Yapay zekâ terminalinden çık (terminal diğer tuşları yutar)'],
    ['Ctrl/⌘ 1, 2, 3', 'Sağ panel: Girdi ve özet, Rapor, Ayarlar'],
    ['Ctrl/⌘ ,', 'Ayarlar (Gelişmiş: başka bir programdan bağlan)'],
    ['↑ ↓ Home End', 'Hat listesinde gez (Enter ya da boşluk: raporu aç)'],
    ['Ctrl/⌘ R', 'Yeniden dene (yalnız hat durduğunda)'],
    ['Ctrl/⌘ Shift R', 'Bu istasyondan yeniden çalıştır (yalnız hat durduğunda)'],
    ['Ctrl/⌘ Enter', 'Soruyu yanıtla; girdiyle hattı başlat'],
    ['3D odaklıyken 1-6, 0', 'Ön, arka, sağ, sol, üst, alt; ana görünüm'],
    ['3D odaklıyken M', 'Ölçü etiketlerini göster ya da gizle'],
    ['?', 'Bu pencere']
  ]
  return (
    <dialog ref={ref} aria-labelledby="kbdTitle" onClose={onClose} data-testid="shortcuts">
      <h2 id="kbdTitle">Klavye kısayolları</h2>
      <dl>
        {rows.map(([k, v]) => (
          <div key={k} style={{ display: 'contents' }}>
            <dt>
              <kbd>{k}</kbd>
            </dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      <div className="actions">
        <button
          type="button"
          className="btn"
          data-testid="shortcuts-open-guide"
          onClick={() => {
            onClose()
            onOpenGuide()
          }}
        >
          {GUIDE_TEXT.menuOpen}
        </button>
        <button type="button" className="btn btn-primary" onClick={onClose}>
          Kapat
        </button>
      </div>
    </dialog>
  )
}

interface ProjectsProps {
  open: boolean
  projects: readonly Project[]
  currentId: string | null
  enabled: boolean
  onClose: () => void
  onSelect: (id: string) => void
  onCreate: (name: string) => void
  onNewRun: () => void
}

export function ProjectsDialog({
  open,
  projects,
  currentId,
  enabled,
  onClose,
  onSelect,
  onCreate,
  onNewRun
}: ProjectsProps) {
  const { ref } = useModal(open, onClose)
  const [name, setName] = useState('')
  return (
    <dialog ref={ref} aria-labelledby="projTitle" onClose={onClose} data-testid="projects-dialog">
      <h2 id="projTitle">Projeler</h2>
      {projects.length === 0 ? (
        <p className="help">Henüz proje yok.</p>
      ) : (
        <ul className="opts" style={{ listStyle: 'none', marginBottom: 'var(--space-3)' }}>
          {projects.map((p) => (
            <li key={p.id}>
              <button
                type="button"
                className="btn"
                style={{ width: '100%', justifyContent: 'space-between' }}
                aria-current={p.id === currentId ? 'true' : undefined}
                disabled={!enabled}
                onClick={() => {
                  onSelect(p.id)
                  onClose()
                }}
              >
                <span>{p.name}</span>
                <span className="help">{p.run_ids.length} çalıştırma</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (!name.trim() || !enabled) return
          onCreate(name)
          setName('')
          onClose()
        }}
      >
        <label className="fl" htmlFor="dlgProjectName">
          Yeni proje
        </label>
        <div style={{ display: 'flex', gap: 'var(--space-2)' }}>
          <input
            id="dlgProjectName"
            className="field"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Proje adı"
            autoComplete="off"
          />
          <button type="submit" className="btn btn-primary" disabled={!enabled || !name.trim()}>
            Oluştur
          </button>
        </div>
      </form>
      <div className="actions">
        {currentId ? (
          <button
            type="button"
            className="btn"
            disabled={!enabled}
            onClick={() => {
              onNewRun()
              onClose()
            }}
          >
            Bu projede yeni çalıştırma
          </button>
        ) : null}
        <button type="button" className="btn btn-quiet" onClick={onClose}>
          Kapat
        </button>
      </div>
    </dialog>
  )
}

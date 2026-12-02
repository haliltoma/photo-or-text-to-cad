import { useRef, useState } from 'react'
import type { InputBody } from '../api'
import type { StartResult } from '../state/controller'
import { ACCEPTED_TEXT, PICKER_ACCEPT, isImageName } from '../state/inputPolicy'
import { Icon } from './Icon'
import { RunOptions } from './RunOptions'

export interface Attachment {
  name: string
  path: string
  kind: 'image' | 'file'
  /** The daemon took this file; never send it twice. */
  sent: boolean
  /** The daemon's own words (message + hint) when it refused the file. */
  error: string | null
}

interface Props {
  enabled: boolean
  /** Resolves a dropped/selected File to its absolute local path (preload bridge). */
  pathForFile: (file: File) => string
  onStart: (inputs: InputBody[]) => Promise<StartResult>
  onReject: (message: string) => void
  /** The run being filled: the "yalnızca model" switch belongs to it. */
  runId?: string | null
}

/** Entry form of an idle run: describe the part and/or drop files, then start the line. */
export function InputPanel({ enabled, pathForFile, onStart, onReject, runId = null }: Props) {
  const [text, setText] = useState('')
  const [textSent, setTextSent] = useState(false)
  const [files, setFiles] = useState<Attachment[]>([])
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const picker = useRef<HTMLInputElement>(null)

  function addFiles(list: FileList | File[]): void {
    const next: Attachment[] = []
    for (const file of Array.from(list)) {
      let path = ''
      try {
        path = pathForFile(file)
      } catch {
        /* handled below */
      }
      if (!path) {
        onReject(`"${file.name}" için dosya yolu alınamadı.`)
        continue
      }
      if (!files.some((f) => f.path === path) && !next.some((f) => f.path === path)) {
        next.push({
          name: file.name,
          path,
          kind: isImageName(file.name) ? 'image' : 'file',
          sent: false,
          error: null
        })
      }
    }
    if (next.length > 0) setFiles((prev) => [...prev, ...next])
  }

  const rejected = files.filter((f) => f.error !== null)
  const hasInput = (!textSent && text.trim() !== '') || files.length > 0
  const canStart = enabled && !busy && hasInput && rejected.length === 0

  async function start(): Promise<void> {
    if (!canStart) return
    setBusy(true)
    const inputs: InputBody[] = []
    for (const f of files) if (!f.sent) inputs.push({ kind: f.kind, path: f.path })
    if (!textSent && text.trim() !== '') inputs.push({ kind: 'text', text: text.trim() })
    const result = await onStart(inputs)
    const posted = new Set(
      result.posted.filter((i) => i.kind !== 'text').map((i) => (i as { path: string }).path)
    )
    const refused = new Map(
      result.rejected
        .filter((r) => r.input.kind !== 'text')
        .map((r) => [(r.input as { path: string }).path, r.message])
    )
    if (result.posted.some((i) => i.kind === 'text')) setTextSent(true)
    setFiles((prev) =>
      prev.map((f) => ({
        ...f,
        sent: f.sent || posted.has(f.path),
        error: refused.get(f.path) ?? f.error
      }))
    )
    if (!result.started) setBusy(false)
  }

  return (
    <div
      className={`dropzone${over ? ' is-over' : ''}${rejected.length > 0 ? ' has-refusal' : ''}`}
      data-testid="dropzone"
      onDragOver={(e) => {
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setOver(false)
        addFiles(e.dataTransfer.files)
      }}
    >
      <div className="dz-inner">
        <svg className="ic" style={{ width: 40, height: 40, color: 'var(--accent)' }} aria-hidden="true">
          <use href="#i-upload" />
        </svg>
        <h2>Bir fotoğraf ya da dosya bırak, ya da parçayı yaz</h2>
        <p>
          Hat girdiyi okur, ölçüleri netleştirmek için sorular sorar, modeli kurar ve her adımda sayıyla
          doğrular.
        </p>
        <div className="dz-form">
          <label className="fl" htmlFor="briefText">
            Parça tarifi
          </label>
          <textarea
            id="briefText"
            className="field"
            data-testid="brief-text"
            rows={3}
            value={text}
            readOnly={textSent}
            placeholder="Örnek: 40×60 mm, 4 delikli L braket, M4 vidalar için"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                e.preventDefault()
                void start()
              }
            }}
            aria-describedby="briefHelp"
          />
          <span className="help" id="briefHelp">
            {textSent
              ? 'Tarif hatta gönderildi; değiştirilemez.'
              : 'Ölçü ve vida boyutu yazarsan daha az soru sorulur.'}
          </span>
        </div>
        {runId ? <RunOptions runId={runId} /> : null}
        {files.length > 0 ? (
          <ul className="attach" aria-label="Eklenen dosyalar" style={{ listStyle: 'none' }}>
            {files.map((f) => (
              <li key={f.path} className={`att${f.error ? ' att-rejected' : ''}`} data-testid="attachment">
                {f.error ? <Icon name="failed" size={16} className="st-failed" /> : <i aria-hidden="true" />}
                <span>{f.name}</span>
                <button
                  type="button"
                  className="btn btn-quiet btn-sm"
                  aria-label={`${f.name} dosyasını kaldır`}
                  disabled={f.sent && !f.error}
                  onClick={() => setFiles((prev) => prev.filter((x) => x.path !== f.path))}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        {rejected.length > 0 ? (
          <div className="dz-errors" role="alert" data-testid="dz-rejected">
            <h3>Kabul edilmeyen dosya{rejected.length > 1 ? 'lar' : ''}</h3>
            <ul style={{ listStyle: 'none' }}>
              {rejected.map((f) => (
                <li key={f.path}>
                  <b>{f.name}</b>
                  <span data-testid="dz-rejected-reason">{f.error}</span>
                </li>
              ))}
            </ul>
            <p className="help">Dosyayı kaldır (×), sonra &quot;Hattı başlat&quot;a yeniden bas.</p>
          </div>
        ) : null}
        <div className="dz-actions">
          <button
            type="button"
            className="btn btn-primary"
            data-testid="start-run"
            disabled={!canStart}
            onClick={() => void start()}
          >
            Hattı başlat{' '}
            <span className="kbd-hint">
              <kbd>Ctrl/⌘ ↵</kbd>
            </span>
          </button>
          <button type="button" className="btn" onClick={() => picker.current?.click()}>
            Dosya seç…
          </button>
          <input
            ref={picker}
            type="file"
            multiple
            hidden
            data-testid="file-picker"
            accept={PICKER_ACCEPT}
            onChange={(e) => {
              if (e.target.files) addFiles(e.target.files)
              e.target.value = ''
            }}
          />
        </div>
        <p className="dz-types" data-testid="dz-types">
          {ACCEPTED_TEXT}
        </p>
      </div>
    </div>
  )
}

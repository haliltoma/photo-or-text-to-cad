import { useCallback, useEffect, useState } from 'react'
import type { AllowedFolders as Folders } from '../api'

export interface FoldersApi {
  load(): Promise<Folders | null>
  save(folders: string[]): Promise<{ ok: true; data: Folders } | { ok: false; message: string }>
}

interface Props {
  api: FoldersApi
  /** Native folder dialog (main process); `null` = cancelled. */
  pickFolder: () => Promise<string | null>
  /** Why the buttons are passive (the app holds no decision key yet); `null` when they work. */
  blocked: string | null
  /** The daemon answers (connected); the list is loaded again each time it becomes so. */
  ready?: boolean
}

/** Ayarlar: the folders the AI may name input files from. The user's own dragged files are not limited by this. */
export function AllowedFolders({ api, pickFolder, blocked, ready = true }: Props) {
  const [data, setData] = useState<Folders | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!ready) return
    let cancelled = false
    api
      .load()
      .then((d) => !cancelled && setData(d))
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [api, ready])

  const save = useCallback(
    async (folders: string[]) => {
      setBusy(true)
      setError(null)
      const result = await api.save(folders)
      if (result.ok) setData(result.data)
      else setError(result.message)
      setBusy(false)
    },
    [api]
  )

  if (data === null) return null
  const passive = busy || blocked !== null

  const add = async (): Promise<void> => {
    const picked = await pickFolder()
    if (picked && !data.folders.includes(picked)) await save([...data.folders, picked])
  }

  return (
    <section className="cn-sec" aria-labelledby="fd-title" data-testid="allowed-folders">
      <h3 id="fd-title">Yapay zekânın dosya alabileceği klasörler</h3>
      <p className="help">
        Yapay zekâ, bilgisayarındaki bir dosyayı yalnızca bu klasörlerden girdi olarak alabilir. Kendi
        sürüklediğin dosyalar bu sınırdan etkilenmez.
      </p>
      <h4 className="fd-sub">Her zaman izinli</h4>
      <ul className="fd-list" data-testid="folders-default">
        {data.defaults.map((d) => (
          <li key={d}>
            <code>{d}</code>
          </li>
        ))}
      </ul>
      <h4 className="fd-sub">Eklediklerin</h4>
      {data.folders.length === 0 ? (
        <p className="help" data-testid="folders-empty">
          Henüz klasör eklemedin.
        </p>
      ) : (
        <ul className="fd-list" data-testid="folders-user">
          {data.folders.map((f) => (
            <li key={f}>
              <code>{f}</code>
              <button
                type="button"
                className="btn btn-sm"
                disabled={passive}
                aria-label={`Kaldır: ${f}`}
                onClick={() => void save(data.folders.filter((x) => x !== f))}
              >
                Kaldır
              </button>
            </li>
          ))}
        </ul>
      )}
      <button
        type="button"
        className="btn btn-sm"
        data-testid="folder-add"
        disabled={passive}
        onClick={() => void add()}
      >
        Klasör ekle…
      </button>
      {blocked ? <p className="help">{blocked}</p> : null}
      {error ? (
        <p className="help fd-error" role="alert">
          {error}
        </p>
      ) : null}
    </section>
  )
}

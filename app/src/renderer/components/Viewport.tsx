import { useEffect, useRef, useState } from 'react'
import { isDecisionQuestion } from '../state/decisions'
import { formatNumber } from '../state/format'
import { workTitle } from '../state/labels'
import type { Blocking } from '../state/selectors'
import { type ModelAnnotations, NO_ANNOTATIONS, labelSpecs } from '../viewer/annotations'
import { ModelView, type ModelViewHandle, type ViewName } from '../viewer/ModelView'
import type { PrintView } from '../viewer/printView'
import { Icon, type IconName } from './Icon'
import { AGENT_TEXT } from '../state/agentText'

const VIEW_LABEL: Record<ViewName, string> = {
  home: 'İzometrik',
  front: 'Ön',
  back: 'Arka',
  right: 'Sağ',
  left: 'Sol',
  top: 'Üst',
  bottom: 'Alt'
}

const CUBE: { cls: string; view: ViewName; text: string; key: string }[] = [
  { cls: 'f-on', view: 'front', text: 'Ön', key: '1' },
  { cls: 'f-ar', view: 'back', text: 'Arka', key: '2' },
  { cls: 'f-sa', view: 'right', text: 'Sağ', key: '3' },
  { cls: 'f-so', view: 'left', text: 'Sol', key: '4' },
  { cls: 'f-us', view: 'top', text: 'Üst', key: '5' },
  { cls: 'f-al', view: 'bottom', text: 'Alt', key: '6' }
]
const KEY_VIEW: Record<string, ViewName> = {
  '0': 'home',
  '1': 'front',
  '2': 'back',
  '3': 'right',
  '4': 'left',
  '5': 'top',
  '6': 'bottom'
}

/** One short line for the corner badge: a decision says so; any other question shows its first line, cut. */
function questionBadge(q: { id: string; text: string }): string {
  if (isDecisionQuestion(q.id)) return 'Senin kararın bekleniyor'
  const first = q.text.split(/\r?\n/).find((l) => l.trim() !== '') ?? q.text
  return first.length > 80 ? `${first.slice(0, 77)}…` : first
}

const TOOLS = [
  { id: 'section', icon: 'section', label: 'Kesit', key: 'C' },
  { id: 'dims', icon: 'dim', label: 'Ölçüler', key: 'M' },
  { id: 'overhang', icon: 'overhang', label: 'Sarkma', key: 'O' },
  { id: 'layers', icon: 'layers', label: 'Katmanlar', key: 'L' }
] as const

interface Props {
  glb: ArrayBuffer | null
  glbState: 'none' | 'loading' | 'loaded' | 'error'
  blocking: Blocking | null
  /** Overlay content (input form / new project) shown over an empty viewport. */
  overlay: React.ReactNode
  onError: (message: string) => void
  /** Run id: the camera is framed once per run, a re-run's new model keeps it. */
  frameKey?: string | null
  /** Largest model extent in mm from geometry.json (metres-vs-millimetres decision for the GLB). */
  expectedMax?: number | null
  annotations?: ModelAnnotations
  /** Print-station data for the 3D view (orientation, bed, finding regions); null before a report exists. */
  print?: Omit<PrintView, 'oriented' | 'overhangOnly'> | null
}

export function Viewport({
  glb,
  glbState,
  blocking,
  overlay,
  onError,
  frameKey = null,
  expectedMax = null,
  annotations = NO_ANNOTATIONS,
  print = null
}: Props) {
  const model = useRef<ModelViewHandle>(null)
  const [view, setView] = useState<ViewName>('home')
  const [dims, setDims] = useState(false)
  const [oriented, setOriented] = useState(false)
  const [overhang, setOverhang] = useState(false)
  const hasModel = glb !== null
  const section = useRef<HTMLElement>(null)
  const hasDims = annotations.bbox !== null || annotations.holes.length > 0
  const canDims = hasModel && hasDims

  // Keyboard views only while the viewport itself has focus (single-key shortcuts, WCAG 2.1.4).
  useEffect(() => {
    const el = section.current
    if (!el) return
    const handler = (e: KeyboardEvent): void => {
      if (e.target !== el || e.ctrlKey || e.metaKey || e.altKey) return
      const v = KEY_VIEW[e.key]
      if (v && hasModel) {
        e.preventDefault()
        model.current?.setView(v)
      } else if (e.key.toLowerCase() === 'm' && canDims) {
        e.preventDefault()
        setDims((on) => !on)
      }
    }
    el.addEventListener('keydown', handler)
    return () => el.removeEventListener('keydown', handler)
  }, [hasModel, canDims])

  const hasOverhang =
    print !== null && print.findings.some((f) => ['overhang', 'bridge', 'floating'].includes(f.kind))
  const printView: PrintView | null = print
    ? { ...print, oriented, overhangOnly: overhang && hasOverhang }
    : null
  const specs = labelSpecs(annotations, dims && canDims)
  const sizeText = annotations.bbox
    ? [0, 1, 2]
        .map((i) => formatNumber(annotations.bbox!.max[i]! - annotations.bbox!.min[i]!, { maxFraction: 2 }))
        .join(' × ')
    : null

  const first = blocking?.checks[0]
  const badge: { icon: IconName; text: string; cls: string } | null = blocking
    ? first?.id === 'feedback.rerun'
      ? { icon: 'rerun', text: 'Yeniden çalıştırma gerekiyor', cls: 'st-waiting_user' }
      : blocking.work.length > 0
        ? {
            icon: 'agent',
            text: AGENT_TEXT.waitingFor([workTitle(blocking.work[0]!)]),
            cls: 'st-waiting_agent'
          }
        : blocking.questions.length > 0
          ? { icon: 'waiting', text: questionBadge(blocking.questions[0]!), cls: 'st-waiting_user' }
          : {
              icon: 'failed',
              text: first ? `${first.label} tutmadı` : 'İstasyon durdu',
              cls: 'st-failed'
            }
    : null

  return (
    <section
      className="viewport"
      id="viewport"
      ref={section}
      aria-label="3D görünüm"
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- keyboard-operable region (view shortcuts)
      tabIndex={0}
      data-region="viewport"
      data-testid="viewer"
      data-model-state={glbState}
      data-view={view}
    >
      <ModelView
        ref={model}
        glb={glb}
        frameKey={frameKey}
        expectedMax={expectedMax}
        annotations={annotations}
        print={hasModel ? printView : null}
        showDims={dims && canDims}
        onError={onError}
        onViewChange={setView}
      />
      {hasModel ? (
        <ul className="sr-only" aria-label="Model işaretleri" data-testid="model-labels">
          {sizeText ? <li>Model sınır kutusu: {sizeText} mm</li> : null}
          {specs.map((l) => (
            <li key={l.key}>{l.lines.join(' ')}</li>
          ))}
        </ul>
      ) : null}

      <div className="vp-tools">
        <div className="toolbar" role="toolbar" aria-label="3D görünüm araçları">
          {TOOLS.map((t) => {
            if (t.id === 'dims')
              return (
                <button
                  key={t.id}
                  type="button"
                  className="tool"
                  aria-pressed={dims && canDims}
                  disabled={!canDims}
                  title={canDims ? 'Ölçüleri göster ya da gizle' : 'Ölçü bilgisi henüz yok'}
                  aria-keyshortcuts={t.key}
                  data-tool={t.id}
                  data-testid="tool-dims"
                  onClick={() => setDims((on) => !on)}
                >
                  <Icon name={t.icon} size={16} />
                  <span className="tl">{t.label}</span>
                </button>
              )
            if (t.id === 'overhang')
              return (
                <button
                  key={t.id}
                  type="button"
                  className="tool"
                  aria-pressed={overhang && hasOverhang}
                  disabled={!hasOverhang || !hasModel}
                  title={
                    hasOverhang
                      ? 'Sarkma bölgelerini göster ya da gizle'
                      : 'Sarkma haritası, basılabilirlik raporu bitince çıkar'
                  }
                  aria-keyshortcuts={t.key}
                  data-tool={t.id}
                  data-testid="tool-overhang"
                  onClick={() => setOverhang((on) => !on)}
                >
                  <Icon name={t.icon} size={16} />
                  <span className="tl">{t.label}</span>
                </button>
              )
            if (t.id === 'layers')
              return (
                <button
                  key={t.id}
                  type="button"
                  className="tool"
                  aria-pressed="false"
                  disabled
                  title="Katman önizlemesi yakında"
                  aria-keyshortcuts={t.key}
                  data-tool={t.id}
                  data-testid="tool-layers"
                >
                  <Icon name={t.icon} size={16} />
                  <span className="tl">{t.label}</span>
                  <span className="tool-soon">yakında</span>
                </button>
              )
            return (
              <button
                key={t.id}
                type="button"
                className="tool"
                aria-pressed="false"
                disabled
                title={`${t.label}: sonraki fazda`}
                aria-keyshortcuts={t.key}
                data-tool={t.id}
              >
                <Icon name={t.icon} size={16} />
                <span className="tl">{t.label}</span>
                <span className="sr-only"> (yakında)</span>
              </button>
            )
          })}
        </div>
        {hasModel && print ? (
          <div className="vp-opts" data-testid="print-view-opts">
            <label className="vp-switch">
              <input
                type="checkbox"
                checked={oriented}
                data-testid="oriented-switch"
                onChange={(e) => setOriented(e.target.checked)}
              />
              <span>Baskı yönünde göster</span>
            </label>
            {overhang && hasOverhang ? (
              <ul className="vp-legend" aria-label="Sarkma haritası renkleri" data-testid="overhang-legend">
                <li>
                  <i className="lg lg-bad" aria-hidden="true" />
                  Engel
                </li>
                <li>
                  <i className="lg lg-set" aria-hidden="true" />
                  Ayar gerekli
                </li>
                <li>
                  <i className="lg lg-warn" aria-hidden="true" />
                  Uyarı
                </li>
              </ul>
            ) : null}
            {oriented && print.bedMm ? (
              <span className="help" data-testid="bed-note">
                Tabla {print.bedMm.map((n) => Math.round(n)).join(' × ')} mm; model altında ortalı.
              </span>
            ) : null}
          </div>
        ) : null}
      </div>

      {hasModel ? (
        <>
          <div className="cube-wrap">
            <div className="cube-stage">
              {/* Mouse affordance only; the same six views are reachable by keyboard in the toolbar below. */}
              <div className="cube" aria-hidden="true">
                {CUBE.map((f) => (
                  <button
                    key={f.view}
                    type="button"
                    className={f.cls}
                    tabIndex={-1}
                    onClick={() => model.current?.setView(f.view)}
                  >
                    {f.text}
                  </button>
                ))}
              </div>
            </div>
            <div className="view-keys" role="toolbar" aria-label="Görünüm küpü">
              {CUBE.map((f) => (
                <button
                  key={f.view}
                  type="button"
                  className="btn btn-sm"
                  aria-keyshortcuts={f.key}
                  aria-pressed={view === f.view}
                  onClick={() => model.current?.setView(f.view)}
                >
                  {f.text}
                </button>
              ))}
            </div>
            <button
              type="button"
              className="btn btn-sm"
              aria-keyshortcuts="0"
              onClick={() => model.current?.setView('home')}
              data-testid="home-view"
            >
              Ana görünüm
            </button>
          </div>
          <div className="vp-corner vp-bl">
            <span>Görünüm: {VIEW_LABEL[view]}</span>
            <span aria-hidden="true">·</span>
            <span>mm</span>
          </div>
        </>
      ) : (
        !overlay && (
          <p className="vp-corner vp-bl" data-testid="viewer-empty">
            {glbState === 'loading'
              ? '3B model yükleniyor…'
              : glbState === 'error'
                ? '3B model yüklenemedi.'
                : 'Henüz 3B model yok. Üretim istasyonu bitince burada görünür.'}
          </p>
        )
      )}
      {badge ? (
        <div className="vp-corner vp-br">
          <Icon name={badge.icon} />
          <span className={badge.cls} style={{ fontWeight: 'var(--weight-medium)' }}>
            {badge.text}
          </span>
        </div>
      ) : null}
      {overlay}
    </section>
  )
}

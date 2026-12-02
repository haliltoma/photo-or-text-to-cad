import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import {
  AmbientLight,
  Box3,
  BoxGeometry,
  BufferGeometry,
  DirectionalLight,
  EdgesGeometry,
  Euler,
  Float32BufferAttribute,
  GridHelper,
  Group,
  LineBasicMaterial,
  LineSegments,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  PerspectiveCamera,
  Quaternion,
  Scene,
  Vector3,
  WebGLRenderer
} from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { type ModelAnnotations, NO_ANNOTATIONS, labelSpecs } from './annotations'
import { buildAnnotationScene } from './annotationScene'
import { parseGlb, toCadFrame } from './glbLoader'
import { themeColor } from './themeColor'
import type { PrintView } from './printView'

export type ViewName = 'front' | 'back' | 'right' | 'left' | 'top' | 'bottom' | 'home'

export interface ModelViewHandle {
  setView(view: ViewName): void
}

interface Props {
  /** GLB bytes, or null for the empty state. */
  glb: ArrayBuffer | null
  /** Largest extent of the model in mm when known (geometry.json): decides metres vs millimetres. */
  expectedMax?: number | null
  /**
   * Identifies what is being looked at (the run). The camera is framed once per key; a new GLB under the same key
   * (a re-run) replaces the model and leaves the camera where the user put it.
   */
  frameKey?: string | null
  annotations?: ModelAnnotations
  /** Print-station data: the chosen orientation, bed volume, finding regions (see printView.ts). */
  print?: PrintView | null
  /** The "Ölçüler" tool: bounding-box sizes and hole labels. Failed-hole markers do not depend on it. */
  showDims?: boolean
  /** Called when the model could not be parsed or WebGL is unavailable. */
  onError?: (message: string) => void
  onViewChange?: (view: ViewName) => void
}

/** Direction from the target to the camera for each named view. Z is up (CAD convention). */
const VIEW_DIR: Record<ViewName, [number, number, number]> = {
  front: [0, -1, 0],
  back: [0, 1, 0],
  right: [1, 0, 0],
  left: [-1, 0, 0],
  // Straight up/down would be parallel to the camera's up vector (Z); a tiny Y offset keeps the orbit stable.
  top: [0, -0.001, 1],
  bottom: [0, -0.001, -1],
  home: [1, -1, 0.8]
}

interface Api {
  load(buffer: ArrayBuffer | null, expectedMax: number | null): Promise<void>
  setView(v: ViewName): void
  resetFrame(): void
  annotate(ann: ModelAnnotations, dims: boolean): void
  setPrint(view: PrintView | null): void
}

/**
 * three.js viewport: loads a GLB (millimetres, Z up), orbit controls, annotation overlay. Renders on demand.
 * The model is drawn with the design tokens (--model-face, --model-edge) instead of GLB materials; every colour,
 * the grid included, follows the theme.
 */
export const ModelView = forwardRef<ModelViewHandle, Props>(function ModelView(
  {
    glb,
    expectedMax = null,
    frameKey = null,
    annotations = NO_ANNOTATIONS,
    print = null,
    showDims = false,
    onError,
    onViewChange
  },
  ref
) {
  const host = useRef<HTMLDivElement>(null)
  const labels = useRef<HTMLDivElement>(null)
  const api = useRef<Api | null>(null)
  const [unavailable, setUnavailable] = useState(false)
  const errorCb = useRef(onError)
  errorCb.current = onError
  const viewCb = useRef(onViewChange)
  viewCb.current = onViewChange

  useImperativeHandle(ref, () => ({ setView: (v) => api.current?.setView(v) }), [])

  useEffect(() => {
    const el = host.current
    const labelLayer = labels.current
    if (!el || !labelLayer) return
    let renderer: WebGLRenderer
    try {
      renderer = new WebGLRenderer({ antialias: true, alpha: false, preserveDrawingBuffer: true })
    } catch {
      setUnavailable(true)
      errorCb.current?.('3B görünüm bu makinede kullanılamıyor (WebGL açılamadı).')
      return
    }
    const scene = new Scene()
    const camera = new PerspectiveCamera(35, 1, 0.1, 100_000)
    camera.up.set(0, 0, 1)
    camera.position.set(120, -120, 96)
    const controls = new OrbitControls(camera, renderer.domElement)
    controls.enableDamping = false
    scene.add(new AmbientLight(0xffffff, 0.7))
    const sun = new DirectionalLight(0xffffff, 1.4)
    sun.position.set(0.6, -1, 1.4)
    scene.add(sun)
    const grid = new GridHelper(400, 40)
    grid.rotation.x = Math.PI / 2 // GridHelper lies in XZ; the floor of a Z-up scene is XY
    scene.add(grid)

    const faceMaterial = new MeshStandardMaterial({ roughness: 0.85, metalness: 0.05 })
    const edgeMaterial = new LineBasicMaterial()
    let model: Group | null = null
    /** Carries the model: it is rotated into the print orientation when the user asks for it. */
    let holder: Group | null = null
    /** Finding regions live in the ORIENTED model's frame; this group maps them onto what is on screen. */
    const heat = new Group()
    heat.matrixAutoUpdate = false
    scene.add(heat)
    const bedGroup = new Group()
    scene.add(bedGroup)
    let printView: PrintView | null = null
    let distance = 200
    let framed = false
    const target = new Vector3()
    const edgeGeometries: EdgesGeometry[] = []
    let marks: { group: Group; dispose: () => void } | null = null
    let currentAnn: ModelAnnotations = NO_ANNOTATIONS
    let currentDims = false
    let labelEls: { el: HTMLElement; anchor: Vector3; side: 'center' | 'left' | 'right' }[] = []

    const render = (): void => {
      renderer.render(scene, camera)
      // The overlay follows the camera: project every label anchor onto the canvas, then nudge labels that
      // would sit on top of each other upwards so every one stays readable.
      const w = el.clientWidth
      const h = el.clientHeight
      const p = new Vector3()
      const placed: { l: number; t: number; r: number; b: number }[] = []
      for (const l of labelEls) {
        p.copy(l.anchor).project(camera)
        const visible = p.z > -1 && p.z < 1
        l.el.hidden = !visible
        if (!visible) continue
        const x = ((p.x + 1) / 2) * w
        let y = ((1 - p.y) / 2) * h
        const bw = l.el.offsetWidth
        const bh = l.el.offsetHeight
        const left = l.side === 'left' ? x - bw : l.side === 'right' ? x : x - bw / 2
        for (let tries = 0; tries < 8; tries++) {
          const hit = placed.find((r) => left < r.r && left + bw > r.l && y - bh < r.b && y > r.t)
          if (!hit) break
          y = hit.t - 2
        }
        placed.push({ l: left, t: y - bh, r: left + bw, b: y })
        l.el.style.transform = `translate(${x}px, ${y}px)`
      }
      el.dataset.camera = camera.position
        .toArray()
        .map((n) => Math.round(n * 10) / 10)
        .join(',')
    }

    const rebuildAnnotations = (): void => {
      if (marks) {
        scene.remove(marks.group)
        marks.dispose()
        marks = null
      }
      labelLayer.replaceChildren()
      labelEls = []
      marks = buildAnnotationScene(currentAnn, currentDims, {
        dim: themeColor('--dim-line', '#00687a'),
        hole: themeColor('--accent', '#00687a'),
        expected: themeColor('--status-passed', '#17703a'),
        actual: themeColor('--status-failed', '#b3261e')
      })
      scene.add(marks.group)
      for (const spec of labelSpecs(currentAnn, currentDims)) {
        const box = document.createElement('div')
        box.className = `vp-label vp-label-${spec.tone} vp-label-${spec.side}`
        box.dataset.testid = `label-${spec.key}`
        box.dataset.tone = spec.tone
        for (const line of spec.lines) {
          const row = document.createElement('span')
          row.textContent = line
          box.appendChild(row)
        }
        labelLayer.appendChild(box)
        labelEls.push({ el: box, anchor: new Vector3(...spec.anchor), side: spec.side })
      }
      render()
    }

    const applyTheme = (): void => {
      renderer.setClearColor(themeColor('--surface-viewport', '#cdd4d1'))
      faceMaterial.color = themeColor('--model-face', '#aeb9b4')
      edgeMaterial.color = themeColor('--model-edge', '#33403b')
      const gridColor = themeColor('--grid-line', '#bcc5c1')
      const materials = Array.isArray(grid.material) ? grid.material : [grid.material]
      for (const m of materials) (m as LineBasicMaterial).color = gridColor
      rebuildHeat()
      rebuildBed()
      rebuildAnnotations()
    }
    const resize = (): void => {
      const { clientWidth: w, clientHeight: h } = el
      if (w === 0 || h === 0) return
      renderer.setPixelRatio(window.devicePixelRatio)
      renderer.setSize(w, h, false)
      renderer.domElement.style.width = '100%'
      renderer.domElement.style.height = '100%'
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      render()
    }

    const setView = (view: ViewName): void => {
      const [x, y, z] = VIEW_DIR[view]
      camera.position.copy(target).addScaledVector(new Vector3(x, y, z).normalize(), distance)
      camera.up.set(0, 0, 1)
      controls.target.copy(target)
      controls.update()
      viewCb.current?.(view)
      render()
    }

    // ---- print view: orientation, bed, finding regions -------------------------------------------------
    const DEG = Math.PI / 180
    const disposeGroup = (g: Group): void => {
      for (const child of [...g.children]) {
        g.remove(child)
        if (child instanceof Mesh || child instanceof LineSegments) {
          ;(child.geometry as BufferGeometry).dispose()
          ;(child.material as MeshBasicMaterial | LineBasicMaterial).dispose()
        }
      }
    }
    const SEVERITY_COLOR: Record<string, [string, string]> = {
      blocking: ['--overhang-bad', '#c8453d'],
      needs_setting: ['--status-waiting', '#8a5300'],
      warning: ['--overhang-warn', '#d9a23a'],
      info: ['--accent', '#00687a']
    }
    const OVERHANG_KINDS = new Set(['overhang', 'bridge', 'floating'])

    /** Rotation Rz·Ry·Rx about the model origin, then dropped so the lowest point is Z=0 (the line's own rule). */
    const orientMatrix = (): Matrix4 | null => {
      if (!holder || !printView) return null
      const [rx, ry, rz] = printView.rpyDeg
      const q = new Quaternion().setFromEuler(new Euler(rx * DEG, ry * DEG, rz * DEG, 'ZYX'))
      holder.quaternion.copy(q)
      holder.position.set(0, 0, 0)
      holder.updateMatrixWorld(true)
      const b = new Box3().setFromObject(holder)
      return new Matrix4().compose(new Vector3(0, 0, -b.min.z), q, new Vector3(1, 1, 1))
    }

    const rebuildHeat = (): void => {
      disposeGroup(heat)
      if (!printView) return
      for (const f of printView.findings) {
        if (printView.overhangOnly && !OVERHANG_KINDS.has(f.kind)) continue
        const [token, fallback] = SEVERITY_COLOR[f.severity] ?? SEVERITY_COLOR.info!
        const color = themeColor(token, fallback)
        const focused = printView.focusId === f.id
        const dim = printView.focusId !== null && !focused
        for (const r of f.regions) {
          const size = r.size.map((n) => Math.max(Number(n), 0.6))
          const geo = new BoxGeometry(size[0], size[1], size[2])
          const fill = new Mesh(
            geo,
            new MeshBasicMaterial({
              color,
              transparent: true,
              opacity: focused ? 0.55 : dim ? 0.1 : printView.overhangOnly ? 0.45 : 0.3,
              depthWrite: false
            })
          )
          fill.position.set(Number(r.center[0]), Number(r.center[1]), Number(r.center[2]))
          fill.userData.finding = f.id
          const edges = new LineSegments(new EdgesGeometry(geo), new LineBasicMaterial({ color }))
          edges.position.copy(fill.position)
          heat.add(fill, edges)
        }
      }
    }

    const rebuildBed = (): void => {
      disposeGroup(bedGroup)
      if (!printView || !printView.oriented || !printView.bedMm || !holder) return
      const [bx, by, bz] = printView.bedMm
      const b = new Box3().setFromObject(holder)
      const cx = (b.min.x + b.max.x) / 2
      const cy = (b.min.y + b.max.y) / 2
      const pos: number[] = []
      const step = 10
      for (let x = -bx / 2; x <= bx / 2 + 1e-6; x += step)
        pos.push(cx + x, cy - by / 2, 0, cx + x, cy + by / 2, 0)
      for (let y = -by / 2; y <= by / 2 + 1e-6; y += step)
        pos.push(cx - bx / 2, cy + y, 0, cx + bx / 2, cy + y, 0)
      const gridGeo = new BufferGeometry()
      gridGeo.setAttribute('position', new Float32BufferAttribute(pos, 3))
      const gridMat = new LineBasicMaterial({ color: themeColor('--grid-line', '#bcc5c1') })
      bedGroup.add(new LineSegments(gridGeo, gridMat))
      const boxGeo = new EdgesGeometry(new BoxGeometry(bx, by, bz))
      const volume = new LineSegments(
        boxGeo,
        new LineBasicMaterial({ color: themeColor('--dim-line', '#00687a') })
      )
      volume.position.set(cx, cy, bz / 2)
      bedGroup.add(volume)
    }

    const applyPrint = (): void => {
      if (!holder) {
        disposeGroup(heat)
        disposeGroup(bedGroup)
        return
      }
      const m = orientMatrix()
      const oriented = Boolean(printView?.oriented && m)
      if (m && oriented) {
        holder.quaternion.setFromRotationMatrix(m)
        holder.position.setFromMatrixPosition(m)
      } else {
        holder.quaternion.identity()
        holder.position.set(0, 0, 0)
      }
      holder.updateMatrixWorld(true)
      heat.matrix.copy(m && !oriented ? m.clone().invert() : new Matrix4())
      heat.matrixWorldNeedsUpdate = true
      heat.updateMatrixWorld(true)
      rebuildHeat()
      rebuildBed()
      // The floor grid follows the model's lowest point.
      const b = new Box3().setFromObject(holder)
      grid.position.z = b.min.z
      el.dataset.print = printView ? `${oriented ? 'oriented' : 'model'}:${heat.children.length / 2}` : ''
      el.dataset.focus = printView?.focusId ?? ''
      render()
    }

    /** Turns the camera towards the first region of a finding, keeping its viewing direction. */
    const focusFinding = (id: string | null): void => {
      if (!id || !printView) return
      const f = printView.findings.find((x) => x.id === id)
      const r = f?.regions[0]
      if (!r) return
      const world = new Vector3(Number(r.center[0]), Number(r.center[1]), Number(r.center[2])).applyMatrix4(
        heat.matrixWorld
      )
      const dir = camera.position.clone().sub(controls.target).normalize()
      const dist = Math.max(distance * 0.55, 20)
      controls.target.copy(world)
      camera.position.copy(world).addScaledVector(dir, dist)
      controls.update()
      render()
    }

    const clear = (): void => {
      if (!model) return
      if (holder) scene.remove(holder)
      holder = null
      model = null
      for (const g of edgeGeometries.splice(0)) g.dispose()
    }

    let loadSeq = 0
    const load = async (buffer: ArrayBuffer | null, expected: number | null): Promise<void> => {
      const seq = ++loadSeq
      if (!buffer) {
        clear()
        el.dataset.model = ''
        render()
        return
      }
      try {
        const parsed = toCadFrame((await parseGlb(buffer)).scene, expected)
        if (seq !== loadSeq) return // a newer load started while this one parsed
        clear()
        model = parsed
        model.traverse((obj) => {
          if (obj instanceof Mesh) {
            const geometry = obj.geometry as BufferGeometry
            obj.material = faceMaterial
            const edges = new EdgesGeometry(geometry, 30)
            edgeGeometries.push(edges)
            obj.add(new LineSegments(edges, edgeMaterial))
          }
        })
        holder = new Group()
        holder.add(model)
        scene.add(holder)
        const box = new Box3().setFromObject(model)
        const size = box.getSize(new Vector3())
        box.getCenter(target)
        const radius = Math.max(size.x, size.y, size.z, 1e-3)
        distance = radius * 2.6
        camera.near = radius / 100
        camera.far = radius * 100
        camera.updateProjectionMatrix()
        grid.position.set(target.x, target.y, box.min.z)
        grid.scale.setScalar(Math.max(1, radius / 100))
        el.dataset.model = [box.min, box.max]
          .flatMap((v) => v.toArray())
          .map((n) => Math.round(n * 100) / 100)
          .join(',')
        applyPrint()
        // Frame once. A re-run swaps the model but must not throw the user's camera around.
        if (!framed) {
          framed = true
          setView('home')
        } else render()
      } catch (err) {
        errorCb.current?.(`3B model okunamadı: ${err instanceof Error ? err.message : String(err)}`)
      }
    }

    applyTheme()
    el.appendChild(renderer.domElement)
    renderer.domElement.setAttribute('aria-hidden', 'true')
    controls.addEventListener('change', render)
    const observer = new ResizeObserver(resize)
    observer.observe(el)
    const themeObserver = new MutationObserver(applyTheme)
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    const scheme = window.matchMedia('(prefers-color-scheme: dark)')
    scheme.addEventListener('change', applyTheme)
    resize()
    api.current = {
      load,
      setView,
      resetFrame: () => {
        framed = false
      },
      annotate: (ann, dims) => {
        currentAnn = ann
        currentDims = dims
        rebuildAnnotations()
      },
      setPrint: (view) => {
        const prevFocus = printView?.focusId ?? null
        const wasOriented = printView?.oriented ?? false
        printView = view
        applyPrint()
        // Turning the model onto its print orientation moves it: frame it again.
        if ((view?.oriented ?? false) !== wasOriented && holder) {
          const b = new Box3().setFromObject(holder)
          const size = b.getSize(new Vector3())
          b.getCenter(target)
          const radius = Math.max(size.x, size.y, size.z, 1e-3)
          distance = radius * 2.6
          camera.near = radius / 100
          camera.far = radius * 100
          camera.updateProjectionMatrix()
          setView('home')
        }
        if (view?.focusId && view.focusId !== prevFocus) focusFinding(view.focusId)
      }
    }

    return () => {
      api.current = null
      observer.disconnect()
      themeObserver.disconnect()
      scheme.removeEventListener('change', applyTheme)
      controls.removeEventListener('change', render)
      controls.dispose()
      clear()
      if (marks) {
        scene.remove(marks.group)
        marks.dispose()
      }
      disposeGroup(heat)
      disposeGroup(bedGroup)
      faceMaterial.dispose()
      edgeMaterial.dispose()
      grid.geometry.dispose()
      renderer.dispose()
      renderer.domElement.remove()
    }
  }, [])

  // Declared before the load effect: a new run must reset the framing before its model arrives.
  useEffect(() => {
    api.current?.resetFrame()
  }, [frameKey])

  useEffect(() => {
    void api.current?.load(glb, expectedMax)
  }, [glb, expectedMax])

  // Compared by content: the parent builds a fresh object every render.
  const annotationsRef = useRef(annotations)
  annotationsRef.current = annotations
  const annotationsKey = JSON.stringify(annotations)
  useEffect(() => {
    api.current?.annotate(annotationsRef.current, showDims)
  }, [annotationsKey, showDims])

  // Compared by content too: the parent builds a new object each render.
  const printRef = useRef(print)
  printRef.current = print
  const printKey = JSON.stringify(print)
  useEffect(() => {
    api.current?.setPrint(printRef.current)
  }, [printKey, glb])

  return (
    <div ref={host} className="scene" style={{ position: 'absolute', inset: 0 }} data-testid="viewer-canvas">
      <div ref={labels} className="vp-labels" aria-hidden="true" />
      {unavailable ? (
        <p className="help" style={{ padding: 'var(--space-4)' }}>
          3B görünüm kullanılamıyor.
        </p>
      ) : null}
    </div>
  )
})

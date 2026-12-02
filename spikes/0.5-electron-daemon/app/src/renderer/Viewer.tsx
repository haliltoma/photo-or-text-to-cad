import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

interface Props {
  glb: ArrayBuffer | null
}

const BACKGROUND = 0x1e2430

export function Viewer({ glb }: Props): React.JSX.Element {
  const host = useRef<HTMLDivElement>(null)
  const api = useRef<{ show(buf: ArrayBuffer): void } | null>(null)

  useEffect(() => {
    const el = host.current!
    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true }) // preserve: lets e2e sample pixels
    renderer.setPixelRatio(window.devicePixelRatio)
    el.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    scene.background = new THREE.Color(BACKGROUND)
    scene.add(new THREE.HemisphereLight(0xffffff, 0x445066, 1.6))
    const sun = new THREE.DirectionalLight(0xffffff, 2.2)
    sun.position.set(60, -80, 100)
    scene.add(sun)

    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 5000)
    camera.up.set(0, 0, 1) // CAD is Z-up
    camera.position.set(70, -90, 60)
    const controls = new OrbitControls(camera, renderer.domElement)
    controls.enableDamping = false

    const render = (): void => renderer.render(scene, camera)
    controls.addEventListener('change', render)

    const resize = (): void => {
      const { clientWidth: w, clientHeight: h } = el
      if (w === 0 || h === 0) return
      renderer.setSize(w, h)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      render()
    }
    const observer = new ResizeObserver(resize)
    observer.observe(el)
    resize()

    let model: THREE.Object3D | null = null
    api.current = {
      show(buf) {
        new GLTFLoader().parse(buf, '', (gltf) => {
          if (model) scene.remove(model)
          model = gltf.scene
          model.traverse((o) => {
            if (o instanceof THREE.Mesh) o.material = new THREE.MeshStandardMaterial({ color: 0xc9d4e6, roughness: 0.5, metalness: 0.2, flatShading: true })
          })
          scene.add(model)
          const box = new THREE.Box3().setFromObject(model)
          const center = box.getCenter(new THREE.Vector3())
          const radius = box.getSize(new THREE.Vector3()).length() / 2
          controls.target.copy(center)
          camera.position.copy(center).add(new THREE.Vector3(1, -1.3, 0.9).normalize().multiplyScalar(radius * 2.6))
          controls.update()
          render()
          el.dataset.modelLoaded = 'true'
        }, (err) => console.error('GLB parse failed', err))
      }
    }

    return () => {
      api.current = null
      observer.disconnect()
      controls.dispose()
      renderer.dispose()
      renderer.domElement.remove()
    }
  }, [])

  useEffect(() => {
    if (glb) api.current?.show(glb)
  }, [glb])

  return <div className="viewer" ref={host} data-testid="viewer" />
}

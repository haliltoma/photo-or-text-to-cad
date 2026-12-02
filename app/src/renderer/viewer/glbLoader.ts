import { Box3, Group, LoadingManager, Vector3 } from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'

/** 1x1 transparent PNG: what a refused external image resolves to, so the model still loads. */
const BLANK_PIXEL =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='

/** Only data held inside the file (data: URIs, blob: URLs the loader made itself) may be loaded. */
export const isEmbeddedUrl = (url: string): boolean => /^(data|blob):/i.test(url)

export interface ParsedGlb {
  scene: Group
  /** External URLs the file referenced and the loader refused to fetch. */
  blockedUrls: string[]
}

/**
 * Parses a GLB without ever fetching anything from outside the file. A GLB may point its textures
 * or buffers at any URL (`"uri": "https://..."`); GLTFLoader would request it, which would make a
 * tracking or SSRF-style request for a hostile model. Every URL the loader resolves goes through the
 * manager's modifier, which lets embedded data through and turns everything else into a blank pixel.
 * (The page CSP already refuses such requests; this keeps them from being attempted at all.)
 */
export async function parseGlb(buffer: ArrayBuffer): Promise<ParsedGlb> {
  const blockedUrls: string[] = []
  const manager = new LoadingManager()
  manager.setURLModifier((url) => {
    if (isEmbeddedUrl(url)) return url
    blockedUrls.push(url)
    return BLANK_PIXEL
  })
  const gltf = await new GLTFLoader(manager).parseAsync(buffer, '')
  return { scene: gltf.scene, blockedUrls }
}

const HALF_SQRT = Math.SQRT1_2

/**
 * True when a top-level node carries the exporter's "Z-up CAD -> Y-up glTF" rotation (-90 degrees about X).
 * build123d writes exactly that on its root node, and in metres.
 */
function hasYUpRotation(scene: Group): boolean {
  return scene.children.some((n) => {
    const q = n.quaternion
    return (
      Math.abs(q.x + HALF_SQRT) < 1e-3 &&
      Math.abs(q.y) < 1e-3 &&
      Math.abs(q.z) < 1e-3 &&
      Math.abs(q.w - HALF_SQRT) < 1e-3
    )
  })
}

/** Unit factor to millimetres: 1 or 1000 (glTF is metres by definition; a mesh exporter may write mm anyway). */
export function unitScale(maxExtent: number, expectedMax: number | null): number {
  if (expectedMax !== null && expectedMax > 0 && maxExtent > 0) {
    return Math.abs(Math.log(maxExtent * 1000) - Math.log(expectedMax)) <
      Math.abs(Math.log(maxExtent) - Math.log(expectedMax))
      ? 1000
      : 1
  }
  return maxExtent > 0 && maxExtent < 1 ? 1000 : 1
}

/**
 * Brings a parsed GLB into the app's frame: millimetres, Z up, the same coordinates `geometry.json` and
 * `brief.json` use. The real GLBs are metres with a -90 degree X rotation on the root node (Y-up glTF);
 * the rotation is undone, not guessed. `expectedMax` (largest extent in mm, from geometry.json) decides
 * between metres and millimetres when known.
 */
export function toCadFrame(scene: Group, expectedMax: number | null = null): Group {
  const frame = new Group()
  frame.add(scene)
  if (hasYUpRotation(scene)) frame.rotation.x = Math.PI / 2
  frame.updateMatrixWorld(true)
  const size = new Box3().setFromObject(frame).getSize(new Vector3())
  frame.scale.setScalar(unitScale(Math.max(size.x, size.y, size.z), expectedMax))
  frame.updateMatrixWorld(true)
  return frame
}

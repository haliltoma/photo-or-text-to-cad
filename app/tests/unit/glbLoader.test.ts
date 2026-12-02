// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
// @ts-expect-error plain .mjs without types
import { makeBoxGlb } from '../mock-daemon/glb.mjs'
import { isEmbeddedUrl, parseGlb } from '../../src/renderer/viewer/glbLoader'

const EXTERNAL = 'https://evil.example/tracker/tex.png'
/** A copy made in the test's own realm (jsdom's ArrayBuffer differs from Node's Buffer pool). */
const asBuffer = (b: Buffer): ArrayBuffer => new Uint8Array(b).buffer as ArrayBuffer

/** Records every URL a loader could reach the network with: fetch, XHR, <img src>, createImageBitmap. */
function watchNetwork() {
  const urls: string[] = []
  const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    urls.push(String(input instanceof Request ? input.url : input))
    return new Response(new Uint8Array(), { status: 404 })
  })
  const xhrSpy = vi.spyOn(XMLHttpRequest.prototype, 'open').mockImplementation((_m, url) => {
    urls.push(String(url))
  })
  const desc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src')!
  Object.defineProperty(HTMLImageElement.prototype, 'src', {
    configurable: true,
    get: desc.get,
    set(this: HTMLImageElement, v: string) {
      urls.push(String(v))
      // jsdom decodes no images: a data:/blob: source "loads" at once, anything else would hit the network.
      if (/^(data|blob):/i.test(String(v))) setTimeout(() => this.dispatchEvent(new Event('load')), 0)
    }
  })
  return {
    urls,
    restore() {
      fetchSpy.mockRestore()
      xhrSpy.mockRestore()
      Object.defineProperty(HTMLImageElement.prototype, 'src', desc)
    }
  }
}

let watch: ReturnType<typeof watchNetwork> | null = null
afterEach(() => {
  watch?.restore()
  watch = null
  vi.unstubAllGlobals()
})

const external = (urls: string[]): string[] => urls.filter((u) => !/^(data|blob):/i.test(u))

describe('GLB loader never fetches from outside the file', () => {
  it('control: the stock GLTFLoader DOES request an external texture URI (so the test below can fail)', async () => {
    watch = watchNetwork()
    const glb = asBuffer(makeBoxGlb([10, 10, 2], { textureUri: EXTERNAL }))
    const loader = new GLTFLoader()
    await Promise.race([loader.parseAsync(glb, ''), new Promise((r) => setTimeout(r, 300))])
    expect(external(watch.urls)).toContain(EXTERNAL)
  })

  it('parseGlb loads the model and makes no request for an external texture (image element path)', async () => {
    watch = watchNetwork()
    const { scene, blockedUrls } = await parseGlb(asBuffer(makeBoxGlb([10, 10, 2], { textureUri: EXTERNAL })))
    await new Promise((r) => setTimeout(r, 50))
    expect(scene.children.length).toBeGreaterThan(0)
    expect(external(watch.urls)).toEqual([])
    expect(blockedUrls).toContain(EXTERNAL)
  })

  it('same with createImageBitmap available (ImageBitmapLoader path uses fetch)', async () => {
    watch = watchNetwork()
    vi.stubGlobal(
      'createImageBitmap',
      vi.fn(async () => ({ width: 1, height: 1, close() {} }))
    )
    const { scene, blockedUrls } = await parseGlb(asBuffer(makeBoxGlb([10, 10, 2], { textureUri: EXTERNAL })))
    await new Promise((r) => setTimeout(r, 50))
    expect(scene.children.length).toBeGreaterThan(0)
    expect(external(watch.urls)).toEqual([])
    expect(blockedUrls).toContain(EXTERNAL)
  })

  it('relative, file: and protocol-relative URIs are refused too; a plain model has nothing blocked', async () => {
    watch = watchNetwork()
    for (const uri of ['tex.png', 'file:///etc/passwd', '//evil.example/a.png', 'app://cadai/index.html']) {
      const { blockedUrls } = await parseGlb(asBuffer(makeBoxGlb([10, 10, 2], { textureUri: uri })))
      expect(blockedUrls.length).toBeGreaterThan(0)
    }
    await new Promise((r) => setTimeout(r, 50))
    expect(external(watch.urls)).toEqual([])
    expect((await parseGlb(asBuffer(makeBoxGlb()))).blockedUrls).toEqual([])
  })

  it('only data: and blob: URLs count as embedded', () => {
    expect(isEmbeddedUrl('data:image/png;base64,AAAA')).toBe(true)
    expect(isEmbeddedUrl('blob:app://cadai/1234')).toBe(true)
    for (const u of ['http://x/', 'https://x/', 'file:///x', '//x/y', 'x.png', 'app://cadai/a', ' data:x']) {
      expect(isEmbeddedUrl(u)).toBe(false)
    }
  })
})

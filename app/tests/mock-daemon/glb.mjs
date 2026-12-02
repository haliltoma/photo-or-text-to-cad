// Minimal valid GLB (glTF 2.0 binary): one axis-aligned box. Z is up in the app, so the box is a flat plate.

/**
 * @param {[number, number, number]} size  full extents in model units (mm)
 * @param {{ textureUri?: string }} [options]  `textureUri`: the base colour texture points at this (external) URI
 */
export function makeBoxGlb(size = [60, 40, 4], options = {}) {
  const [sx, sy, sz] = size.map((v) => v / 2)
  const positions = new Float32Array([
    -sx,
    -sy,
    -sz,
    sx,
    -sy,
    -sz,
    sx,
    sy,
    -sz,
    -sx,
    sy,
    -sz,
    -sx,
    -sy,
    sz,
    sx,
    -sy,
    sz,
    sx,
    sy,
    sz,
    -sx,
    sy,
    sz
  ])
  const indices = new Uint16Array([
    0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 1, 2, 6, 1, 6, 5, 2, 3, 7, 2, 7, 6, 3, 0, 4, 3, 4, 7
  ])
  const posBytes = Buffer.from(positions.buffer)
  const idxBytes = Buffer.from(indices.buffer)
  const pad = (b, fill) => Buffer.concat([b, Buffer.alloc((4 - (b.length % 4)) % 4, fill)])
  const uvBytes = Buffer.from(new Float32Array(16).buffer)
  const bin = pad(Buffer.concat([posBytes, idxBytes, ...(options.textureUri ? [uvBytes] : [])]), 0)
  const json = {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [
      {
        primitives: [
          {
            attributes: { POSITION: 0, ...(options.textureUri ? { TEXCOORD_0: 2 } : {}) },
            indices: 1,
            ...(options.textureUri ? { material: 0 } : {})
          }
        ]
      }
    ],
    ...(options.textureUri
      ? {
          materials: [{ pbrMetallicRoughness: { baseColorTexture: { index: 0 } } }],
          textures: [{ source: 0 }],
          images: [{ uri: options.textureUri }]
        }
      : {}),
    accessors: [
      { bufferView: 0, componentType: 5126, count: 8, type: 'VEC3', min: [-sx, -sy, -sz], max: [sx, sy, sz] },
      { bufferView: 1, componentType: 5123, count: indices.length, type: 'SCALAR' },
      ...(options.textureUri ? [{ bufferView: 2, componentType: 5126, count: 8, type: 'VEC2' }] : [])
    ],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: posBytes.length, target: 34962 },
      { buffer: 0, byteOffset: posBytes.length, byteLength: idxBytes.length, target: 34963 },
      ...(options.textureUri
        ? [
            {
              buffer: 0,
              byteOffset: posBytes.length + idxBytes.length,
              byteLength: uvBytes.length,
              target: 34962
            }
          ]
        : [])
    ],
    buffers: [{ byteLength: bin.length }]
  }
  const jsonChunk = pad(Buffer.from(JSON.stringify(json)), 0x20)
  const header = Buffer.alloc(12)
  header.write('glTF', 0, 'ascii')
  header.writeUInt32LE(2, 4)
  header.writeUInt32LE(12 + 8 + jsonChunk.length + 8 + bin.length, 8)
  const chunkHeader = (len, type) => {
    const h = Buffer.alloc(8)
    h.writeUInt32LE(len, 0)
    h.write(type, 4, 'ascii')
    return h
  }
  return Buffer.concat([
    header,
    chunkHeader(jsonChunk.length, 'JSON'),
    jsonChunk,
    chunkHeader(bin.length, 'BIN\0'),
    bin
  ])
}

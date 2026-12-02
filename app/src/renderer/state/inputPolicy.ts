/**
 * Files the daemon accepts as inputs (core/API.md, "Input files from the AI"). The daemon is the
 * authority and refuses anything else with a message and a hint; this list only tells the user up front
 * (and sorts a dropped file into the `image` or `file` input kind).
 */
export const IMAGE_EXTENSIONS = ['png', 'jpg', 'jpeg', 'webp', 'heic', 'gif', 'bmp', 'tif', 'tiff'] as const
export const FILE_EXTENSIONS = [
  'stl',
  'step',
  'stp',
  '3mf',
  'obj',
  'ply',
  'glb',
  'dxf',
  'svg',
  'pdf',
  'txt',
  'md',
  'json',
  'csv'
] as const
export const MAX_INPUT_MIB = 200

const IMAGE = new Set<string>(IMAGE_EXTENSIONS)

export function extensionOf(name: string): string {
  const dot = name.lastIndexOf('.')
  return dot < 0 ? '' : name.slice(dot + 1).toLowerCase()
}

export const isImageName = (name: string): boolean => IMAGE.has(extensionOf(name))

const upper = (list: readonly string[]): string => list.map((e) => e.toUpperCase()).join(', ')

/** "Fotoğraf: PNG, … · Dosya: STL, … · En çok 200 MiB" */
export const ACCEPTED_TEXT = `Fotoğraf: ${upper(IMAGE_EXTENSIONS)} · Dosya: ${upper(FILE_EXTENSIONS)} · Dosya başına en çok ${MAX_INPUT_MIB} MiB`

/** `accept` attribute of the file picker. */
export const PICKER_ACCEPT = [...IMAGE_EXTENSIONS, ...FILE_EXTENSIONS].map((e) => `.${e}`).join(',')

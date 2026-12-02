import { realpathSync, statSync } from 'node:fs'
import { join, normalize, sep } from 'node:path'

/**
 * Maps the path of an `app://cadai/...` request onto a file inside the renderer bundle, or null.
 * Refuses everything that could leave `root`: `..` (also percent-encoded, doubly encoded stays
 * literal and harmless), NUL bytes, backslashes, absolute paths (`join` re-roots them, so `/etc/passwd` is looked up inside the bundle),
 * directories, and symbolic links whose target is outside the bundle.
 */
export function resolveAppFile(root: string, pathname: string): string | null {
  let decoded: string
  try {
    decoded = decodeURIComponent(pathname)
  } catch {
    return null // malformed %-escape
  }
  if (decoded.includes('\0') || decoded.includes('\\')) return null
  const target = normalize(join(root, decoded))
  if (!target.startsWith(root + sep)) return null
  try {
    const real = realpathSync(target) // follows symbolic links
    const realRoot = realpathSync(root)
    if (!real.startsWith(realRoot + sep)) return null
    return statSync(real).isFile() ? real : null
  } catch {
    return null // does not exist
  }
}

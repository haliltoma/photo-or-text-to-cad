import { AI_LIMITS } from '../../shared/aiSession'

/** Splits terminal input into pieces the main process accepts in one call (never inside a surrogate pair). */
export function chunkForWrite(data: string, max: number = AI_LIMITS.writeChars): string[] {
  const out: string[] = []
  let start = 0
  while (start < data.length) {
    let end = Math.min(start + max, data.length)
    const last = data.charCodeAt(end - 1)
    if (end < data.length && last >= 0xd800 && last <= 0xdbff) end -= 1 // a high surrogate: keep the pair whole
    out.push(data.slice(start, end))
    start = end
  }
  return out
}

/** Sends the pieces one after the other, in order; stops at the first one the main process refuses. */
export async function writeInChunks(
  write: (data: string) => Promise<boolean>,
  data: string
): Promise<boolean> {
  for (const piece of chunkForWrite(data)) {
    if (!(await write(piece))) return false
  }
  return true
}

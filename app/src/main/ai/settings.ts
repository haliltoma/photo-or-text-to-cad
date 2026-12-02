import { mkdir, readFile, rename, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'
import { type AiSettings, type AiTiming, DEFAULT_AI_SETTINGS, DEFAULT_TIMING } from '../../shared/aiNudge'

/** Reads the two switches; a missing, unreadable or odd file gives the defaults (both on), field by field. */
export async function loadAiSettings(file: string): Promise<AiSettings> {
  try {
    const raw = JSON.parse(await readFile(file, 'utf8')) as Record<string, unknown>
    return {
      autoResume: typeof raw.autoResume === 'boolean' ? raw.autoResume : DEFAULT_AI_SETTINGS.autoResume,
      lean: typeof raw.lean === 'boolean' ? raw.lean : DEFAULT_AI_SETTINGS.lean
    }
  } catch {
    return { ...DEFAULT_AI_SETTINGS }
  }
}

export async function saveAiSettings(file: string, settings: AiSettings): Promise<void> {
  await mkdir(dirname(file), { recursive: true })
  const tmp = `${file}.tmp`
  await writeFile(tmp, `${JSON.stringify(settings, null, 2)}\n`, 'utf8')
  await rename(tmp, file)
}

const positive = (v: string | undefined, min: number, max: number): number | null => {
  if (v === undefined || !/^\d+$/.test(v.trim())) return null
  const n = Number(v)
  return n >= min && n <= max ? n : null
}

/**
 * Timing of the idle check and the repeated nudges. The defaults are the product's; the environment can shorten
 * them (tests) with `CADAI_AI_IDLE_MS`, `CADAI_AI_TYPING_MS`, `CADAI_AI_NUDGE_GAPS_MS` (comma list) and `CADAI_AI_STALE_MS`.
 */
export function timingFromEnv(env: Record<string, string | undefined>): AiTiming {
  const gaps = (env.CADAI_AI_NUDGE_GAPS_MS ?? '')
    .split(',')
    .map((x) => positive(x, 50, 3_600_000))
    .filter((n): n is number => n !== null)
  return {
    idleMs: positive(env.CADAI_AI_IDLE_MS, 50, 600_000) ?? DEFAULT_TIMING.idleMs,
    typingMs: positive(env.CADAI_AI_TYPING_MS, 50, 600_000) ?? DEFAULT_TIMING.typingMs,
    gapsMs: gaps.length > 0 ? gaps : [...DEFAULT_TIMING.gapsMs],
    staleMs: positive(env.CADAI_AI_STALE_MS, 100, 3_600_000) ?? DEFAULT_TIMING.staleMs
  }
}

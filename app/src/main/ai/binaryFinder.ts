import { execFile } from 'node:child_process'
import { accessSync, constants, statSync } from 'node:fs'
import { homedir } from 'node:os'
import { delimiter, isAbsolute, join } from 'node:path'

export interface FinderDeps {
  env: NodeJS.ProcessEnv
  platform: NodeJS.Platform
  home: string
  /** Is this path an executable regular file? */
  isExecutable: (path: string) => boolean
  /** Asks the user's login shell where a program is (`command -v`); null when it cannot. */
  loginShellLookup: (shell: string, name: string) => Promise<string | null>
}

export function isExecutableFile(path: string): boolean {
  try {
    if (!statSync(path).isFile()) return false
    accessSync(path, process.platform === 'win32' ? constants.F_OK : constants.X_OK)
    return true
  } catch {
    return false
  }
}

/**
 * A program started from the Dock/Finder gets a minimal PATH and no shell profile: the user's own shell
 * knows more. A short time limit keeps a slow profile from hanging the app; the answer is only used when
 * it is an absolute path (a profile may print noise).
 */
export function loginShellLookup(shell: string, name: string): Promise<string | null> {
  return new Promise((resolve) => {
    if (!/^[A-Za-z0-9._+-]+$/.test(name)) return resolve(null)
    execFile(
      shell,
      ['-ilc', `command -v ${name}`],
      { timeout: 4000, windowsHide: true, maxBuffer: 64 * 1024, env: { ...process.env, TERM: 'dumb' } },
      (err, stdout) => {
        if (err) return resolve(null)
        const lines = String(stdout)
          .split('\n')
          .map((l) => l.trim())
        resolve(lines.reverse().find((l) => isAbsolute(l)) ?? null)
      }
    )
  })
}

export function defaultFinderDeps(env: NodeJS.ProcessEnv = process.env): FinderDeps {
  return {
    env,
    platform: process.platform,
    home: homedir(),
    isExecutable: isExecutableFile,
    loginShellLookup
  }
}

/** Expands `~` and `%VAR%` in a known-install-place entry. */
export function expandDir(dir: string, deps: Pick<FinderDeps, 'env' | 'home'>): string {
  const withHome = dir.startsWith('~') ? join(deps.home, dir.slice(1)) : dir
  return withHome.replace(/%([A-Za-z_]+)%/g, (_m, v: string) => deps.env[v] ?? '')
}

export interface FindRequest {
  /** Program name without extension, e.g. the client's binary. */
  names: readonly string[]
  /** Well-known install directories to try last. */
  knownDirs: readonly string[]
  /** A path the user chose in settings; tried first. */
  preferred?: string | null
}

/**
 * Order: user-chosen path, PATH, the login shell's answer, the well-known install places. Returns an
 * absolute path to an executable file, or null.
 */
export async function findBinary(req: FindRequest, deps: FinderDeps): Promise<string | null> {
  const { env, platform } = deps
  const exts = platform === 'win32' ? ['', '.exe', '.cmd'] : ['']
  const tryDir = (dir: string): string | null => {
    for (const name of req.names) {
      for (const ext of exts) {
        const candidate = join(dir, name + ext)
        if (deps.isExecutable(candidate)) return candidate
      }
    }
    return null
  }

  if (req.preferred && isAbsolute(req.preferred) && deps.isExecutable(req.preferred)) return req.preferred

  const pathVar = env.PATH ?? env.Path ?? ''
  for (const dir of pathVar.split(delimiter)) {
    if (dir === '' || !isAbsolute(dir)) continue
    const found = tryDir(dir)
    if (found) return found
  }

  if (platform !== 'win32') {
    const shell =
      env.SHELL && isAbsolute(env.SHELL) ? env.SHELL : platform === 'darwin' ? '/bin/zsh' : '/bin/sh'
    for (const name of req.names) {
      const answer = await deps.loginShellLookup(shell, name)
      if (answer && deps.isExecutable(answer)) return answer
    }
  }

  for (const dir of req.knownDirs) {
    const expanded = expandDir(dir, deps)
    if (expanded === '' || !isAbsolute(expanded)) continue
    const found = tryDir(expanded)
    if (found) return found
  }
  return null
}

/** PATH for the child: the user's own, then the directories the found programs live in and the known ones. */
export function childPath(
  base: string | undefined,
  extraDirs: readonly string[],
  knownDirs: readonly string[],
  deps: Pick<FinderDeps, 'env' | 'home'>
): string {
  const parts = (base ?? '').split(delimiter).filter((p) => p !== '')
  for (const dir of [...extraDirs, ...knownDirs.map((d) => expandDir(d, deps))]) {
    if (dir !== '' && isAbsolute(dir) && !parts.includes(dir)) parts.push(dir)
  }
  return parts.join(delimiter)
}

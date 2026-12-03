import { execFile } from 'node:child_process'
import { stat } from 'node:fs/promises'
import { isAbsolute } from 'node:path'
import {
  CUSTOM_CLIENT_NAME,
  EMBEDDED_CLIENT,
  type EmbeddedId,
  EMBEDDED_IDS,
  type McpLaunch
} from '../../shared/aiClients'
import {
  AI_LIMITS,
  type AiClientStatus,
  type AiSaveCommandResult,
  type AiStartResult,
  type AiStatus,
  cleanInitialPrompt
} from '../../shared/aiSession'
import {
  type AiActivity,
  type AiNudgeResult,
  type AiResume,
  type AiSettings,
  type AiTiming,
  DEFAULT_TIMING,
  buildNudgeMessage,
  composeFirstMessage,
  parseNudgeRequest,
  parseResume,
  parseSettingsPatch
} from '../../shared/aiNudge'
import { type FinderDeps, childPath, findBinary } from './binaryFinder'
import { type ScreenReading, classifyActivity } from './idle'
import { loadAiSettings, saveAiSettings } from './settings'
import { fillPlaceholders, loadCustomCommand, parseCommandLine, saveCustomCommand } from './customCommand'
import { type ProgramCapabilities, buildClientArgs, parseHelpFlags, parseVersion } from './launchArgs'
import { aiPaths, defaultWorkspace, writeMcpConfig } from './mcpConfig'
import type { AiSessionManager, LaunchSpec } from './sessionManager'

export interface ServiceDeps {
  env: NodeJS.ProcessEnv
  dataDir: string
  finder: FinderDeps
  manager: AiSessionManager
  /** Same resolution as the "Yapay zekâ bağlantıları" screen. */
  mcpLaunch: () => McpLaunch
  /** Runs a program with arguments and returns its output (for `--version` / `--help`). */
  run?: (file: string, args: string[], env: NodeJS.ProcessEnv) => Promise<string>
  /** Native confirmation of a custom command; true = the user agreed. */
  confirmCustom: (commandLine: string) => Promise<boolean>
  /** Idle-check and nudge timing (default: the product's numbers). */
  timing?: AiTiming
  /** Clock for the confirmation rate limit (ms). */
  now?: () => number
}

/** Two nudges closer than this are one too many, whatever the renderer asks (the renderer is not trusted to count). */
const MIN_NUDGE_GAP_MS = 2000

export function runProgram(file: string, args: string[], env: NodeJS.ProcessEnv): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(
      file,
      args,
      { timeout: 8000, maxBuffer: 1024 * 1024, windowsHide: true, env },
      (err, stdout, stderr) => (err ? reject(err) : resolve(String(stdout) + String(stderr)))
    )
  })
}

/** The environment of the session: the user's own (login, model routing) plus what a terminal needs. */
export function sessionEnv(
  base: NodeJS.ProcessEnv,
  pathValue: string,
  extra: Record<string, string> = {}
): Record<string, string> {
  const { exact, prefixes } = EMBEDDED_CLIENT.nestedSessionEnv
  const out: Record<string, string> = {}
  for (const [key, value] of Object.entries(base)) {
    if (value === undefined) continue
    if (key === 'ELECTRON_RUN_AS_NODE' || key === 'ELECTRON_RENDERER_URL') continue
    if ((exact as readonly string[]).includes(key) || prefixes.some((p) => key.startsWith(p))) continue
    out[key] = value
  }
  out.PATH = pathValue
  out.TERM = 'xterm-256color'
  out.COLORTERM = 'truecolor'
  return { ...out, ...extra }
}

/** Finds the programs, prepares the MCP configuration and builds the launch of an AI session. */
export class AiService {
  private readonly capCache = new Map<string, ProgramCapabilities>()
  private readonly run: NonNullable<ServiceDeps['run']>
  private readonly paths: ReturnType<typeof aiPaths>
  private customDialogOpen = false
  private lastConfirmAt: number | null = null
  private settings: AiSettings | null = null
  private readonly timing: AiTiming

  constructor(private readonly deps: ServiceDeps) {
    this.run = deps.run ?? runProgram
    this.paths = aiPaths(deps.dataDir, defaultWorkspace(deps.env, deps.finder.platform, deps.finder.home))
    this.timing = deps.timing ?? DEFAULT_TIMING
  }

  async getSettings(): Promise<AiSettings> {
    this.settings ??= await loadAiSettings(this.paths.settings)
    return { ...this.settings }
  }

  /** Only known boolean fields; returns the settings now in force (the old ones when the patch is refused). */
  async setSettings(patch: unknown): Promise<AiSettings> {
    const current = await this.getSettings()
    const parsed = parseSettingsPatch(patch)
    if (!parsed) return current
    const next = { ...current, ...parsed }
    this.settings = next
    try {
      await saveAiSettings(this.paths.settings, next)
    } catch {
      /* kept for this run of the app only */
    }
    return { ...next }
  }

  /** What the live session is doing, for the "Yapay zekâ bekleniyor" screen and the nudge decision. */
  async activity(): Promise<AiActivity> {
    const settings = await this.getSettings()
    const facts = this.deps.manager.facts()
    if (!facts) {
      return {
        running: false,
        sessionId: null,
        state: 'none',
        quietMs: null,
        typedMsAgo: null,
        ageMs: null,
        nudges: 0,
        dialog: null,
        autoMode: false,
        settings,
        timing: this.timing
      }
    }
    const snap = await this.deps.manager.screen()
    const now = this.deps.manager.now()
    const quietMs = Math.max(0, now - facts.lastOutputAt)
    const typedMsAgo = facts.lastInputAt === null ? null : Math.max(0, now - facts.lastInputAt)
    const state = classifyActivity({
      quietMs,
      typedMsAgo,
      lines: snap?.lines ?? [],
      idleMs: this.timing.idleMs,
      typingMs: this.timing.typingMs
    })
    return {
      running: true,
      sessionId: facts.id,
      state,
      quietMs,
      typedMsAgo,
      ageMs: Math.max(0, now - facts.startedAt),
      nudges: facts.nudges,
      dialog: state === 'dialog' ? (snap?.reading.dialog ?? 'question') : null,
      autoMode: this.deps.manager.facts()?.autoMode ?? false,
      settings,
      timing: this.timing
    }
  }

  /**
   * Types the fixed "your turn" line for a run into the live session. The renderer names the run and says whether
   * the user pressed the button; the text is built here. An automatic nudge needs the setting on, an idle program
   * and a user who is not typing; a manual one only needs a live session.
   */
  async nudge(request: unknown): Promise<AiNudgeResult> {
    const req = parseNudgeRequest(request)
    if (!req) return { ok: false, code: 'invalid' }
    const settings = await this.getSettings()
    if (!req.manual && !settings.autoResume) return { ok: false, code: 'disabled' }
    const facts = this.deps.manager.facts()
    if (!facts) return { ok: false, code: 'no_session' }
    const now = this.deps.manager.now()
    if (facts.lastNudgeAt !== null && now - facts.lastNudgeAt < MIN_NUDGE_GAP_MS) {
      return { ok: false, code: 'too_soon' }
    }
    if (!req.manual) {
      const state = (await this.activity()).state
      if (state === 'typing') return { ok: false, code: 'typing' }
      if (state === 'dialog') return { ok: false, code: 'dialog' }
      if (state !== 'idle') return { ok: false, code: 'busy' }
    }
    // The screen is read again right before the text is typed and right before Enter (see `sendLine`). An
    // automatic nudge needs a quiet input box; "Devam ettir" also goes through while the program works (the
    // line is queued by it), but never into a question and never without a visible input box.
    const allow = (reading: ScreenReading): boolean =>
      reading.kind === 'ready' || (req.manual && reading.kind === 'working')
    const result = await this.deps.manager.sendLine(buildNudgeMessage(req.runId), allow)
    if (result.ok) return { ok: true }
    if (result.reading?.kind === 'dialog') return { ok: false, code: 'dialog' }
    switch (result.reason) {
      case 'no_session':
        return { ok: false, code: 'no_session' }
      case 'typed':
        return { ok: false, code: 'typing' }
      case 'refused':
      case 'busy':
        return { ok: false, code: 'busy' }
      default:
        return { ok: false, code: 'failed' }
    }
  }

  private get knownDirs(): readonly string[] {
    return this.deps.finder.platform === 'win32'
      ? EMBEDDED_CLIENT.knownDirs.win32
      : EMBEDDED_CLIENT.knownDirs.posix
  }

  private async locateEmbedded(): Promise<string | null> {
    // A path the user (or a test) chose with CADAI_AI_BIN is authoritative: there is no silent fallback to
    // another program that happens to be installed.
    const chosen = this.deps.env.CADAI_AI_BIN
    if (chosen) return isAbsolute(chosen) && this.deps.finder.isExecutable(chosen) ? chosen : null
    const names =
      this.deps.finder.platform === 'win32'
        ? [EMBEDDED_CLIENT.binary, EMBEDDED_CLIENT.winBinary.replace(/\.exe$/, '')]
        : [EMBEDDED_CLIENT.binary]
    return findBinary({ names, knownDirs: this.knownDirs }, this.deps.finder)
  }

  private async capabilities(file: string): Promise<ProgramCapabilities> {
    let key = file
    try {
      key = `${file}:${(await stat(file)).mtimeMs}`
    } catch {
      /* use the path alone */
    }
    const hit = this.capCache.get(key)
    if (hit) return hit
    const env = this.deps.env
    const [version, help] = await Promise.allSettled([
      this.run(file, ['--version'], env),
      this.run(file, ['--help'], env)
    ])
    const caps: ProgramCapabilities = {
      version: version.status === 'fulfilled' ? parseVersion(version.value) : null,
      flags: help.status === 'fulfilled' ? parseHelpFlags(help.value) : new Set()
    }
    this.capCache.set(key, caps)
    return caps
  }

  /** "Yalın kip" (default on). `CADAI_AI_STRICT_MCP=0` is an old way to turn it off and still works. */
  private async lean(): Promise<boolean> {
    if (this.deps.env.CADAI_AI_STRICT_MCP === '0') return false
    return (await this.getSettings()).lean
  }

  async status(): Promise<AiStatus> {
    const embedded: AiClientStatus = {
      id: EMBEDDED_CLIENT.id,
      name: EMBEDDED_CLIENT.name,
      available: false,
      detail: null,
      path: null,
      warnings: [],
      installSourceId: EMBEDDED_CLIENT.installSourceId
    }
    const file = await this.locateEmbedded()
    if (file) {
      const caps = await this.capabilities(file)
      embedded.available = true
      embedded.path = file
      embedded.detail = caps.version
      embedded.installSourceId = null
      embedded.warnings = buildClientArgs({
        mcpConfigPath: this.paths.mcpConfig,
        capabilities: caps,
        lean: await this.lean()
      }).warnings
    }
    const stored = await loadCustomCommand(this.paths.customCommand)
    const custom: AiClientStatus = {
      id: 'custom',
      name: CUSTOM_CLIENT_NAME,
      available: stored !== null,
      detail: stored?.commandLine ?? null,
      path: null,
      warnings: [],
      installSourceId: null
    }
    return {
      clients: [embedded, custom],
      session: this.deps.manager.info(),
      settings: await this.getSettings()
    }
  }

  async start(request: unknown): Promise<AiStartResult> {
    const invalid = (message: string): AiStartResult => ({ ok: false, code: 'invalid', message })
    if (typeof request !== 'object' || request === null || Array.isArray(request)) {
      return invalid('Geçersiz istek.')
    }
    // Only the two known fields: a request that tries to carry anything else (a command, an environment) is refused.
    if (Object.keys(request).some((k) => k !== 'client' && k !== 'initialPrompt' && k !== 'resume')) {
      return invalid('Geçersiz istek.')
    }
    const {
      client,
      initialPrompt,
      resume: rawResume
    } = request as {
      client?: unknown
      initialPrompt?: unknown
      resume?: unknown
    }
    let resume: AiResume | null = null
    if (rawResume !== undefined && rawResume !== null) {
      resume = parseResume(rawResume)
      if (!resume) return invalid('Geçersiz istek.')
    }
    if (typeof client !== 'string' || !(EMBEDDED_IDS as readonly string[]).includes(client)) {
      return invalid('Bilinmeyen istemci.')
    }
    let prompt: string | null = null
    if (initialPrompt !== undefined && initialPrompt !== null) {
      if (typeof initialPrompt !== 'string') return invalid('İlk mesaj metin olmalı.')
      prompt = cleanInitialPrompt(initialPrompt)
      if (prompt === null && initialPrompt.trim() !== '') return invalid('İlk mesaj çok uzun.')
    }
    if (this.deps.manager.running) {
      return { ok: false, code: 'busy', message: 'Bir yapay zekâ oturumu zaten çalışıyor.' }
    }
    try {
      const spec =
        (client as EmbeddedId) === 'custom'
          ? await this.customSpec()
          : await this.embeddedSpec(composeFirstMessage(prompt, resume))
      if ('ok' in spec) return spec
      return this.deps.manager.start(spec)
    } catch (err) {
      return {
        ok: false,
        code: 'failed',
        message: `Oturum hazırlanamadı: ${err instanceof Error ? err.message : String(err)}`
      }
    }
  }

  private async pathFor(...programs: (string | null)[]): Promise<string> {
    const dirs = programs.filter((p): p is string => p !== null).map((p) => p.replace(/[\\/][^\\/]*$/, ''))
    return childPath(this.deps.env.PATH ?? this.deps.env.Path, dirs, this.knownDirs, this.deps.finder)
  }

  private async mcpFile(): Promise<{ path: string; uv: string | null }> {
    const uv = await findBinary({ names: ['uv'], knownDirs: this.knownDirs }, this.deps.finder)
    const path = await writeMcpConfig(this.paths, this.deps.mcpLaunch(), uv)
    return { path, uv }
  }

  private async embeddedSpec(prompt: string | null): Promise<LaunchSpec | AiStartResult> {
    const file = await this.locateEmbedded()
    if (!file) {
      return {
        ok: false,
        code: 'unavailable',
        message: `${EMBEDDED_CLIENT.name} bu bilgisayarda bulunamadı.`
      }
    }
    const caps = await this.capabilities(file)
    const mcp = await this.mcpFile()
    const built = buildClientArgs({
      initialPrompt: prompt,
      mcpConfigPath: mcp.path,
      capabilities: caps,
      lean: await this.lean()
    })
    return {
      client: EMBEDDED_CLIENT.id,
      clientName: EMBEDDED_CLIENT.name,
      file,
      args: built.args,
      cwd: this.paths.workspace,
      env: sessionEnv(this.deps.env, await this.pathFor(file, mcp.uv)),
      warnings: built.warnings
    }
  }

  private async customSpec(): Promise<LaunchSpec | AiStartResult> {
    const stored = await loadCustomCommand(this.paths.customCommand)
    if (!stored) {
      return { ok: false, code: 'unavailable', message: 'Kayıtlı bir özel komut yok.' }
    }
    const parsed = parseCommandLine(stored.commandLine)
    if (!parsed.ok) return { ok: false, code: 'invalid', message: parsed.message }
    let file: string | null
    if (isAbsolute(parsed.file)) {
      file = this.deps.finder.isExecutable(parsed.file) ? parsed.file : null
    } else if (/[\\/]/.test(parsed.file)) {
      return {
        ok: false,
        code: 'invalid',
        message: 'Komut tam yol (/ ile başlayan) ya da yalnızca program adı olmalı.'
      }
    } else {
      file = await findBinary({ names: [parsed.file], knownDirs: this.knownDirs }, this.deps.finder)
    }
    if (!file) return { ok: false, code: 'unavailable', message: `Komut bulunamadı: ${parsed.file}` }
    const mcp = await this.mcpFile()
    return {
      client: 'custom',
      clientName: CUSTOM_CLIENT_NAME,
      file,
      args: fillPlaceholders(parsed.args, mcp.path),
      cwd: this.paths.workspace,
      env: sessionEnv(this.deps.env, await this.pathFor(file, mcp.uv)),
      warnings: []
    }
  }

  /** Saves a proposed custom command only after the native confirmation. */
  async saveCustomCommand(commandLine: unknown): Promise<AiSaveCommandResult> {
    if (typeof commandLine !== 'string') return { ok: false, message: 'Komut metin olmalı.' }
    const trimmed = commandLine.trim()
    const parsed = parseCommandLine(trimmed)
    if (!parsed.ok) return { ok: false, message: parsed.message }
    if (this.customDialogOpen) return { ok: false, message: 'Bir onay penceresi zaten açık.' }
    const now = (this.deps.now ?? Date.now)()
    if (this.lastConfirmAt !== null && now - this.lastConfirmAt < AI_LIMITS.commandConfirmGapMs) {
      return { ok: false, message: 'Çok sık denendi. Birkaç saniye sonra yeniden dene.' }
    }
    this.customDialogOpen = true
    try {
      if (!(await this.deps.confirmCustom(trimmed))) {
        return { ok: false, cancelled: true, message: 'Vazgeçildi.' }
      }
      await saveCustomCommand(this.paths.customCommand, trimmed)
      return { ok: true, commandLine: trimmed }
    } catch (err) {
      return { ok: false, message: `Kaydedilemedi: ${err instanceof Error ? err.message : String(err)}` }
    } finally {
      this.customDialogOpen = false
      this.lastConfirmAt = (this.deps.now ?? Date.now)()
    }
  }
}

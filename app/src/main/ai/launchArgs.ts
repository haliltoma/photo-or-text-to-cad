/**
 * What the app puts on the command line of the AI program it starts (no shell is involved: the result is
 * an argument array handed straight to the pty). Pure functions, tested against the real `--help` output.
 */

/** Short context for the AI (at most 600 characters, English: it is addressed to the model, not the user). */
export const APP_CONTEXT =
  'You are inside the cadai-maker desktop app. Use the cadai MCP tools (project, line) to build what the ' +
  'user asks; call project guide topic=workflow first; reply to the user in their language. ' +
  "Look at the user's inputs with `line view` (downscaled); do not read image files from disk. " +
  'Do not poll: after telling the user a decision is pending, stop; the app will tell you when it is your turn.'

/** Allow-rule that lets only the cadai MCP tools run without a permission prompt; other tools keep asking. */
export const ALLOWED_TOOLS_RULE = 'mcp__cadai__*'

export const FLAGS = {
  mcpConfig: '--mcp-config',
  allowedTools: '--allowedTools',
  appendSystemPrompt: '--append-system-prompt',
  strictMcpConfig: '--strict-mcp-config',
  disableSlashCommands: '--disable-slash-commands'
} as const

export interface ProgramCapabilities {
  /** Version number such as "2.1.334", or null when the output was not understood. */
  version: string | null
  /** Every long option the program's `--help` lists as its own. */
  flags: ReadonlySet<string>
}

/** `2.1.334 (Tool Name)` -> `2.1.334`. */
export function parseVersion(output: string): string | null {
  const m = /^\s*v?(\d+\.\d+\.\d+(?:[-+][\w.]+)?)/.exec(output)
  return m ? m[1]! : null
}

/**
 * Option names a `--help` text defines. Only the definition lines count (two spaces of indent, then the
 * option, like `  -p, --print` or `  --allowedTools, --allowed-tools <tools...>`): the same words also
 * appear inside descriptions of other options, which must not make a flag look supported.
 */
export function parseHelpFlags(help: string): Set<string> {
  const flags = new Set<string>()
  for (const line of help.split(/\r?\n/)) {
    const m = /^ {2}(?:-[A-Za-z], )?(--[A-Za-z][\w-]*)(?:, (--[A-Za-z][\w-]*))?(?=\s|$|\[|<)/.exec(line)
    if (!m) continue
    flags.add(m[1]!)
    if (m[2]) flags.add(m[2])
  }
  return flags
}

export interface ArgsRequest {
  /** First message, already cleaned. Placed BEFORE the flags (see below). */
  initialPrompt?: string | null
  mcpConfigPath: string
  capabilities: ProgramCapabilities
  /**
   * "Yalın kip": only the app's MCP server is loaded (`--strict-mcp-config`) and no skills or slash commands are
   * (`--disable-slash-commands`), so the base context that is re-read on every tool call stays small. The user's login,
   * model routing and settings files are NOT touched: no `--bare`, no `--setting-sources`, no `--settings`.
   */
  lean?: boolean
}

export interface BuiltArgs {
  args: string[]
  /** Honest notes about flags this program version does not have (shown to the user). */
  warnings: string[]
}

/**
 * `[first message] --mcp-config <file> --allowedTools "mcp__cadai__*" --append-system-prompt <context>`.
 *
 * `--mcp-config` and `--allowedTools` take a variable number of values, so a message placed after them
 * could be swallowed as one more value: the message goes first. A message that itself starts with `-`
 * would be read as an option at that position, so it goes after a `--` terminator instead, behind the
 * flags (the last flag before `--` takes exactly one value, so nothing is swallowed there either).
 * A flag the installed version does not list is left out, with a warning.
 */
export function buildClientArgs(req: ArgsRequest): BuiltArgs {
  const { flags } = req.capabilities
  const warnings: string[] = []
  const flagArgs: string[] = []

  if (flags.has(FLAGS.mcpConfig)) flagArgs.push(FLAGS.mcpConfig, req.mcpConfigPath)
  else
    warnings.push(
      'Bu sürüm --mcp-config bayrağını tanımıyor: hat bağlantısı kendiliğinden kurulamaz. Ayarlar > Gelişmiş: başka bir programdan bağlan bölümünden elle bağlayın.'
    )
  if (req.lean) {
    if (flags.has(FLAGS.strictMcpConfig)) flagArgs.push(FLAGS.strictMcpConfig)
    else warnings.push('Bu sürüm --strict-mcp-config bayrağını tanımıyor: diğer bağlantılar da yüklenecek.')
    if (flags.has(FLAGS.disableSlashCommands)) flagArgs.push(FLAGS.disableSlashCommands)
    else warnings.push('Bu sürüm --disable-slash-commands bayrağını tanımıyor: beceriler de yüklenecek.')
  }
  if (flags.has(FLAGS.allowedTools)) flagArgs.push(FLAGS.allowedTools, ALLOWED_TOOLS_RULE)
  else
    warnings.push(
      'Bu sürüm --allowedTools bayrağını tanımıyor: hat araçları her kullanımda izin isteyebilir.'
    )
  if (flags.has(FLAGS.appendSystemPrompt)) flagArgs.push(FLAGS.appendSystemPrompt, APP_CONTEXT)
  else warnings.push('Bu sürüm --append-system-prompt bayrağını tanımıyor: uygulama bağlamı eklenmedi.')

  const prompt = req.initialPrompt ?? ''
  if (prompt === '') return { args: flagArgs, warnings }
  if (prompt.startsWith('-')) return { args: [...flagArgs, '--', prompt], warnings }
  return { args: [prompt, ...flagArgs], warnings }
}

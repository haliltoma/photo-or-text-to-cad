/**
 * "Yapay zekâ bağlantıları": how to attach an MCP client to the line, per client.
 *
 * This is the ONLY source file that may name a specific AI product in user-visible text (the test
 * `tests/unit/neutralText.test.ts` enforces it). Everything here is data plus pure formatting:
 * nothing touches the user's machine; the renderer only shows blocks to copy.
 *
 * Every client entry carries the official page it was checked against and the date (SOURCES);
 * nothing is written from memory. A client whose official page could not be read is listed in
 * `UNVERIFIED_CLIENTS` instead of getting a guessed syntax.
 */

/** The MCP server's name in every client. */
export const SERVER_NAME = 'cadai'

/** What the main process knows about launching the MCP server (renderer never computes paths). */
export interface McpLaunch {
  /** The core checkout the MCP server is started from. */
  coreDir: string
  /** Executable, e.g. `uv`. */
  command: string
  /** Arguments for `command` (core directory and, when set, `--data-dir`). */
  args: string[]
  /** Does the resolved core directory exist on this machine? */
  coreFound: boolean
  /** The data directory when the app was started with `CADAI_DATA_DIR`, else null (daemon default). */
  dataDir: string | null
  /** Quoting style of the machine's shell. */
  platform: 'posix' | 'win32'
}

export interface SourceRef {
  /** Page title, as the vendor names it. */
  title: string
  /** Official documentation page, opened in the system browser. */
  url: string
  /** ISO date the page was read and the syntax checked against it. */
  checkedAt: string
}

const CHECKED = '2026-12-02'

/** Source id -> official page. The main process opens ONLY ids found here. */
export const SOURCES: Readonly<Record<string, SourceRef>> = {
  'claude-code': {
    title: 'Claude Code: Connect to tools via MCP',
    url: 'https://code.claude.com/docs/en/mcp',
    checkedAt: CHECKED
  },
  'claude-desktop': {
    title: 'Model Context Protocol: Connect to local MCP servers',
    url: 'https://modelcontextprotocol.io/docs/develop/connect-local-servers',
    checkedAt: CHECKED
  },
  codex: {
    title: 'Codex: Model Context Protocol',
    url: 'https://developers.openai.com/codex/mcp',
    checkedAt: CHECKED
  },
  gemini: {
    title: 'Gemini CLI: MCP servers',
    url: 'https://geminicli.com/docs/tools/mcp-server/',
    checkedAt: CHECKED
  },
  vscode: {
    title: 'Visual Studio Code: MCP configuration reference',
    url: 'https://code.visualstudio.com/docs/agents/reference/mcp-configuration',
    checkedAt: CHECKED
  },
  zed: {
    title: 'Zed: Model Context Protocol',
    url: 'https://zed.dev/docs/ai/mcp',
    checkedAt: CHECKED
  },
  cline: {
    title: 'Cline: Configuring MCP servers',
    url: 'https://docs.cline.bot/mcp/configuring-mcp-servers',
    checkedAt: CHECKED
  },
  generic: {
    title: 'Model Context Protocol: Connect to local MCP servers',
    url: 'https://modelcontextprotocol.io/docs/develop/connect-local-servers',
    checkedAt: CHECKED
  },
  'claude-code-setup': {
    title: 'Claude Code: Kurulum',
    url: 'https://code.claude.com/docs/en/setup',
    checkedAt: CHECKED
  },
  'alt-model': {
    title: 'Z.AI: Claude Code ile GLM kullanımı',
    url: 'https://docs.z.ai/devpack/tool/claude',
    checkedAt: CHECKED
  }
}

/** Clients whose official page could not be read, so no syntax is written for them. */
export const UNVERIFIED_CLIENTS: readonly { name: string; reason: string }[] = [
  {
    name: 'Cursor',
    reason:
      'Resmi belge adresi başka bir siteye yönleniyor; kendi sayfasından doğrulanamadığı için yönerge yazılmadı.'
  }
]

/** Claude Code with another model (Z.ai GLM and similar Anthropic-compatible endpoints). */
export const ALT_MODEL_NOTE = {
  title: 'Claude Code başka bir modelle (ör. Z.ai GLM)',
  text:
    'MCP yapılandırması değişmez. Başka model, Claude Code’un ortam değişkenleriyle ' +
    '(ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN) seçilir; istemci hâlâ aynı Claude Code’dur ve ' +
    'MCP sunucusu, Claude Code için gösterilen claude mcp add komutuyla aynı biçimde eklenir. Z.ai’nin kurulum ' +
    'sayfası MCP için ayrı bir adım istemiyor.',
  sourceIds: ['alt-model', 'claude-code']
} as const

/** What the line asks a model to do, and the honest limit on what was measured. */
export const CAPABILITY_NOTE = {
  title: 'Model yetenekleri',
  items: [
    'Tasarım özeti: yapılandırılmış JSON üretmek.',
    'Model kodu: Python yazmak.',
    'Görsel değerlendirme: render görsellerine bakmak.'
  ],
  vision:
    'Görsel anlayışı olmayan bir model görsel değerlendirmeyi yapamaz. O durumda maddeleri ' +
    '"görünmüyor" olarak bildirmelidir; karar size kalır.',
  measured:
    'Hattın ölçümleri Claude Sonnet ile yapıldı. Başka modellerle başarı ölçülmedi: sonuçlar ' +
    'değişebilir, bu yüzden her adımı onayınızla ilerletin.'
} as const

// ------------------------------------------------------------------ quoting

const SHELL_SAFE = /^[A-Za-z0-9_\-./,:=@%+]+$/
const WIN_SAFE = /^[A-Za-z0-9_\-./\\,:=@%+]+$/

/** One shell word: POSIX single quotes (`'` -> `'\''`), or Windows double quotes (`"` -> `\"`). */
export function shellQuote(word: string, platform: McpLaunch['platform'] = 'posix'): string {
  if (platform === 'win32') {
    if (word !== '' && WIN_SAFE.test(word)) return word
    return `"${word.replace(/"/g, '\\"')}"`
  }
  if (word !== '' && SHELL_SAFE.test(word)) return word
  return `'${word.replace(/'/g, `'\\''`)}'`
}

export function shellLine(words: readonly string[], platform: McpLaunch['platform'] = 'posix'): string {
  return words.map((w) => shellQuote(w, platform)).join(' ')
}

/** TOML basic string: backslash, quote and control characters escaped. */
export function tomlString(value: string): string {
  const escaped = Array.from(value, (ch) => {
    if (ch === '\\') return '\\\\'
    if (ch === '"') return '\\"'
    if (ch === '\n') return '\\n'
    if (ch === '\t') return '\\t'
    if (ch === '\r') return '\\r'
    const code = ch.charCodeAt(0)
    return code < 0x20 || code === 0x7f ? `\\u${code.toString(16).padStart(4, '0')}` : ch
  }).join('')
  return `"${escaped}"`
}

const json = (value: unknown, indent = 2): string => JSON.stringify(value, null, indent)

// ------------------------------------------------------------------ guides

export interface GuideBlock {
  id: string
  /** Short caption above the block, e.g. "Terminal komutu". */
  label: string
  kind: 'shell' | 'json' | 'toml'
  text: string
}

export interface ClientGuide {
  id: string
  name: string
  /** One line: who it is for / where it runs. */
  summary: string
  /** 2-4 steps, Turkish. */
  steps: string[]
  blocks: GuideBlock[]
  /** Short remarks (caveats), Turkish. */
  notes: string[]
}

export const CLIENT_IDS = [
  'claude-code',
  'claude-desktop',
  'codex',
  'gemini',
  'vscode',
  'zed',
  'cline',
  'generic'
] as const
export type ClientId = (typeof CLIENT_IDS)[number]

export const CLIENT_NAMES: Record<ClientId, string> = {
  'claude-code': 'Claude Code',
  'claude-desktop': 'Claude Desktop',
  codex: 'Codex CLI',
  gemini: 'Gemini CLI',
  vscode: 'VS Code',
  zed: 'Zed',
  cline: 'Cline',
  generic: 'Diğer / genel'
}

/** How each client takes the copied text; the sentence for each way is in the guide dictionary (guideText.ts). */
export const PASTE_KIND: Record<
  ClientId,
  'terminal' | 'appSettings' | 'userFile' | 'editorSettings' | 'extensionSettings' | 'generic'
> = {
  'claude-code': 'terminal',
  'claude-desktop': 'appSettings',
  codex: 'terminal',
  gemini: 'userFile',
  vscode: 'terminal',
  zed: 'editorSettings',
  cline: 'extensionSettings',
  generic: 'generic'
}

export function isClientId(value: string): value is ClientId {
  return (CLIENT_IDS as readonly string[]).includes(value)
}

/** The `{command, args}` pair every JSON-configured client wants. */
function entry(launch: McpLaunch): { command: string; args: string[] } {
  return { command: launch.command, args: [...launch.args] }
}

const PATH_TIP =
  'Pencere uygulamaları kabuğunuzun PATH değerini görmeyebilir. "uv bulunamadı" derse terminalde ' +
  '"which uv" (Windows: "where uv") çıktısındaki tam yolu command alanına yazın.'

const MERGE_TIP =
  'Dosyada başka sunucular varsa onları silmeyin: yalnızca cadai girdisini mcpServers içine ekleyin.'

export function buildGuide(id: ClientId, launch: McpLaunch): ClientGuide {
  const argv = [launch.command, ...launch.args]
  const name = CLIENT_NAMES[id]
  const platform = launch.platform

  switch (id) {
    case 'claude-code':
      return {
        id,
        name,
        summary: 'Terminalde çalışan Claude Code (CLI).',
        steps: [
          'Bir terminal açın (herhangi bir klasör olabilir).',
          'Aşağıdaki komutu yapıştırıp çalıştırın. Sunucu tüm projelerinize (--scope user) eklenir.',
          'Doğrulayın: "claude mcp get cadai" ya da Claude Code içinde /mcp.',
          'Yeni bir Claude Code oturumu başlatın; bağlanınca yukarıdaki durum "bağlı"ya döner.'
        ],
        blocks: [
          {
            id: 'command',
            label: 'Terminal komutu',
            kind: 'shell',
            text: shellLine(
              ['claude', 'mcp', 'add', '--transport', 'stdio', '--scope', 'user', SERVER_NAME, '--', ...argv],
              platform
            )
          },
          {
            id: 'mcp-json',
            label: 'Alternatif: projenin .mcp.json dosyası',
            kind: 'json',
            text: json({ mcpServers: { [SERVER_NAME]: entry(launch) } })
          }
        ],
        notes: [
          '.mcp.json yalnız o projede geçerlidir; Claude Code ilk kullanımda onay ister ("claude mcp list" o zamana kadar "Pending approval" gösterir).'
        ]
      }
    case 'claude-desktop':
      return {
        id,
        name,
        summary: 'Masaüstü uygulaması; yapılandırma JSON dosyasıyla.',
        steps: [
          'Claude menüsünden Ayarlar, sonra Geliştirici sekmesi, sonra "Edit Config".',
          'Açılan claude_desktop_config.json dosyasına aşağıdaki bloğu ekleyin.',
          'Uygulamayı tamamen kapatıp yeniden açın.',
          'Sohbet kutusundaki bağlayıcılar menüsünde cadai görünmeli; bağlanınca yukarıdaki durum "bağlı"ya döner.'
        ],
        blocks: [
          {
            id: 'config',
            label: 'claude_desktop_config.json',
            kind: 'json',
            text: json({ mcpServers: { [SERVER_NAME]: entry(launch) } })
          }
        ],
        notes: [
          'Dosya: macOS ~/Library/Application Support/Claude/claude_desktop_config.json, Windows %APPDATA%\\Claude\\claude_desktop_config.json, Linux ~/.config/Claude/claude_desktop_config.json.',
          MERGE_TIP,
          PATH_TIP
        ]
      }
    case 'codex':
      return {
        id,
        name,
        summary: 'Terminalde çalışan OpenAI Codex CLI.',
        steps: [
          'Bir terminal açın.',
          'Aşağıdaki komutu çalıştırın; sunucu ~/.codex/config.toml dosyasına yazılır.',
          'Doğrulayın: "codex mcp list" ya da Codex içinde /mcp.',
          'Yeni bir Codex oturumu başlatın; bağlanınca yukarıdaki durum "bağlı"ya döner.'
        ],
        blocks: [
          {
            id: 'command',
            label: 'Terminal komutu',
            kind: 'shell',
            text: shellLine(['codex', 'mcp', 'add', SERVER_NAME, '--', ...argv], platform)
          },
          {
            id: 'toml',
            label: 'Alternatif: ~/.codex/config.toml',
            kind: 'toml',
            text: `[mcp_servers.${SERVER_NAME}]\ncommand = ${tomlString(launch.command)}\nargs = [${launch.args
              .map(tomlString)
              .join(', ')}]`
          }
        ],
        notes: [
          'Yalnız bir projede kullanmak için aynı tabloyu o projenin .codex/config.toml dosyasına yazın (güvenilen projeler).'
        ]
      }
    case 'gemini':
      return {
        id,
        name,
        summary: 'Terminalde çalışan Gemini CLI; ayar dosyasıyla.',
        steps: [
          '~/.gemini/settings.json dosyasını açın (yoksa oluşturun). Yalnız bir proje için: projedeki .gemini/settings.json.',
          'Aşağıdaki bloğu dosyaya ekleyin.',
          'Doğrulayın: "gemini mcp list" ya da oturumda /mcp (CONNECTED görünmeli).',
          'Bağlanınca yukarıdaki durum "bağlı"ya döner.'
        ],
        blocks: [
          {
            id: 'settings',
            label: 'settings.json',
            kind: 'json',
            text: json({ mcpServers: { [SERVER_NAME]: entry(launch) } })
          }
        ],
        notes: [
          MERGE_TIP,
          'Belgeye göre stdio sunucular yalnız güvenilen klasörde "Connected" görünür: gerekirse "gemini trust".',
          'Belge, Gemini CLI’nin ücretsiz katman ve Google One kullanıcıları için 18 Haziran 2026’da Antigravity CLI ile değiştirildiğini söylüyor; Antigravity’nin MCP ayarı burada doğrulanmadı.'
        ]
      }
    case 'vscode':
      return {
        id,
        name,
        summary: 'Visual Studio Code, Copilot ajan kipi.',
        steps: [
          'Aşağıdaki "code --add-mcp" komutunu terminalde çalıştırın (kullanıcı profiline ekler). Ya da bloğu projenin .vscode/mcp.json dosyasına yazın.',
          'Komut Paleti’nden "MCP: List Servers" ile sunucunun çalıştığını görün.',
          'Copilot sohbetini açıp oturumu başlatın; bağlanınca yukarıdaki durum "bağlı"ya döner.'
        ],
        blocks: [
          {
            id: 'command',
            label: 'Terminal komutu',
            kind: 'shell',
            text: shellLine(
              ['code', '--add-mcp', JSON.stringify({ name: SERVER_NAME, type: 'stdio', ...entry(launch) })],
              platform
            )
          },
          {
            id: 'mcp-json',
            label: 'Alternatif: .vscode/mcp.json',
            kind: 'json',
            text: json({ servers: { [SERVER_NAME]: { type: 'stdio', ...entry(launch) } } })
          }
        ],
        notes: [
          'VS Code dosyasının anahtarı "servers"dır ("mcpServers" değil).',
          'Belge bu biçimin eski "Local" hatta ait olduğunu ve Şubat 2027’de kaldırılacağını söylüyor; yeni Copilot kurulumları için çalışma alanı kökündeki .mcp.json (mcpServers) öneriliyor.'
        ]
      }
    case 'zed':
      return {
        id,
        name,
        summary: 'Zed düzenleyicisinin ajan paneli.',
        steps: [
          'Komut Paleti’nden "zed: open settings file" çalıştırın. (Ya da Ayarlar, AI, MCP Servers, Add Server, Add Local Server.)',
          'Aşağıdaki bloğu settings.json içine ekleyin.',
          'Ajan panelinde sunucunun yanındaki nokta yeşile dönmeli ("Server is active").',
          'Bağlanınca yukarıdaki durum "bağlı"ya döner.'
        ],
        blocks: [
          {
            id: 'settings',
            label: 'settings.json',
            kind: 'json',
            text: json({ context_servers: { [SERVER_NAME]: { ...entry(launch), env: {} } } })
          }
        ],
        notes: ['Anahtar "context_servers"dır; dosyada zaten varsa yalnız cadai girdisini ekleyin.', PATH_TIP]
      }
    case 'cline':
      return {
        id,
        name,
        summary: 'VS Code ve benzeri düzenleyicilerdeki Cline eklentisi.',
        steps: [
          'Cline panelinin üstündeki MCP Servers simgesine, sonra Configure sekmesine tıklayın.',
          '"Configure MCP Servers" ile açılan cline_mcp_settings.json dosyasına aşağıdaki bloğu ekleyin.',
          'Kaydedin; Cline sunucuyu kendisi başlatır.',
          'Bağlanınca yukarıdaki durum "bağlı"ya döner.'
        ],
        blocks: [
          {
            id: 'settings',
            label: 'cline_mcp_settings.json',
            kind: 'json',
            text: json({
              mcpServers: { [SERVER_NAME]: { ...entry(launch), env: {}, disabled: false, autoApprove: [] } }
            })
          }
        ],
        notes: [MERGE_TIP, PATH_TIP]
      }
    case 'generic':
      return {
        id,
        name,
        summary: 'MCP destekleyen başka bir istemci.',
        steps: [
          'İstemcinizin MCP (stdio) sunucu ayarını bulun.',
          'Aşağıdaki mcpServers bloğunu ekleyin; istemci başka bir biçim isterse command ve args değerlerini oradaki alanlara taşıyın.',
          'İstemciyi yeniden başlatın; araçlar listesinde "project" ve "line" görünmeli.',
          'Bağlanınca yukarıdaki durum "bağlı"ya döner.'
        ],
        blocks: [
          {
            id: 'config',
            label: 'mcpServers bloğu',
            kind: 'json',
            text: json({ mcpServers: { [SERVER_NAME]: entry(launch) } })
          },
          {
            id: 'argv',
            label: 'Tek satır komut (istemcinin komut ve argüman alanları için)',
            kind: 'shell',
            text: shellLine(argv, platform)
          }
        ],
        notes: [PATH_TIP]
      }
  }
}

// ------------------------------------------------------------------ the AI inside the app (embedded terminal)

/** Ids the renderer may name when it starts an in-app AI session (never a command line). */
export const EMBEDDED_IDS = ['claude-code', 'custom'] as const
export type EmbeddedId = (typeof EMBEDDED_IDS)[number]

/**
 * The one client the app can start by itself. Names, binary names and well-known install places live
 * here because only this file may name a product; the main process reads this table and stays neutral.
 */
export const EMBEDDED_CLIENT = {
  id: 'claude-code' as const,
  name: CLIENT_NAMES['claude-code'],
  /** Executable name looked up on PATH. */
  binary: 'claude',
  winBinary: 'claude.exe',
  /** Where the installer puts it ("~" is the home directory). */
  knownDirs: {
    posix: ['~/.local/bin', '/opt/homebrew/bin', '/usr/local/bin', '~/.npm-global/bin', '~/.claude/local'],
    win32: ['~\\.local\\bin', '%APPDATA%\\npm', '%LOCALAPPDATA%\\Microsoft\\WinGet\\Links']
  },
  installSourceId: 'claude-code-setup',
  /**
   * Variables a PARENT session of the same tool leaves in the environment (the app may have been started
   * from one). They mark "I am inside another session" and are dropped; the user's own configuration
   * (login, model routing) is never touched.
   */
  nestedSessionEnv: {
    exact: ['CLAUDECODE', 'CLAUDE_PID'],
    prefixes: [
      'CLAUDE_CODE_SESSION',
      'CLAUDE_CODE_CHILD',
      'CLAUDE_CODE_MESSAGING',
      'CLAUDE_CODE_ENTRYPOINT',
      'CLAUDE_CODE_EXECPATH'
    ]
  }
} as const

/** Display name of the user-defined command (not a product). */
export const CUSTOM_CLIENT_NAME = 'Özel komut'

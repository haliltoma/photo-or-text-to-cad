# 09 - Uygulama içi yapay zekâ paneli (gömülü terminal ile MCP enjeksiyonu)

Tarih: 2026-12-02. Kapsam: Claude Code, Codex CLI, Gemini CLI; node-pty + xterm.js; güvenlik; öneri.
Doğrulama notasyonu: [HELP] = bu makinede `claude --help` / `claude mcp --help` çıktısı (Claude Code 2.1.334, ~/.local/bin/claude). [DOK] = resmi doküman (URL ile). [NPM] = bu makinede `npm view` / `npm pack` incelemesi. [YOK] = doğrulanamadı. Hiçbir ayar değiştirilmedi, hiçbir oturum başlatılmadı. `codex` ve `gemini` bu makinede KURULU DEĞİL (`command not found`), o bölümler yalnızca dokümandan.

## Kısa cevap

Önerilen: (A) gömülü gerçek terminal (node-pty ana süreçte, xterm.js renderer'da), ilk sürümde yalnızca Claude Code + "özel komut"; Codex ve Gemini ikinci adım. Claude Code'a MCP sunucusu `--mcp-config` ile yalnızca o süreç için verilir, izin `--allowedTools "mcp__cadai__*"` ile yalnızca cadai araçlarına açılır; Bash/dosya yazma izin davranışı değişmez. Başsız sohbet (B) izin istemlerini kendi başına çözmeyi (SDK ya da `--permission-prompt-tool`) gerektirdiği için daha büyük iştir. Agent SDK kullanıcının claude.ai oturumunu kullanamaz (doküman: API anahtarı ister); gerçek `claude` ikilisini pty'de çalıştırmak kullanıcının mevcut oturumunu ve `~/.claude/settings.json` (GLM yönlendirmesi) ayarlarını aynen kullanır.

## 1. Claude Code

### (a) Oturuma özel MCP enjeksiyonu
- `--mcp-config <configs...>`: "Load MCP servers from JSON files or strings (space-separated)" [HELP]. Yani hem dosya yolu hem satır içi JSON kabul edilir. Doküman örneği dosya: `claude --mcp-config ./mcp.json` [DOK https://code.claude.com/docs/en/cli-reference].
- JSON şeması (`{"mcpServers":{"cadai":{"command":...,"args":[...]}}}`) bu oturumda dokümandan satır alıntısıyla doğrulanamadı [YOK]; ama başsız dokümanı geçersiz girdilerin atlandığını ve `system/init` içinde `mcp_server_errors` ile bildirildiğini söylüyor (reserved_name, invalid_config, unknown_type vb.) [DOK https://code.claude.com/docs/en/headless]. Uygulama ilk açılışta bu alanla doğrulama yapabilir (başsız kipte).
- `--strict-mcp-config`: "Only use MCP servers from --mcp-config, ignoring all other MCP configurations" [HELP]. Doküman: `.mcp.json`, `~/.claude.json`, eklenti sunucularını atlar [DOK cli-reference]; SDK tarafında claude.ai bağlayıcılarını da dışarıda bırakır [DOK agent-sdk/typescript]. Dezavantaj: kullanıcının kendi MCP sunucuları da bu oturumda görünmez. Avantaj: proje `.mcp.json` onay istemini ve beklenmedik sunucuları engeller. Karar ürün tercihi; kişisel kullanımda ÖNERİ: kullanma (kullanıcı kendi sunucularını korusun), ama çalışma dizininde `.mcp.json` yoksa sorun olmaz.
- Proje `.mcp.json`: etkileşimli kipte onay istemi çıkar; `-p`/SDK kipinde istem çıkmaz ve yüklenir [DOK https://code.claude.com/docs/en/mcp]. `--mcp-config` ile verilen sunucunun ayrıca onay isteyip istemediği dokümanda açık değil [YOK]; ilk gerçek denemede doğrulanmalı.
- Genel ayarlara yazmaz: bayrak yalnızca süreç içindir [HELP]. Geçici JSON dosyasını uygulama kendi veri klasörüne yazar.
- DİKKAT (uygulama hatası riski): `--mcp-config` ve `--allowedTools` değişken sayılı (`<configs...>`, `<tools...>`) [HELP]. Başlangıç istemini bu bayraklardan SONRA konumsal argüman olarak verirsen bayrağın değeri sanılabilir. Önlem: istemi bayraklardan ÖNCE ver (doküman örnekleri de `claude -p "..." --allowedTools ...` biçimindedir) ya da `--` ile sonlandır. Bu parse davranışı çalıştırılarak doğrulanmadı [YOK].

### (b) Araç izni (yalnız o oturum)
- `--allowedTools` / `--allowed-tools`: "Tools that execute without prompting for permission" [DOK cli-reference]; [HELP] örneği `"Bash(git *)" Edit`. Virgül ya da boşlukla ayrılmış.
- MCP deseni: tüm sunucu için `mcp__<server>__*` (ya da çıplak `mcp__<server>`), tek araç için `mcp__<server>__<tool>`; allow kuralında joker yalnızca `mcp__<server>__` önekinden sonra çalışır, `mcp__*` allow olarak yok sayılır [DOK https://code.claude.com/docs/en/permissions]. Sunucu adı `cadai` ise `mcp__cadai__*`. Adda `.` ya da boşluk varsa `_` olur.
- Diğer araçlar etkilenmez: `--allowedTools` yalnızca listedekileri istemsiz yapar; listede olmayanlar normal akışa (mod/istem) düşer [DOK agent-sdk/typescript: "does not restrict Claude to those tools"]. Kullanıcının mevcut izin kuralları birleşir; değerlendirme sırası deny, ask, allow, ilk eşleşme kazanır (kullanıcının deny kuralı bizim allow'umuzu geçer) [DOK permissions].
- `--permission-mode` seçenekleri: acceptEdits, auto, bypassPermissions, manual, dontAsk, plan [HELP]. Bunları KULLANMA (diğer araçların davranışını değiştirir). `--dangerously-skip-permissions` kesinlikle hayır.
- Ayar dosyası alternatifi: `--settings <file-or-json>` oturuma özel ayar verir [HELP]; gereksiz, `--allowedTools` yeterli.

### (c) Etkileşimli başlangıç istemi ve dizin
- `claude "query"` = "Start interactive session with initial prompt" [DOK cli-reference]; [HELP] `Usage: claude [options] [command] [prompt]`.
- Çalışma dizini = pty'nin `cwd`'si. Etkileşimli kipte yeni dizinde çalışma alanı güven (trust) iletişim kutusu çıkar; `-p` kipinde atlanır [HELP -p açıklaması]. Terminalde bir kez kullanıcı onaylar.
- `--add-dir`, `--name`, `--session-id <uuid>`, `--resume`, `--continue` [HELP] mevcut; oturum adı vermek (`-n`) devam ettirmeyi kolaylaştırır.

### (d) Başsız / akış kipi
- Bayraklar [HELP]: `-p`, `--output-format text|json|stream-json`, `--input-format text|stream-json`, `--include-partial-messages`, `--replay-user-messages`, `-r/--resume`, `-c/--continue`, `--permission-prompt-tool`, `--permission-prompts host|none`.
- Akış: `claude -p "..." --output-format stream-json --verbose --include-partial-messages` satır başına JSON; metin parçaları `stream_event`/`text_delta` [DOK headless]. Oturum sürdürme: `--resume <id>` / `--continue` [DOK headless].
- İzin istemleri: `-p` kipinde Manual modda onay gereken çağrı, bir şey onaylamadıkça REDDEDİLİR (hook, `--permission-prompt-tool` ya da SDK `canUseTool`) [DOK headless]. Yani sohbet arayüzü yapmak için ya her izni baştan vermek (güvensiz) ya da izin sunucusu/SDK yazmak gerekir. Ham CLI'nin `--input-format stream-json` istem/denetim protokolü CLI sayfasında belgelenmemiş; programatik tam kontrol için SDK önerilir [YOK: ham protokol şeması].
- `-p` kipi çalışma alanı güven iletişim kutusunu atlar ve projedeki hook/`.mcp.json` yüklenir [DOK headless] - güvenlik açısından terminal kipinden daha gevşek.
- `--bare` kullanıcının OAuth/anahtar zincirini okumaz, yalnız `ANTHROPIC_API_KEY` [HELP; DOK headless]; kullanıcının mevcut oturumu isteniyorsa `--bare` KULLANMA.

### (e) Agent SDK (TypeScript)
- `@anthropic-ai/claude-agent-sdk` (npm son sürüm 0.3.334, 2026-12-01 [NPM]); yerel Claude Code ikilisini paketler (isteğe bağlı bağımlılık), `pathToClaudeCodeExecutable` ile kendi ikiliyi gösterebilirsin [DOK agent-sdk/typescript].
- Seçenekler: `mcpServers` (+`strictMcpConfig`), `allowedTools`, `canUseTool` (izin geri çağrısı), `settingSources`, `systemPrompt` preset+`append`, `resume`, akış girdisi (`AsyncIterable`) [DOK agent-sdk/typescript]. `env` verilirse süreç ortamını DEĞİŞTİRİR (process.env'i yaymak gerekir) [DOK].
- Avantaj: tam sohbet UI, onay diyalogları (canUseTool), yapılandırılmış olaylar. Dezavantaj: Anthropic kimlik doğrulaması: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK. Use the API key authentication" [DOK https://code.claude.com/docs/en/agent-sdk/overview]. Kullanıcının abonelik girişini bu yoldan kullanmak yasaya/şartlara aykırı olabilir; GLM yönlendirmesi (settings.json env) SDK'da `settingSources` varsayılanı tümü olduğu için çalışabilir ama doğrulanmadı [YOK]. Ek: "Claude Code" markalaması yasak [DOK overview]. Sonuç: abonelik/GLM senaryosunda SDK riskli; gerçek ikiliyi pty'de çalıştırmak bu sorunu doğurmaz (kullanıcının kendi kurulu ürünü).

### (f) Sistem talimatı
- `--append-system-prompt <prompt>` ve `--append-system-prompt-file` [HELP, DOK]. Uzun metinde dosya sürümü (Windows tırnak sorunu yok; pty'ye argüman dizisi verildiği için kabuk tırnağı zaten yok).
- Uyarı: oturum sistem istemini ilk istekte kaydeder; `--resume`/devamda farklı metin verilse bile kayıtlı olan kullanılır (`--system-prompt-snapshot`, HELP).
- MCP `instructions` alanı: Claude Code bunu sistem bağlamına koyar (bu araştırma oturumunun kendi bağlamında bağlı MCP sunucuları için "MCP Server Instructions" bölümü görülüyor: çalışma kanıtı, resmi doküman alıntısı değil). Uzun talimatın kesilip kesilmediği [YOK]. Öneri: `instructions`'a araç kullanım kuralları (kısa), `--append-system-prompt`'a uygulamaya özgü bağlam (kullanıcının dili, açık proje).

### (g) İkiliyi bulma
- Doküman: yerel yükleyici `~/.local/bin/claude` (symlink, `~/.local/share/claude/versions/`), Windows `%USERPROFILE%\.local\bin\claude.exe`; Homebrew cask `claude-code`; npm `@anthropic-ai/claude-code` (aynı yerel ikili); WinGet; apt/dnf/apk [DOK https://code.claude.com/docs/en/setup]. Bu makinede: `~/.local/bin/claude` [which -a].
- `~/.claude/local` güncel kurulum dokümanında YOK (eski yöntem; yine de aday listesine koyabilirsin) [YOK: güncel desteği].
- GUI'den başlatılan Electron'da PATH eksik olur (macOS Dock/Finder ortamı, kabuk profilleri okunmaz): bu bilinen bir durum [YOK: resmi kaynak bu oturumda alınmadı; yaygın deneyim]. Çözüm sırası: (1) kullanıcı ayarı "claude yolu"; (2) macOS/Linux'ta giriş kabuğundan `$SHELL -ilc 'command -v claude'` (kısa zaman aşımı); (3) bilinen dizin listesi: `~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`, `~/.npm-global/bin`, `~/.claude/local`; Windows: `%USERPROFILE%\.local\bin`, `%APPDATA%\npm`, `%LOCALAPPDATA%\Microsoft\WinGet\Links`. Bulunan mutlak yolu `pty.spawn` dosyası olarak ver; PATH'i çocuk sürece de genişletilmiş ver (claude kendi alt süreçleri `uv` vb. için de ister: `uv` yolu da aynı yöntemle çözülmeli ya da MCP yapılandırmasında `uv` mutlak yol).
- Windows'ta npm ile kurulan Codex/Gemini `.cmd` kılıfı olabilir; `node-pty` `.cmd`'yi doğrudan başlatamaz, `cmd.exe /c` ile ya da asıl `.exe`/`node script.js` ile sarmak gerekir [YOK: bu makinede denenmedi].

## 2. Codex CLI ve Gemini CLI (bu makinede KURULU DEĞİL; yalnızca doküman, "bu makinede doğrulanmadı")

### Codex CLI
- Başlangıç istemi: `codex [PROMPT]`, "Omit to launch the TUI without a pre-filled message" [DOK https://learn.chatgpt.com/docs/developer-commands?surface=cli (developers.openai.com/codex/cli/reference buraya yönlendiriyor)].
- Oturuma özel yapılandırma: `-c/--config key=value` tekrarlanabilir, "Overrides passed on the command line take precedence over ~/.codex/config.toml for that run"; değerler TOML olarak ayrıştırılır [DOK aynı sayfa]. MCP tablosu: `[mcp_servers.<ad>]` `command`, `args`, `env`, `enabled_tools`, `default_tools_approval_mode` (auto|prompt|writes|approve), `tools.<tool>.approval_mode` [DOK https://learn.chatgpt.com/docs/extend/mcp?surface=cli]. Dolayısıyla beklenen biçim `-c 'mcp_servers.cadai={command="uv",args=[...]}'` ve `-c 'mcp_servers.cadai.default_tools_approval_mode="approve"'`. Topluluk örneği bu biçimi gösteriyor (https://zenn.dev/mizchi/articles/codex-mcp-config-settings) ama resmi doküman `-c` ile MCP örneği vermiyor ve bir GitHub sorunu `--ignore-user-config` ile birleşince sunucunun kaydolmadığını bildiriyor (https://github.com/openai/codex/issues/24135, içeriği okunmadı). Sonuç: resmi örnekle doğrulanmadı [YOK]; ilk uygulamada sürüm kontrollü deneme gerekir. `--ignore-user-config` KULLANMA.
- `CODEX_HOME` ile geçici dizin kimlik doğrulamayı da taşır ("Authentication still uses CODEX_HOME") [DOK]; kullanıcı girişini kaybettirir, önerilmez.
- Onay/sanal alan: `--ask-for-approval/-a` (`on-request`, `never` [DOK sayfasındaki liste; başka değerler olabilir]), `--sandbox/-s` (`read-only`, `workspace-write`, `danger-full-access`) [DOK]. Diğer araçların davranışını değiştirmemek için bunları verme.
- Başsız: `codex exec [PROMPT]`, `--json` (satır başına JSON olay), `codex exec resume [SESSION_ID|--last]` [DOK].
- Windows desteği: bu oturumda doğrulanmadı [YOK].

### Gemini CLI
- Başlangıç istemi: `-i/--prompt-interactive` "Execute prompt and continue in interactive mode"; `-p/--prompt` başsız; `--approval-mode` (default, auto_edit, yolo, plan); `--allowed-mcp-server-names`; `-o/--output-format` (text, json, stream-json) [DOK https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/cli-reference.md].
- MCP SUNUCUSU TANIMLAYAN bayrak/ortam değişkeni dokümanda YOK; sunucular `settings.json` içinde `mcpServers` ile tanımlanır (kullanıcı `~/.gemini/settings.json`, proje `.gemini/settings.json`, sistem). `--allowed-mcp-server-names` yalnızca süzer [DOK https://raw.githubusercontent.com/google-gemini/gemini-cli/main/docs/reference/configuration.md]. Seçenekler: (1) çalışma dizinine `.gemini/settings.json` yazmak (kullanıcının genel dosyasına dokunmaz; ama yine de bir dosya yazımıdır ve proje güveni gerekebilir [YOK]); (2) `GEMINI_CLI_SYSTEM_SETTINGS_PATH` ile sistem ayar dosyasını geçici bir dosyaya yöneltmek (sistem ayarları en yüksek öncelikli; kullanıcı ayarlarıyla birleşme biçimi [YOK]); (3) `GEMINI_CLI_HOME` ile tüm kullanıcı yapılandırması/oturumu taşınır, giriş kaybolur riski [YOK].
- Onay: sunucu girdisinde `"trust": true` o sunucunun araç onaylarını atlar; `includeTools`/`excludeTools` süzgeç [DOK mcp-server.md]. Araç adı öneki `mcp_<sunucu>_<araç>`; sunucu adında alt çizgiden kaçın [DOK configuration.md]. `--approval-mode yolo` KULLANMA.
- Gemini iki yoldan en az temiz olanı: yapılandırma dosyası yazmadan enjekte etme yolu belgelenmemiş. Bu istemci ikinci sürüme bırakılmalı.

## 3. Gömülü terminal

Güncel sürümler [NPM, 2026-12-02 itibarıyla]: `node-pty` 1.1.0 (dist-tag latest; beta 1.2.0-beta.19), `@xterm/xterm` 6.0.0, `@xterm/addon-fit` 0.11.0, `@xterm/addon-webgl` 0.19.0, `@electron/rebuild` 4.2.1, `electron` 45.5.0, `electron-builder` 26.18.0. Eski `xterm` paketi yerine `@xterm/*` kapsamlı paketler kullanılmalı.

node-pty 1.1.0 (npm tarball incelemesi [NPM]):
- `prebuilds/` içinde darwin-arm64, darwin-x64, win32-x64, win32-arm64 var (pty.node, conpty.node, conpty.dll, OpenConsole.exe, spawn-helper); Linux önyapısı YOK. `install`: `node scripts/prebuild.js || node-gyp rebuild`, yani Linux'ta (ve önyapı yoksa) kaynaktan derlenir. Bağımlılık `node-addon-api ^7.1.0` (N-API tabanlı olduğu yönünde işaret; Electron ABI'sine bağlı olmadığı sonucu ÇIKARIMDIR, doğrulanmadı).
- README: "Node.JS 16 or Electron 19 is required"; Windows için 10 sürüm 1809 (build 18309) ve üstü, winpty desteği kaldırılmış; kaynaktan derleme için Windows'ta Python + C++ + Spectre kütüphaneleri, macOS'ta Xcode, Linux'ta make/python/build-essential [DOK https://github.com/microsoft/node-pty].
- macOS `spawn-helper` yürütme izni: tarball içinde `-rw-r--r--` görünüyor [NPM tar listesi]; topluluk, `posix_spawnp failed` hatası ve chmod 755 çözümü bildiriyor (https://gitcode.com/OpenBMB/PilotDeck/blob/main/ui/scripts/fix-node-pty.js) ve Hardened Runtime/imza sorunları (https://www.pkgstats.com/pkg:pty-daemon). Claude Desktop'ta yalnızca x64 spawn-helper paketlenmiş hatası da bildirilmiş (https://claudeissues.com/issue/92303-bug-claude-desktop-macos-still-bundles-darwin-x64-only-node-pty-triggers-rosetta). Ders: paketlemede her iki mimaride `spawn-helper` bulunmalı, `afterPack`'te chmod 755, imzalama (kişisel kullanımda imzasız dev çalıştırma için gerekmez).
- Paketleme: electron-builder'da yerel modüller asar dışında olmalı: `asarUnpack: ["**/node_modules/node-pty/**"]` (electron-builder genelde .node dosyalarını kendisi açar, spawn-helper/conpty'nin tamamını garantilemek için açık yazılması önerilir; node-pty'ye özel resmi örnek bulunamadı [YOK]).
- `@electron/rebuild`: önyapı varsa gerekmez; Linux için `electron-rebuild -f -w node-pty` (ya da electron-builder'ın `npmRebuild`) kullanılır. Electron 45'in Node/ABI sürümüyle uyum denenmedi [YOK]; N-API nedeniyle sorun beklenmez (çıkarım).

Mimari (sandbox:true + contextIsolation:true): renderer'da yalnızca xterm.js; pty ana süreçte (node-pty yalnızca ana süreç/yardımcı süreçte yüklenebilir, sandbox'lı renderer'da yüklenemez). preload `contextBridge` ile dar API: `ai.start(clientId)`, `ai.write(sessionId, data)`, `ai.resize(sessionId, cols, rows)`, `ai.kill(sessionId)`, `ai.onData(cb)` (geri çağrıyı sarmala, `ipcRenderer.on` olayını ham geçirme) [DOK https://www.electronjs.org/docs/latest/tutorial/security öneri 20]. Komut, argüman ve ortam yalnızca ana süreçte kurulur.

Alternatif (pty'siz, boru + akış JSON): `claude -p --input-format stream-json --output-format stream-json` (belgeli), `codex exec --json` (belgeli), `gemini -p -o stream-json` (belgeli). Derleme/yerel modül yok, ama izin istemleri, çok adımlı oturum, istemci başına ayrı JSON şeması ve her istemci için ayrı arayüz gerekir; Codex `exec` resume ile sohbet kısmen mümkün, Gemini'de çok turlu başsız oturum yönetimi bu oturumda doğrulanmadı [YOK].

Tek geliştirici için daha az riskli: gömülü gerçek terminal. Sebep: tek kod yolu (üç istemci aynı pty), istemcilerin kendi izin/oturum arayüzü hazır, şema bağımlılığı yok. Maliyet: yerel modül paketleme (en büyük risk Linux derlemesi ve macOS spawn-helper). Başsız yolun gizli maliyeti: istemci başına protokol ve izin akışı bakımı, hızla değişen bayraklar.

## 4. Güvenlik

Tehdit: renderer'da XSS olursa saldırgan `ai.write` ile pty'ye yazıp `claude`'a ya da kabuğa komut verebilir; claude'un kendi izin istemlerine de "y" yazabilir. Önlemler:
1. Yazma yolunu daraltma: renderer komut/argüman/ortam GÖNDEREMEZ; yalnız sabit bir istemci kimliği (enum) ve oturum içi veri. Ana süreçte `validateSender`: gönderen çerçevenin `origin`'i izinli listede olmalı [DOK Electron güvenlik, öneri 17]; oturum kimliği ana süreçte üretilen rastgele (crypto.randomUUID) ve yalnız ait olduğu pencereye bağlı.
2. Girdi kaynağı: `term.onData` olaylarından gelen veriyi kabul etme kuralı yapısal olarak uygulanamaz (preload'dan sahte olay üretilebilir); bunun yerine "kullanıcı etkinliği" doğrulaması (pencere odaklı, son `keydown` zamanı) yalnızca zayıf ek savunmadır. Asıl savunma XSS'i önlemek (madde 3).
3. XSS önleme: sıkı CSP (`script-src 'self'`, `object-src 'none'`), `innerHTML` yok, uzaktan içerik yok, `will-navigate` engelle, `setWindowOpenHandler` → `{action:'deny'}` [DOK Electron güvenlik, öneriler 7, 13, 14], `nodeIntegration:false`, `sandbox:true`, `contextIsolation:true` [DOK öneriler 3, 4].
4. Yapıştırma onayı: çok satırlı ya da `\n` içeren yapıştırmada uygulama onay diyaloğu; xterm.js bracketed paste kipine uyar, ama kaçış karakterlerini süzmek uygulamanın işi (ESC içeren yapıştırma, bracketed paste sonu dizisiyle atlatma örneği: https://openwall.com/lists/oss-security/2017/05/02/7 [terminal emülatörü sınıfı örneği, xterm.js'e özgü olduğu doğrulanmadı]).
5. Çıktı tarafı: xterm.js güvenlik kılavuzu, terminal verisinin güvenilmez olduğunu, bağlantıların ayrı bağlamda açılmasını, `innerHTML` ile eklenmemesini söyler (https://xtermjs.org/docs/guides/security/). Uygulama: `Terminal({ linkHandler })` ve web-links eklentisinde yalnız `http:`/`https:` şemasına izin ver, tıklamada URL'yi göster/onayla, `shell.openExternal` yalnızca ana süreçte doğrulanmış URL ile; `onTitleChange` verisini DOM'a yazma. Hâlihazırda Claude Code çıktısı güvenilmez web/dosya içeriği yansıtabilir.
6. Geçmişte xterm.js'te DCS yanıtı temizlenmediği için RCE açığı bulunmuş ve VS Code etkilenmişti (2019) (https://goteleport.com/blog/xterm-js-vulnerability-affects-vs-code-users/): xterm.js'i güncel tut (6.0.0) ve dosya/ayrıştırıcı kancalarını (custom parser hooks) eklemeyin.
7. İkinci katman: claude'un izin istemleri açık kalır (yalnız cadai araçları otomatik); `--dangerously-skip-permissions`/`bypassPermissions` yok.
8. VS Code yaklaşımı: terminal ayrı bir "pty host" sürecinde çalışır; ayrıntıları bu oturumda doğrulanmadı [YOK]. Benzer ayrım (pty'yi ayrı alt süreçte tutmak) ileri aşama seçeneği.
Kalıntı risk: Claude Code yüklü projedeki `CLAUDE.md`/hook'lar; çalışma dizinini uygulamanın kendi klasörüyle sınırla.

## 5. Öneri ve karşılaştırma

| | A. Gömülü terminal | B. Başsız sohbet | C. İkisi |
|---|---|---|---|
| Kod hacmi | Küçük (xterm + pty + 1 IPC) | Orta-büyük (UI, olay şeması, izin akışı) | En büyük |
| İzin istemleri | İstemcinin kendi TUI'si | Kendin çöz (SDK `canUseTool` / `--permission-prompt-tool`) | İkisi |
| Üç istemci | Aynı yol | Üç ayrı şema | Üç ayrı şema |
| Risk | Yerel modül paketleme, pty güvenliği | Protokol kayması, SDK kimlik doğrulama koşulu | Toplam |
| Kullanıcının abonelik/GLM ayarı | Aynen (kendi ikilisi) | CLI ile aynen; SDK ile API anahtarı | |

ÖNERİ: A. İlk sürümün en küçük sağlam kapsamı:
- "Yapay zekâ" paneli; istemci seçimi: Claude Code (otomatik bulma + elle yol), "özel komut". Codex/Gemini ikinci adım.
- Başlat/Durdur, yeniden boyutlandırma, tek aktif oturum, süreç çıkışında temizlik.
- Ana süreç komutu kurar; geçici `mcp.json` (kendi veri klasöründe), sabit `--allowedTools "mcp__cadai__*"`, kısa `--append-system-prompt`.
- Güvenlik temelleri: validateSender, CSP, link doğrulama, çok satırlı yapıştırma onayı.
- Paketleme: `asarUnpack` node-pty, `afterPack` chmod spawn-helper, Linux'ta derleme araçları notu.

### Doğrulanmış tam başlatma komutları (argüman dizisi olarak pty'ye verilir, kabuk yok)

Claude Code (bayrak adları [HELP] ile doğrulandı; `mcp.json` içeriği ve bayrak sırası çalıştırılarak denenmedi):
```
claude "<ilk mesaj>" --mcp-config <veriKlasörü>/cadai-mcp.json --allowedTools "mcp__cadai__*" --append-system-prompt "<kısa bağlam>"
```
`cadai-mcp.json` (şema [YOK: bu oturumda dokümandan alıntı alınmadı; `claude mcp add-json` stdio/SSE/HTTP/WS JSON'unu kabul ettiği HELP'te yazıyor]):
```
{"mcpServers":{"cadai":{"command":"uv","args":["run","--directory","<proje>/core","python","-m","cadai_core.mcp","--data-dir","<veriKlasörü>"]}}}
```
Opsiyonel: `--strict-mcp-config` (yalnız cadai görünsün istenirse), `-n "cadai"` (oturum adı).

Codex CLI (bu makinede doğrulanmadı; `-c` genel olarak belgeli, MCP için biçim topluluk örneğine dayanır):
```
codex "<ilk mesaj>" -c 'mcp_servers.cadai={command="uv",args=["run","--directory","<proje>/core","python","-m","cadai_core.mcp","--data-dir","<veriKlasörü>"]}' -c 'mcp_servers.cadai.default_tools_approval_mode="approve"'
```

Gemini CLI (bu makinede doğrulanmadı; MCP için bayrak yok, yapılandırma dosyası gerekir):
```
gemini -i "<ilk mesaj>" --allowed-mcp-server-names cadai
```
ve `cadai` sunucusu çalışma dizinindeki `.gemini/settings.json` içinde `{"mcpServers":{"cadai":{"command":"uv","args":[...],"trust":true}}}` ile tanımlanır (ya da `GEMINI_CLI_SYSTEM_SETTINGS_PATH` yöntemi, birleşme davranışı doğrulanmadı).

## Belirsizlikler / yapılacak ilk doğrulamalar
1. `--mcp-config` JSON şeması ve `--mcp-config` sunucusu için ek onay istemi çıkıp çıkmadığı (gerçek oturumda tek seferlik deneme).
2. Değişken sayılı bayrakların (`--mcp-config`, `--allowedTools`) ardından gelen konumsal istemin parse'ı; istemi öne almak güvenli varsayım.
3. Codex `-c mcp_servers...` ve Gemini geçici ayar yolu; ikisi de bu makinede kurulu olmadığı için denenmedi.
4. node-pty 1.1.0 + Electron 45 gerçek derleme/paketleme (özellikle Linux ve macOS spawn-helper izni); N-API çıkarımı doğrulanmadı.
5. GUI'den başlatılan Electron'da PATH eksikliği için resmi kaynak alınmadı (yaygın bilinen sorun); `uv` yolu da aynı şekilde çözülmeli.
6. VS Code'un pty host mimarisi ve xterm.js'in güncel (2024-2026) güvenlik duyuruları taranmadı.
7. Claude Code bayrakları hızlı değişiyor (2.1.334); uygulama `claude --version` ve `claude --help` ile özellik tespiti yapmalı.

## Kaynaklar
- https://code.claude.com/docs/en/cli-reference
- https://code.claude.com/docs/en/headless
- https://code.claude.com/docs/en/permissions
- https://code.claude.com/docs/en/mcp
- https://code.claude.com/docs/en/setup
- https://code.claude.com/docs/en/agent-sdk/overview
- https://code.claude.com/docs/en/agent-sdk/typescript
- https://learn.chatgpt.com/docs/developer-commands?surface=cli (Codex CLI referansı; developers.openai.com yönlendirmesi)
- https://learn.chatgpt.com/docs/extend/mcp?surface=cli (Codex MCP)
- https://zenn.dev/mizchi/articles/codex-mcp-config-settings ; https://github.com/openai/codex/issues/24135
- https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/cli-reference.md
- https://raw.githubusercontent.com/google-gemini/gemini-cli/main/docs/reference/configuration.md
- https://raw.githubusercontent.com/google-gemini/gemini-cli/main/docs/tools/mcp-server.md
- https://github.com/microsoft/node-pty
- https://www.electronjs.org/docs/latest/tutorial/security
- https://xtermjs.org/docs/guides/security/
- https://goteleport.com/blog/xterm-js-vulnerability-affects-vs-code-users/
- https://gitcode.com/OpenBMB/PilotDeck/blob/main/ui/scripts/fix-node-pty.js ; https://www.pkgstats.com/pkg:pty-daemon ; https://claudeissues.com/issue/92303-bug-claude-desktop-macos-still-bundles-darwin-x64-only-node-pty-triggers-rosetta
- https://openwall.com/lists/oss-security/2017/05/02/7
- Bu makinede: `claude --help`, `claude mcp --help`, `claude --version` (2.1.334), `which -a claude codex gemini`, `npm view`, `npm pack node-pty@1.1.0` (yalnız okuma).

# cadai-maker app

Electron + React + TypeScript desktop UI for the cadai factory line. Talks to the Python daemon
over HTTP + SSE (`../core/API.md`). Design: `design/` (read-only).

## Commands (pnpm 11, Node 24+)

```
pnpm install && pnpm exec install-electron   # deps + Electron binary
pnpm dev                                     # electron-vite dev (needs ../core/.venv)
pnpm build                                   # production bundle in out/
pnpm typecheck | pnpm lint | pnpm format
pnpm test                                    # Vitest: unit + component (+ mock-daemon integration)
pnpm e2e                                     # build + Playwright/Electron against the mock daemon
pnpm e2e:triangle                            # build + Electron + REAL daemon + REAL MCP server (needs ../core/.venv)
pnpm gen:types                               # regenerate wire types from core/contracts.py
./verify.sh                                  # everything above; exit 0 = green
```

## Layout

- `src/main` daemon process manager, `app://cadai` scheme, CSP, window hardening. `src/main/ai/` the AI terminal (pty owner, see below). `src/preload` narrow bridge: daemon state, restart, `pathForFile`, the two deliverable actions that take run and artifact ids only (see `src/main/deliverables.ts`), three for the "Gelişmiş: başka bir programdan bağlan" screen (`getMcpLaunch` read-only launch command resolved here, `openSource` a documentation page by id never a URL, `copyText`) and the AI terminal's `aiStatus / aiStart / aiWrite / aiResize / aiStop / onAiData / onAiExit / aiSaveCustomCommand / aiOpenLink`.
- `src/renderer/api` typed client, SSE parser and reconnecting stream. `state/` event-derived run state.
- `src/shared/contracts.gen.ts` generated from pydantic (`schema/contracts.schema.json`); a test checks it is current.
- `tests/mock-daemon` Node implementation of API.md with scripted scenarios (`failAt`, `askAt`, `waivable`, ...).

## Printing (stations 8 to 11)

- The slicer (OrcaSlicer) is installed by the app itself on first launch: `state/printService.ts` reads `GET /v1/print/status`,
  starts `POST /v1/print/slicer/update` when there is no active slicer and shows the progress in the status bar and in
  Ayarlar (`components/SlicerSetup.tsx`). Later launches check quietly and update in the background. `CADAI_SLICER_AUTO=off`
  (adds `?slicer=off`) switches the automatic install/update off; the e2e harnesses set it so no test downloads 100 MB.
- Wire types of the print documents (`PrintSetup`, `PrintabilityReport`, `SliceDoc`, `FeedbackReport`, `SlicerStatus`) are generated
  from pydantic like the rest; the tolerant readers are `state/printDocs.ts`. Endpoints that are plain dicts in the daemon are
  described in `src/renderer/api/types.ts`.
- Mock daemon: scenario `print: 1` switches the print side on (`tests/mock-daemon/print.mjs`; knobs `slicer`, `slicerFail`,
  `slicerNew`, `printFlow`, `setupSaved`, `badTemps`, `downloadMs`). `e2e/print.spec.ts` covers it; `e2e/triangle.spec.ts` T3 runs
  the whole print line against the real daemon and the shared OrcaSlicer test install (`CADAI_SLICER_TEST_HOME`).

## Daemon selection (env)

`CADAI_DAEMON_CMD` (JSON array, replaces the command), `CADAI_CORE_DIR`, `CADAI_DAEMON_PYTHON`,
`CADAI_DAEMON_ARGS` (JSON array of extra flags, e.g. `["--demo-stations"]`), `CADAI_DATA_DIR`.
Default: `core/.venv/bin/python -m cadai_core.daemon --parent-watch --idle-exit 600 --decision-key required`.

## An AI client (MCP) and the app on one daemon

Any MCP client works; nothing is specific to one AI. Same `CADAI_DATA_DIR` = same daemon: whoever starts it, the other attaches (a second start exits
with code 3 and prints the running daemon's handshake). The app starts its daemon with
`--parent-watch --idle-exit 600`: on quit it is **handed over, not killed**; it keeps running
while a job runs, an event stream is open or any client (the MCP server) talks to it, and exits
10 minutes after the last use. A daemon the app only attached to is never touched.

- Runs the AI client creates are found by polling `GET /v1/projects` (every 2 s, with the health check).
  Nothing open: the new run opens by itself. Another run open: a banner offers "Aç"; the view is
  never switched by force. Runs the app creates itself are not mistaken for the client's.
- Status bar: "Yapay zekâ bağlı (MCP)" from `GET /v1/clients` (the client's own name instead, when the daemon sends an optional `name`).
- Ayarlar tab > "Yapay zekâ bağlantıları": per-client, copy-ready commands filled with this machine's real core path (and the app's `CADAI_DATA_DIR` as `--data-dir`, so client and app share one core). Each client's syntax and official source with the date it was checked live in `src/shared/aiClients.ts`; the screen only shows text, it never edits a client's settings. Only that file may name a product (`tests/unit/neutralText.test.ts`); all other UI wording is in `src/renderer/state/agentText.ts`.
- The last viewed project/run is remembered (renderer `localStorage`, key `cadai.lastView`) and
  restored when it still exists; otherwise the latest project, or the empty state.
- A daemon that stops answering (3 failed health polls) shows the "Yeniden başlat" button, also
  for a daemon the app did not start; the run it left mid-station comes back as `interrupted`.
- Accepting a failed check (waive) exists only in the app; the MCP server has no such tool.
- `e2e/triangle.spec.ts` (S1-S9) drives the MCP server through `tests/mcp-driver/driver.py`.

### The user's decisions and the decision key (threat model)

Approving the summary, accepting a failed check, confirming a print setup, calibration, the run options, the settings
and the folders the AI may read are the USER's decisions (`core/src/cadai_core/daemon/user_decisions.py`). The app starts
its daemon with `--decision-key required`: the daemon makes a second secret and prints it only in the stdout handshake
to the process that started it, never in `daemon.json`. The key therefore lives in the **main process memory only**
(`DaemonManager`): not on disk, not in a log, not in the state sent to the renderer, not in the environment or arguments
of the AI session, not in the MCP launch hint (`tests/unit/decisionKeyContainment.test.ts`).

- **Who sends decisions.** The renderer keeps talking to the daemon directly with the token for everything else, but the
  user's decisions (`src/shared/decisionRoutes.ts`: answers, waive, settings, allowed folders, print setup, calibration,
  run options, slicer update, and the `inputs` of files the user dragged in) go through the preload bridge
  `decide()` to the main process, which checks the sender (our own page on `app://cadai`), accepts only those routes,
  adds `X-Cadai-Decision-Key` and returns the daemon's reply with any secret scrubbed (`src/main/decisionProxy.ts`).
  Chosen over giving the key to the renderer (the renderer shows terminal output of an AI program, so it should hold
  nothing that approves for the user) and over routing every call through the main process (a much bigger change).
- **What the key protects against.** An AI client that drives the line through MCP or plain HTTP (it can read the token in
  the door file) cannot approve its own summary, accept its own failed check or widen the folders it may read:
  without the key those calls are `403 decision_key_required`.
- **What it does NOT protect against.** A malicious program running as the same user that can read the main process
  memory (a debugger, `ptrace`, a memory dump) gets the key too, and so does one that can drive the app's own window.
  It is a guard against an over-eager AI client, not a sandbox.
- **A daemon the app did not start** (an AI client started it first) has no key for the app. When the app finds one and
  no job runs (no running run, no slicer installation) it stops it politely (SIGTERM; runs are on disk) and starts its
  own. While a job runs it leaves it alone, attaches, shows "Karar vermek için arka plan hizmetinin yeniden
  başlatılması gerekiyor..." with a "Şimdi yeniden başlat" button, keeps the decision buttons passive (daemon in
  `required` mode) and looks again every 5 s: once the job is done it replaces the daemon by itself. Older daemons that report no
  `decision_key` setting are left alone.

## The AI inside the app (embedded terminal)

One place, no second window: the "Yapay zekâ" button in the top bar opens a drawer under the main area. Before a
session it asks "Ne yapmak istiyorsun?" and starts the AI program with that as its first message; while it runs
the drawer is a real terminal (xterm.js) with a status bar, "Durdur" and "Yeniden başlat". The line's own question
form keeps working beside it. Closing the drawer does not stop the session.

- **Main process** (`src/main/ai/`): `AiSessionManager` owns the one pty (`node-pty`): start, resize, stop (hang-up,
  then terminate, then kill, always on the whole process group), a 128 KB replay buffer, one session at a time, and
  everything is stopped before the app quits. `AiService` finds the program, checks its `--help`, writes the
  MCP file and builds the launch. The renderer never sends a command, an argument or an environment: only a client id
  (`claude-code` or `custom`), an optional first message (cleaned, at most 4000 characters) and keystrokes for the
  live session id.
- **Launch** (no shell, an argument array): `[first message] --mcp-config <data>/ai/cadai-mcp.json --allowedTools
"mcp__cadai__*" --append-system-prompt <short English context>`. The first message goes before the flags because
  `--mcp-config` and `--allowedTools` take a variable number of values; a message that starts with `-` goes after `--`.
  A flag the installed version's `--help` does not list is left out and the panel says so. "Yalın kip"
  (Ayarlar, default on) adds `--strict-mcp-config` (only the app's MCP server is loaded) and `--disable-slash-commands`
  (no skills), so the base context that is re-read on every tool call stays small; `CADAI_AI_STRICT_MCP=0` is the same
  switch from outside. Login and model routing are untouched (no `--bare`, `--setting-sources`, `--settings`).

  **"It is your turn."** When the line hands the turn to the AI after something the USER did in the app (an answer, a
  retry, a re-run, an accepted check; derived from the event log: `run_invalidated.reason` / `station_waived`), the
  renderer polls `aiActivity` and asks `aiNudge {runId, manual}`; the main process types ONE fixed English line
  (`[cadai app] It is your turn again on run <id>: ...`) and then Enter, only when the AI is idle (silent 4 s, its
  input box is on screen, no question is on screen; see "Is it idle?" below) and the user has not typed for 3 s. At most 3 nudges per handoff (gaps 60 s, 180 s), then the
  Dock says "Yapay zekâ yanıt vermiyor." with "Devam ettir" and "Yapay zekâyı yeniden başlat". Switch: Ayarlar. Timing is
  overridable for tests: `CADAI_AI_IDLE_MS`, `CADAI_AI_TYPING_MS`, `CADAI_AI_NUDGE_GAPS_MS`, `CADAI_AI_STALE_MS`.
  With an open run the first message starts with `[cadai app] Continue run <id> in project <id>; do not create a new run.` The working directory is
  the platform cache folder `cadai-maker/ai-workspace` (macOS `~/Library/Caches`, Windows `%LOCALAPPDATA%`, Linux
  `$XDG_CACHE_HOME` or `~/.cache`; empty, owned by the app, `CADAI_AI_WORKSPACE` overrides it for tests), NOT under the
  data folder, and the data folder is never opened to the program (no `--add-dir`). The environment is the user's own (login, model routing); only the
  marks of a PARENT session (`CLAUDECODE`, `CLAUDE_CODE_SESSION*` ...) and Electron's switches are dropped, `TERM` is
  `xterm-256color`, and the daemon token is never in it. Nothing is written to the user's own settings files.

- **Is it idle? (`src/main/ai/idle.ts`, `screen.ts`)** The raw output of a terminal program is not its screen (it
  redraws with cursor moves; after a reply the last bytes do not even contain the input box), so the main process feeds
  the output to a hidden terminal emulator (`@xterm/headless`) and reads the VISIBLE ROWS. Rules, in this order, and
  whenever unsure the answer is "not idle" (a wrong "busy" only delays a nudge, a wrong "idle" could answer a question):
  1. **`dialog`** (a question is on screen): a selection cursor on a numbered option (`❯ 1. Yes`), "Esc to cancel",
     "Enter to confirm", "(y/n)", "Yes, and don't ask again", numbered "Yes"/"No" options, two or more numbered options,
     or the phrases "Do you want to", "Do you trust", "Would you like to" below the input box. The app then writes
     NOTHING (neither by itself nor with "Devam ettir"); the panel, the Dock and the top bar say "Yapay zekâ senden bir
     onay bekliyor: terminale bak". "Trust this folder" is explained as the app's own working folder.
  2. **`working`**: the input box is on screen and a busy mark ("esc to interrupt", also without spaces) is in the
     footer or on the spinner line right above the box.
  3. **`ready`** (only this can become `idle`, after 4 s of silence): the input box (a rule, a `❯` line, a rule) is on
     screen, and none of the above.
  4. anything else (start-up screens, unknown screens) is `unknown`, treated as busy.
     Before the first byte the screen is read again; the text goes in as a **bracketed paste** (`ESC[200~ ... ESC[201~`)
     when the program turned that mode on (`ESC[?2004h`; real Claude Code 2.1.334 does, verified on a captured session),
     so its content is never read as key presses (digits as menu shortcuts); after a short pause the screen is read ONCE
     MORE and Enter is pressed only if it is still `ready` and the user did not type meanwhile; otherwise Enter is not
     pressed and the typed text is taken back out of the input box (Ctrl+U). The classifier was written against captured
     Claude Code 2.1.334 screens (`tests/fixtures/ai-screen/`) for the empty box, the working frames and the screen after
     a reply; the question screens in its tests are hand-built, because no real permission screen was captured.
- **MCP file**: `<data>/ai/cadai-mcp.json` (0600) holds `{"mcpServers":{"cadai":{command,args}}}` from the SAME resolution
  as `getMcpLaunch` (same core, same `--data-dir`), with `uv` as an absolute path when it was found.
- **Finding the program**: `CADAI_AI_BIN` (authoritative when set), PATH, the login shell's `command -v` (a Dock-started
  app has a minimal PATH), then `~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`, `~/.npm-global/bin`, `~/.claude/local`
  (Windows: `%USERPROFILE%\.local\bin`, `%APPDATA%\npm`, WinGet links). Not found = a state with a link to the install page.
- **Custom command**: the renderer can only propose a line; the main process splits it into words and shows the
  program and EVERY argument on a line of its own, in quotes, spaces drawn as `␣`, in a NATIVE dialog ("Bu komut bu
  bilgisayarda çalıştırılacak: ... Kaydet?"). More than 24 arguments, more than 2000 characters, any control character
  (tab included), no-break/zero-width/direction characters are REFUSED (never cut off); the dialog opens at most once per
  10 s. It saves it to `<data>/ai/custom-command.json` (0600) only on "Kaydet".
  It is split into words without any shell interpretation (`;`, `&&`, `$()` and backticks stay plain characters) and
  `{mcp_config}` is replaced by the MCP file's path. The renderer can only say "start the saved one".
- **Security**: every AI IPC call checks that the sender is the main window's top-level frame on `app://cadai`;
  `aiWrite` accepts only the live session's own random id, at most 16384 characters per call (the renderer splits a
  larger paste) and 400000 characters per 10 s; resize is range-checked. In the
  terminal: no title or clipboard escape sequences are honoured (no clipboard add-on, titles are never read), links
  open only if they are http(s) and only after a native confirmation in the main process, a multi-line paste asks
  first and escape characters are stripped from pasted text, `screenReaderMode` is on.
- **Threat model of the AI terminal.** The AI program is a trusted helper of the user, not a sandbox. (1) A compromised
  renderer cannot choose the text the app types (only a run id, and the line is fixed), but anything that can type into
  the terminal can type into the program: if the program runs in an "approve everything" mode (footer "auto mode on",
  "bypass permissions on"), what reaches it runs without a question. That is unavoidable, so Ayarlar and the start
  guide say it in one sentence, and the panel shows a calm note ("... onay sormadan çalışıyor") when the footer
  words are seen (a guess from screen text: information only, never a gate). (2) The app never answers a question of the
  program: a question on screen (`dialog`) stops every write. (3) The program runs as the same user, so it can read
  the daemon's door file (`<data>/daemon.json`, with the token) through its shell tool. Starting it OUTSIDE the data
  folder, and not passing the data folder as a working directory, only avoids accidental access; it does not hide the
  token. What it cannot get from the door file is the decision key (see "The user's decisions and the decision key"):
  it cannot take the user's decisions, but a program that reads the app's memory still could. (4) A custom command is a program the user chooses: it is shown argument by argument and confirmed natively.
- **Keyboard**: the terminal swallows most keys; `F6` (next region) and `Ctrl+Shift+Esc` (to the panel title) always leave it,
  and the way out is written under the terminal. The drawer's top edge is a draggable, keyboard-operable separator.
- Codex and Gemini CLI: starting them with a per-session MCP file could not be verified (research 09), so the panel only
  says "yakında"; they connect through the advanced screen in Ayarlar.

### node-pty packaging notes (verified on macOS arm64, Electron 45.5.0, node-pty 1.1.0)

- node-pty 1.1.0 ships prebuilds for darwin-arm64/x64 and win32-x64/arm64 and is N-API based: it loads in Electron 45
  (ABI 150) with **no** `@electron/rebuild` and no compile step. pnpm 11 needs `allowBuilds: node-pty: true` in
  `pnpm-workspace.yaml` only so that the package's own scripts are not reported as ignored; nothing is compiled.
- **`spawn-helper` has no execute bit** in the package (mode 0644): every spawn then fails with `posix_spawnp failed`.
  `scripts/fix-node-pty.mjs` (the `postinstall` script) repairs it after install and `src/main/ai/ptyHelper.ts`
  repairs it at runtime. A packaged app must do the same in `afterPack` (`chmod 755` on both `darwin-arm64` and
  `darwin-x64` helpers, then sign them).
- electron-builder: `asarUnpack: ["**/node_modules/node-pty/**"]` (the helper and `.node` files must be real files;
  node-pty already rewrites `app.asar` to `app.asar.unpacked` when it looks for the helper).
- Windows uses ConPTY (`conpty.dll`, `OpenConsole.exe` ship in the prebuilds; Windows 10 1809 or newer). A `.cmd` shim
  (npm-installed CLIs) cannot be started by node-pty directly: wrap it with `cmd.exe /c` or use the real `.exe`.
- Linux has no prebuilds: `node-gyp rebuild` runs at install (build-essential and python needed), or
  `electron-rebuild -f -w node-pty` when packaging.
- Tests never start the real AI program: `tests/fake-ai/fake-ai.mjs` is a stand-in (`CADAI_AI_BIN`); `e2e/ai.spec.ts` drives it
  through the real pty and xterm. `pnpm e2e:triangle` runs it with the REAL daemon and a REAL MCP client.

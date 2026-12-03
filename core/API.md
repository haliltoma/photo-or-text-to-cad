# cadai daemon — HTTP + SSE contract (v1)

Single source of truth for the daemon (task 1.3), the MCP layer (1.4) and the UI (1.6).
JSON bodies are the pydantic models in `cadai_core/contracts.py`, serialised with
`model_dump(mode="json")`. Do not invent fields; if something is missing, report it.

## Process and discovery

- The daemon binds `127.0.0.1` on a free port and generates a random token (32+ bytes, urlsafe).
- On start it prints exactly one JSON line to stdout: `{"port": int, "token": str, "pid": int, "version": str}`.
- It also writes the same object to the **gate file** `<data_dir>/daemon.json` (mode `0600`,
  atomic write) and removes it on clean exit. Other clients (the MCP shim) discover a running
  daemon through this file and verify it with `GET /v1/health` before use; a stale file
  (dead pid or failed health) is ignored and replaced.
- `data_dir` defaults to the platform user-data directory for `cadai-maker` and is overridable
  with `--data-dir` / `CADAI_DATA_DIR`. Projects live in `<data_dir>/projects`.
- `--dev-origin <origin>` (repeatable) adds a development origin to the allow-list.
- Flags: `--data-dir`, `--port` (default 0 = free port), `--parent-watch` (exit when stdin
  reaches EOF; used when the UI owns the daemon), `--demo-stations` (register scripted fake
  stations; phase 1 only).
- `--idle-exit <seconds>`: the daemon exits by itself once it has been unused for that long
  (no line job running, no event stream open, no request at all). With `--parent-watch`, the
  parent closing then no longer stops the daemon at once: it only starts this clock, so a
  daemon that another client (the MCP server) still uses survives the UI. A living parent
  never counts as idle. Without `--idle-exit`, `--parent-watch` behaves as before (stdin EOF
  stops the daemon). The UI and the MCP server both start daemons with `--idle-exit 600`.
- `--client-ttl <seconds>` (default 20): how long an MCP client counts as connected after its
  last request (see `GET /v1/clients`).
- Only one daemon per `data_dir`: a second start that finds a healthy gate file exits with
  code 3 after printing the existing daemon's JSON line.

## Security (every request)

1. `Host` must be `127.0.0.1:<port>` or `localhost:<port>` → otherwise `403`.
2. `Origin`, when present, must be in the allow-list (`app://cadai`; plus
   `http://localhost:<vite-port>` only when started with `--dev-origin`) → otherwise `403`.
   Requests without `Origin` (CLI, MCP shim) are allowed.
3. `Authorization: Bearer <token>` must match (constant-time compare) → otherwise `401`.
   The token never appears in a URL.
4. CORS: reflect only allow-listed origins; allow `Authorization`, `Content-Type`,
   `Last-Event-ID`.
5. File access is confined to `data_dir`; artifact content is served by artifact id only.

`GET /v1/health` requires 1 and 2 but not the token and returns no secrets.

## Errors

`{"error": {"code": str, "message": str, "hint": str | null}}`

| HTTP | code | when |
|---|---|---|
| 400 | `invalid_request` | body failed validation; `hint` names the field and gives an example |
| 401 | `unauthorized` | missing/wrong token |
| 403 | `forbidden` | Host/Origin rejected |
| 404 | `not_found` | unknown project/run/artifact |
| 409 | `conflict` | action not valid in the run's state (e.g. retry on a completed run); `hint` says what is valid |
| 429 | `attempt_limit` | `max_attempts_per_station` reached |
| 500 | `internal` | unexpected; message is safe to show |

## Endpoints

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/v1/health` | – | `{"status":"ok","version":str,"schema_version":int,"ready":bool}` (`ready` = heavy libraries loaded) |
| GET | `/v1/clients` | – | `{"clients":[{"kind":"mcp","connected":bool,"last_seen_at":ISO-8601}]}`: client kinds seen so far; `connected` = seen within `--client-ttl`. A request counts as `mcp` only with a valid token and the header `X-Cadai-Client: mcp` (the MCP server sets it on every request and sends a heartbeat every 5 s while its session lives). Other requests (the UI) are not listed. Never contains a token. |
| GET | `/v1/projects` | – | `{"projects":[Project]}` |
| POST | `/v1/projects` | `{"name":str}` | `Project` (201) |
| GET | `/v1/projects/{pid}` | – | `Project` |
| POST | `/v1/projects/{pid}/runs` | – | `Run` (201, status `idle`) |
| GET | `/v1/runs/{rid}` | – | `Run` |
| GET | `/v1/runs/{rid}/summary` | – | `RunSummary` (below) |
| POST | `/v1/runs/{rid}/inputs` | `{"kind":"text","text":str}` or `{"kind":"image"\|"file","path":str}` | `{"input_id":str}` (201). `path` is an absolute local path; the daemon copies the file into the run directory. Allowed only while station `intake` has not passed. |
| POST | `/v1/runs/{rid}/advance` | – | `Accepted` (202) |
| POST | `/v1/runs/{rid}/retry` | `{"station": StationId \| null}` | `Accepted` (202) |
| POST | `/v1/runs/{rid}/rerun` | `{"station": StationId}` | `Accepted` (202) |
| POST | `/v1/runs/{rid}/answers` | `{"answers": {question_id: str}}` | `Accepted` (202) |
| POST | `/v1/runs/{rid}/submissions` | `{"station": StationId, "work_id": str, "content": str}` (content ≤ 1 MiB, UTF-8) | `{"submission_id": str, "revision": int}` (201). Stores AI-supplied work (engine rule R12). Never advances. `409` while the run is `running`, `completed` or `cancelled`. |
| POST | `/v1/runs/{rid}/waive` | `{"station": StationId, "check_ids": [str], "reason": str}` | `Run`. Records the user's acceptance of blocking, `waivable` checks (engine rule R11). Does not advance: the client calls `/advance` next. `409` if the run is not halted at that station by a failed gate; `400` if a check is unknown, not blocking or not waivable. **UI only: never exposed as an MCP tool.** |
| POST | `/v1/runs/{rid}/cancel` | – | `Run` |
| GET | `/v1/runs/{rid}/events` | – | SSE stream (below) |
| GET | `/v1/runs/{rid}/artifacts` | query `kind`, `station`, `current=true` | `{"artifacts":[Artifact]}` |
| GET | `/v1/runs/{rid}/artifacts/{aid}/content` | – | file bytes, correct `Content-Type`, `ETag` = sha256 |

`Accepted` = `{"run_id": str, "revision": int, "status": RunStatus}` — the state at the moment
the work was queued. Line work runs in a worker (never on the event loop); progress and the
final state arrive as events. A second mutating call while the run is `running` → `409`.

`RunSummary` (compact; this is what the AI gets by default):

```json
{
  "run_id": "…", "project_id": "…", "status": "halted", "revision": 12, "route": "parametric",
  "halted_at": "numeric_verify",
  "stations": [{"id": "intake", "status": "passed", "attempts": 1}, "…"],
  "blocking": {
    "station": "numeric_verify", "attempt": 2, "summary": "…",
    "checks": [{"id": "hole.2.position", "status": "failed", "expected": "…", "actual": "…",
                "message": "…", "fix_hint": "…"}],
    "questions": [], "error": null
  }
}
```

Each blocking check also carries `"fix_station"` (where the fix belongs, or `null`) and
`"waivable"`. A station entry carries `"waived": n` when its status is `passed_waived`.

When the run is `waiting_agent`, `blocking.work` lists what the AI must hand in:
`[{"id": str, "kind": WorkKind, "instructions": str}]` (empty otherwise).

`blocking` is `null` unless the run is `halted`, `waiting_user` or `waiting_agent`. It lists only the blocking
checks of the current attempt, never the passing ones.

## Events (SSE)

- `GET /v1/runs/{rid}/events` with `Accept: text/event-stream`. Read with `fetch` +
  `ReadableStream` (EventSource cannot send the Authorization header).
- Each message: `id: <seq>`, `event: <EventType>`, `data: <Event JSON>`.
- Replay: `Last-Event-ID: <seq>` (or `?after=<seq>`) replays persisted events with a larger
  `seq` first, then continues live. No gaps, no duplicates, strictly increasing `seq`.
- A comment line `: ping` is sent every 15 s.
- Events are persisted before they are sent.

## MCP tools (phase 1)

Two tools; names and shapes are stable for the whole session. Results are short text plus
the JSON below; files never travel inline.

| Tool | Arguments | Result |
|---|---|---|
| `project` | `action`: `list` \| `create` \| `get` \| `new_run`; `name?`, `project_id?` | `Project` summary (id, name, run count) or new `run_id` |
| `line` | `action`: `status` \| `add_input` \| `advance` \| `retry` \| `rerun` \| `answer` \| `submit` \| `cancel` \| `wait`; `run_id`; `station?`; `answers?`; `input?` (`{kind,text\|path}`); `work_id?` and `content?` (submit only); `timeout_s?` (wait only, default 60, max 300); `detail?`: `summary` (default) \| `full` | `RunSummary`; with `detail: "full"` the complete `Run` |

`submit` hands in work a station asked for (`blocking.work`) or a corrected version before a
`rerun`; it never advances, so follow it with `advance` or `rerun`.

**Input files from the AI.** `add_input` with a `path` is how the AI points at a user's file,
so the daemon restricts it. The extension must be on the allow-list (images: png, jpg, jpeg,
webp, heic, gif, bmp, tif, tiff; files: stl, step, stp, 3mf, obj, ply, glb, dxf, svg, pdf, txt,
md, json, csv), the file must be a regular file of at most 200 MiB, images must match their type
by content. Two callers, two rules:

- the AI (`X-Cadai-Client: mcp`): only inside the user's document folders (`Desktop`,
  `Documents`, `Downloads`, `Pictures`; on Windows also under `OneDrive*`, on Linux the XDG
  folders) and the folders the user allowed (`/v1/settings/allowed-folders`, flag
  `--allowed-input-dir` for tests); anything else is `400` with the hint "ask the user to drag the
  file into the app window". The real path after symbolic links must be inside as well. A text
  file (`json`, `txt`, `md`, `csv`) with an open secret (private key block, `"token"`,
  `"api_key"`, `password`... fields, known token shapes) is refused.
- the user's own picks (the app, no MCP header; with `--decision-key required`: the request with
  the key): no folder rule, since the user chose the file.

For BOTH: any hidden component (a name starting with `.`) below the home directory, `Library/`
and `AppData/`, any path component starting with `.env`, and the daemon's own `data_dir` are
refused (also by real path). The preview of a text input is withheld (`422`) when it holds an
open secret.

`wait` blocks until the run leaves `running` (or the timeout passes) and returns the summary,
so the AI does not poll. Tool errors return `isError: true` with the error's `message` and
`hint`. The MCP layer is a thin client of this HTTP API: it holds no state of its own.

## Additions since v1 (all implemented)

- `GET /v1/projects` also returns `"corrupt": [{"kind": "project"|"run", "id": str, "reason": str}]`.
  A corrupt project or run is skipped at start-up, never silently repaired; accessing it
  returns `422` with code `corrupt` and a hint. A torn last line of `events.jsonl` (crash) is
  trimmed; damage in the middle of a log is corruption.
- `POST /v1/runs/{rid}/cancel` returns at once. If a station is running, the summary shows
  `"cancelling": true` until the station returns; its result is discarded and the attempt is
  recorded with `error: "cancelled"`.
- `submission_added` event payload: `{"work_id", "kind", "size_bytes", "artifact_id", "version"}`.
  A submission bumps `revision` by one and changes no station.
- In `waiting_agent`, `/advance` retries the waiting station; `/retry` answers `409`.
- `/inputs` refusals use `400 invalid_request` with a hint; the 200 MiB limit is the default
  and can be lowered with `--max-input-mb`.
- `GET /v1/clients` → `{"clients": [{"kind": "mcp", "connected": bool, "last_seen_at": str}]}`.
  The MCP layer sends `X-Cadai-Client: mcp` (counted only with a valid token).
- `RunSummary.stations[]` also carries `gate_attempts` (attempts whose gate was evaluated) and
  `failed_gates`; waiting rounds are attempts but not failures.
- `DesignBrief.Hole.position_from` (optional): names of the parameters a hole position
  depends on; used to detect stale positions when the user changes a value.
- Daemon flags: `--idle-exit <s>`, `--client-ttl <s>`, `--dev-origin <origin>`,
  `--demo-fail-at/-ask-at/-waive-at/-work-at <station>`, `--demo-delay <s>`.

## MCP tools (phase 2 additions)

Still two tools. New actions:

| Tool | Action | Arguments | Result |
|---|---|---|---|
| `project` | `guide` | `topic`: `brief` \| `model_source` \| `visual_verdict` \| `workflow` | The compact authoring guide for that kind of work (text, at most ~3000 characters each). Loaded on demand so the tool definitions stay small. |
| `line` | `view` | `run_id`, `artifact_id` | For a `render` artifact: the image itself (PNG, longest side ≤ 1092 px) plus one line of text. For text artifacts (`report`, `design_brief`, `cad_source`, `log`): the text, truncated at 6000 characters with a note. Other kinds: metadata only (path, size, sha256), never bytes. |
| `line` | `artifacts` | `run_id`, `station?`, `kind?` | Current artifacts as one line each: id, kind, station, size. |

Work requests name the artifact ids the AI should look at, so `artifacts` is rarely needed.

## Additions (evaluation round 3, 2.8-F4)

- `GET /v1/clients` rows may carry `name` and `version` (both optional): the connected AI client's
  own `clientInfo.name` / `clientInfo.version` from its MCP `initialize`, with a known name in
  words a person says (`claude-code` -> "Claude Code", `codex` -> "Codex", ...; an unknown name
  as it is). The MCP server sends them as `X-Cadai-Client-Name` / `X-Cadai-Client-Version` with
  the existing `X-Cadai-Client: mcp` header. They count only with a valid token; the daemon keeps
  printable characters only, at most 64 of them, never trusts the header, and logs it escaped.
  A request without a name keeps the last one. A UI that ignores the fields is unaffected.
- `DesignBrief.expectations.slots[]` (`Slot`) gains `shape: "oblong" | "rect"` (default
  `"oblong"`, so every older brief reads as before) and `corner_radius` (a `Dim`, rect only).
  A `rect` slot is a vent window or pocket with flat ends and plane walls: `position` + `direction`
  (long side) + `length` (>= `width`) + `axis`; no `centers`.
- Numeric checks keep their ids for a rect slot (`slot.<id>.width|length|position|direction|
  through|depth`) plus `slot.<id>.corner_radius` when given. Where the B-rep does not show a cut's
  ends (an inclined or curved wall) the position, depth and through checks are `not_checked` and
  not required.
- `backends.api.Feature` gains `shape` and `corner_radius_mm` and new kinds: `rect_slot` /
  `rect_slot_alt` (width = `2 * radius_mm`, `length_mm`, `direction`, `entry`, `inward`, `through`,
  `hole_depth_mm`; the last four are null when the ends are not square to the cut) and
  `sphere_pit` / `sphere_bump` (one per spherical surface, `radius_mm`, no axis). A hole whose
  mouth is on an inner face (a post top inside a shell) now enters on that face.
- Visual checklist: a general item `other_features` (features the summary or the user's text name
  that no structured expectation covers, and repeated B-rep families such as spherical dimples);
  hole groups `holes_radial_<x|y|z>` (three or more holes square to a coordinate axis, aimed at
  it) next to `holes_<dir>` and `holes_oblique*` (real tilts only); `slot_count` reads "Yuva
  sayısı" for rect slots; a blind hole's item points to its section view first.
- The approval card (a `Question` text of the analysis station) groups look-alike holes and slots
  into one line each, never cuts a line, and ends with where the full list is. The full text is
  the `brief.md` report artifact, now attached already while the user is asked to approve; it
  never shortens anything.

## Additions (phase 3: printing, stations 8 to 11)

### Endpoints (all need the token, Host and Origin checks; `PUT` is allowed by CORS)

A profile id is the text `vendor/name` (vendors never contain a slash). Without a print
environment every `/v1/print/*` route answers `503 unavailable`.

| Endpoint | Meaning |
|---|---|
| `GET /v1/print/status[?check=true]` | `{ready, slicer: SlicerStatus (active, previous, installed[], last_smoke, last_activation_error, warnings), update: {checked, update_available, latest, error, at}, update_job: {state: idle\|running\|done\|failed, message, progress 0..1\|null, started_at, finished_at, result}}`. `check=true` asks GitHub now; a plain call never touches the network. The daemon checks once in the background at start (`--no-update-check` turns it off). |
| `POST /v1/print/slicer/update` | `202 {"state":"running"}`: download + checksum + smoke test + activate, on a worker. Follow it in `/status` (`update_job.progress` is the download share). A failed update keeps the previous version (`result.ok=false`, message says so). `409` while one runs. |
| `GET /v1/print/profiles?kind=machine\|filament\|process&q=&vendor=&machine=&process=&limit=` | Search (`limit` 1..100, default 20). With `machine=vendor/name` only filament/process profiles that fit it are listed; each item has `compat`: `yes`, `unknown` (the slicer decides) or null (no machine given). `409 slicer_not_ready` when no slicer is active. |
| `GET /v1/print/profiles/resolve?machine=&filament=&process=` | Summary values per profile; `limits` (`PrinterLimits`) when machine and process are given; `compat` when all three are. |
| `GET /v1/print/setup` / `PUT /v1/print/setup` | The app-wide default `PrintSetup`: `{"setup": {...}\|null}`. `PUT` body: `{machine:{vendor,name}, filament, process, bed_type, confirmed=false, note?}`. Profiles are validated when a slicer is ready. `confirmed=true` from a client that sends `X-Cadai-Client: mcp` is `403`. A damaged file is `422 corrupt`. |
| `GET /v1/print/calibration?machine=&filament=` / `PUT /v1/print/calibration` | `{calibration, stored}`; unmeasured defaults when nothing is stored. `PUT` body: `{machine, filament, max_overhang_deg, max_bridge_mm, min_clearance_mm, hole_shrink_mm, measured}`; The MCP client may not write calibration (`403`); values of an unmeasured calibration are ignored (defaults 45 deg, 10 mm, 0.3 mm, 0) and the bounds are 30-60 deg, 5-50 mm, 0.1-1.0 mm, +-0.5 mm. |
| `GET\|PUT /v1/runs/{rid}/options` | `{"print": bool}` (default true). `print=false`: stations 8 to 10 are skipped with `skipped_reason: "Kullanıcı yalnızca model istedi"`. Stored as a submission (`printability/options`), so it is valid while the run is idle, halted or waiting; change it, then `rerun` printability. |

Files: `<data>/print/setup.json`, `<data>/print/calibration/<key>.json`. The slicer lives in
`--slicer-home` (default: the data directory). `--printability-analyzer MODULE:FUNCTION` is for tests.

### Questions and work (ids the app needs)

- `print_setup_<8 hex>` (printability): the setup card, option `Onayla`; asked in EVERY run (the
  title says "Geçen seferki baskı kurulumu (onaylanmış)" or "Önerilen baskı kurulumu (henüz
  onaylanmadı)"). Any other reply goes back to the AI. The id changes with the setup.
- `printability.orientation`: asked once when two fitting orientations score within 10% or the
  brief has `intent.orientation_notes`; options `1. <label>` ...; answer with the option.
- `feedback.r<N>.<hash>`: ONE question after slicing: summary, numbered suggestions, options
  `Böyle bas` / `Önerileri uygula: 1, 3` / `Durdur` (after three applied rounds only the first
  and last). Free text halts with check `feedback.note`.
- Work `print_setup` (kind `other`, station printability): nothing to submit; the AI asks the
  user, proposes with MCP `print_setup`, then `advance`.
- After `Önerileri uygula` the gate fails with check `feedback.rerun` (`fix_station`: slice for
  settings, printability for orientation, build for a design change); `rerun` that station.
  The decision record is check `feedback.decision`, `actual = {decision, round, offered[],
  accepted[{id, kind, title, change}], build_attempts}`; a setting suggestion's `change` may
  carry `also: {key: value}` (a brim needs `brim_type` and `brim_width`).

### Artifacts

| Station | `meta.role` | File |
|---|---|---|
| printability | `printability` (meta: `rpy_deg`, `orientation`, `overrides`) | `printability.json` (`PrintabilityReport`) |
| | `printability_md`, `printability_heatmap`, `print_setup` | `printability.md`, `printability_heatmap.json` (`{orientation, findings[{id,kind,severity,message,regions[]}]}`, regions in the oriented model's mm), `print_setup.json` (the confirmed copy) |
| slice | kind `gcode` (meta: `stl_sha256`, `verified`), kind `3mf` (`slice_project`) | the G-code and the project |
| | `slice` (meta: `overrides`), `slice_md` | `slice.json` (`SliceDoc`: `SliceReport`, profile names, applied overrides and reasons, `orientation_rpy_deg`, `stl_sha256`, `gcode_sha256`, `verified`, `mismatches[]`), `slice.md` |
| feedback | `feedback`, `feedback_md` | `feedback.json` (`FeedbackReport`), `feedback.md` |
| deliver | `delivery`, `delivery_md` | `delivery.json` gains `print` (`{status: sliced\|skipped, machine, filament, process, time, filament, overrides[{key,value,reason}], verification, feedback{accepted[], not_accepted[]}}`); `deliverables/` gains `<name>.gcode`, `<name>_project.3mf`, `<name>_slice_report.md`. New check `deliver.gcode`. |

Slice checks: `slice.ok`, `slice.verify` or one `slice.verify.<key>` per mismatch (expected,
actual; never waivable), `slice.gcode.volume`, `slice.layers`, `slice.filament`, `slice.support`.
The orientation sent to the slicer is `Rz·Ry·Rx` about the model origin, then dropped to Z=0
(proved against the printability library by `tests/stations/test_print_real_analyzer.py`).

### MCP (the `project` tool; still two tools)

| Action | Arguments | Result |
|---|---|---|
| `printers` | `kind` (machine\|filament\|process), `name?` (search text), `machine?` (`vendor/name`: only compatible filament/process) | One line per profile as `vendor/name`; `[compatibility unknown: ...]` marks `unknown`. At most 15. |
| `print_setup` | none: show; `machine`, `filament`, `process` (all three), `bed_type?`: PROPOSE | The proposal is always `confirmed=false`; there is no argument that confirms. |
| `guide` | `topic=printing` | The printing guide. |

## Additions (phase 3 trial fixes: bed plate, temperatures, user decisions)

### Bed plate and temperatures

- `bed_type` is never a silent default. `PUT /v1/print/setup` takes `bed_type` optional: given, it
  is kept; absent, the daemon decides from the filament profile's own evidence (the machine's
  `default_bed_type`; else the plate that ONE level of the filament chain defines: the vendor
  profile, then the type base such as `fdm_filament_pet`; the root `fdm_filament_common` counts for
  nothing; a plate with 0 is unsupported) or stores `""` = the user must pick. Several or no plate:
  the station asks `print_bed_<8 hex>` (a DECISION question), options like
  `High Temp Plate — 90 °C, ilk katman 85 °C`, answered with the option text.
- The `PUT`/`GET /v1/print/setup` response adds `bed {chosen, bed_type, reason, options[{plate,
  temp_c, initial_layer_c, source, level: profile|type|generic|null}]}` and `temperatures {nozzle_c,
  nozzle_initial_c, plate, bed_c, bed_initial_c, plate_source, plate_level, filament_type,
  material, warnings[{id: bed_undefined|bed_range|nozzle_range, message, hint}]}`. `bed_c` null
  with a plate set = the filament chain defines no temperature for it (the slicer would use its own
  default). `GET /v1/print/profiles/resolve` (filament given) adds the same `temperatures` and `bed`;
  `limits.bed_type` is `null` when the plate is not decided (`?bed_type=` asks about a given plate).
- The setup card (question `print_setup_*`) shows nozzle and bed temperatures (first layer / other)
  with the plate, the reason and `Uyarı:` lines. Plausibility ranges per material
  (`slicer/materials.py`: PLA, PETG, ABS, ASA; other types are "not checked"): a warning, never a
  stop. Printability checks `printability.bed` and `printability.temp.<id>` (not required); slice
  check `slice.plausible.tabla|nozul` (not required) reads the temperatures the G-code commands.
  `printability.md`, `slice.md` and `delivery.md/json` (`print.temperatures`) carry the numbers.
- The smoke test adds `smoke:bed_temperature_plausible` (the commanded bed temperature must fit
  the filament's type) for every installed slicer version.

### Decisions only the user answers

Rule and limits (`core/README.md`, "The user's decisions"): the table is `daemon/user_decisions.py`;
the rule stops an AI client from deciding, it is NOT protection against a malicious local
process (the token sits in the gate file, readable by the same user).

- Every decision endpoint answers the MCP client with `403 forbidden`: `POST .../answers` with a
  decision id (`app_only` only), `POST .../waive` (`app_only` only), `PUT /v1/settings`,
  `PUT /v1/settings/allowed-folders`, `PUT /v1/print/setup` with `confirmed=true` (a proposal
  stays the AI's), `PUT /v1/print/calibration`, `PUT /v1/runs/{rid}/options`,
  `POST /v1/print/slicer/update`.
- `GET/PUT /v1/settings/allowed-folders` `{"folders": [abs paths]}` -> `{"folders", "defaults"}`
  (at most 20; each an existing directory, not `/`, not the home, not hidden, not `Library`).
  `GET /v1/settings` also returns `"decision_key": "optional" | "required"`.
- Decision key: flag `--decision-key required|optional` (default `optional`). The key is in the
  stdout handshake only (`{"port","token","pid","version","decision_key"}`), never in
  `daemon.json`. Header `X-Cadai-Decision-Key`. A wrong key is `403 forbidden` in both modes;
  `required` without a key is `403 decision_key_required`.

- `GET /v1/settings` / `PUT /v1/settings` `{"human_decisions": "app_only" | "relay"}` (default
  `app_only`; flag `--human-decisions`). `PUT` from the MCP client (`X-Cadai-Client: mcp`) is `403`.
- DECISION question ids (rule in `daemon/decisions.py`, by prefix because `Question` has no
  field for it): `brief.approve.*`, `print_setup_*`, `print_bed_*`, `feedback.*`, `visual_review`.
  Every other question is information (`brief.confirm.*` values, `printability.orientation`,
  open questions...).
- `app_only`: `POST /v1/runs/{rid}/answers` carrying a decision id is `403 forbidden` when the
  request has `X-Cadai-Client: mcp`; the app (no such header) answers as before. The whole request is
  refused when it mixes both kinds. `relay`: no difference.
- `GET /v1/runs/{rid}/summary` adds `human_decisions` and `blocking.questions[].decision: bool`;
  the MCP summary then says "DECISION for the user ... line wait" instead of "line answer".

### Looking at the user's inputs (3.5-G)

- `GET /v1/runs/{rid}/artifacts/{aid}/preview` (inputs only; any other artifact is `400`):
  `{kind: "text"|"image"|"mesh"|"unsupported", name, size_bytes, ...}`.
  `text`: `{text (<= 6000 chars), truncated}`; `image`: `{mime: "image/png"|"image/jpeg", data (base64),
  width, height, orig_width, orig_height, format, frames}`; `mesh`: `{measurements: {bbox_min, bbox_max,
  size, volume_mm3, area_mm2, solids, watertight, units}, mime, data, width, height}` (a contact sheet:
  iso, front, top, right); `unsupported` (SVG, DXF, PDF, ...): `{note}`. `422 unreadable` with a hint
  for a damaged, over-large (> 80 MP) or HEIC picture, or an unopenable model.
- Nothing untrusted is opened in the daemon process: pictures are re-encoded, and meshes and CAD
  files are measured and rendered, by the sandboxed workers of the geometry backend
  (`Build123dBackend.preview_image`, `measure`, `render`). Pictures: format allow-list by content
  (PNG, JPEG, WebP, GIF, BMP, TIFF), pixel limit read from the header, EXIF orientation applied, EXIF,
  GPS and every other metadata block dropped, first frame only, long side <= 1092 px, never enlarged.
  Results are cached by artifact id and sha256.
- MCP: `line view` on `input_text`, `input_image` and `input_file` uses it. The analysis work request
  says "Look at each input with line view" and, with a picture or drawing, that a photo shows shape
  and proportions, never dimensions (every size read off it is `inferred`).

### Whose turn it is (3.5-I)

- `RunSummary` gains (backwards compatible) `turn` and `since`. `turn`: `"line"` (a station is
  working: `running`), `"agent"` (the AI must act: `idle`, `waiting_agent`, a `halted` gate with
  something to fix or a crashed station), `"user"` (`waiting_user`, or a `halted` gate whose every
  blocking check only the user may accept (`waivable`), or `feedback.stopped`), `"done"`
  (`completed`, `cancelled`). `since`: ISO time the run entered this state (the latest attempt start
  or end; a run nothing ran for: its creation). The app nudges the AI terminal when `turn` becomes
  `"agent"`.
- MCP, `human_decisions = app_only`, every open question a decision: the summary says "tell the user
  in one sentence that their decision is pending in the app, then STOP. Do not call line wait or
  status in a loop: the app will tell you when it is your turn again." (`line wait` still returns
  at once). A second `wait`/`status` of the SAME state (run + revision) answers one line: "still
  waiting for the user's decision in the app; stop and wait for the app's message." (kept per MCP
  session; a new revision shows the card in full again). The 403 of `POST /answers` says the same.
  Information questions and `relay` mode are unchanged.


## The brief gate (R2-C)

ANALYSIS no longer lets a summary promise what nothing measures:

- `brief.consistent.features_missing` (required, not waivable, `fix_station=analysis`): the summary,
  title or the user's text names holes, slots/pockets/channels, threads or a hollow/shell
  (word list as data in `stations/_feature_words.py`, Turkish and English, negations such as
  "delik yok" and "deliksiz" cancelled) while no expectation could measure it.
- `brief.consistent.verifiable` (same flags): a parametric brief with outer dimensions only (no
  `volume_mm3`, hole, slot, point, section or wall) is stopped; a solid block needs its volume.
- A critical value marked `source: "user"` whose number is not in the user's own text (or
  replies) is asked like an estimate ("Bu değer sizin yazdığınız metinde bulunamadı: ..."), once
  per value. A photo-only run therefore asks for the sizes the AI wrote as `user`.
- The approval card ends with "Ölçüm kapsamı": what the model is measured against, "Listelenmeyen
  özellikler ÖLÇÜLMEYECEK", "Tam liste: evet|hayır", and a warning when only outer dimensions are
  checked. With `features_exhaustive` false the extra full holes stay a warning, the report
  (`delivery.md/json` `unlisted_features`) gives their number and the visual `other_features`
  item is mandatory for them.
- VISUAL_VERIFY: an item "unseen" twice drops to optional only when the numeric gate really
  measured that feature (a passed `hole.<id>.*`, `slot.<id>.*`, point, section or wall check);
  otherwise it stays a required check and the decision goes to the user.

## Additions (phase 5.2: Linux and Windows, sandbox policy)

### Sandbox policy (`GET` / `PUT /v1/settings`)

- `GET /v1/settings` now answers
  `{"human_decisions": ..., "sandbox_policy": "strong_only" | "allow_limited", "sandbox": {...}}` with
  `sandbox = {"platform", "strong": bool, "strong_mode": "seatbelt" | "bwrap" | null, "reason": str | null,
  "hint": str | null (Turkish, what the user can do), "limited_warning": str (Turkish, the exact text
  every limited-mode report carries)}`.
- `PUT /v1/settings` takes `human_decisions` and/or `sandbox_policy` (at least one; unknown fields and
  values are `400`). `sandbox_policy` is the USER's: a request with `X-Cadai-Client: mcp` is `403`,
  exactly like `human_decisions`. The value is saved to `<data dir>/settings.json` and applies to the next
  model run of every backend that does not fix its own policy.
- Default `strong_only`: where no strong sandbox exists (Windows; Linux without a working bubblewrap;
  macOS without `sandbox-exec`) the BUILD station cannot run model code and says why (`build.ok`
  message carries the install hint). `allow_limited` runs the model code with process limits only (no
  file or network isolation). Then the BUILD station's `build.sandbox` check is `not_checked`,
  `required: false`, `actual: "weak"`, message = `limited_warning`; `delivery.json` has
  `sandbox: {"mode", "limited": bool, "warning": str | null}` and `delivery.md` starts with
  `**UYARI: ...**`.
- App changes needed (outside `core/`): a settings switch "Sınırlı kip" bound to `sandbox_policy`
  (off by default, shown with `sandbox.hint` and a confirmation that repeats `sandbox.limited_warning`;
  only offered when `sandbox.strong` is false), and a persistent banner with `limited_warning` while it is
  on and on every delivery report view (`delivery.json` `sandbox.warning`).
- Worker command for packaged apps: `CADAI_WORKER_COMMAND` (see `README.md`, "İşçi komutu").

### Review follow-ups (5.2)

- `POST /v1/shutdown` (token, Host, Origin as always): the polite stop request for platforms where
  `SIGTERM` is `TerminateProcess` (Windows). A user decision: `X-Cadai-Client: mcp` is `403`; with
  `--decision-key required` the key is needed. `202 {"stopping": true}`, the daemon exits 0.3 s later
  (gate file removed as on any clean exit). `409` if the process cannot stop itself (embedded use).
- `GET /v1/settings` adds `"warnings": [string]`: files that could not be made owner-only (Windows
  `icacls` failed). `/v1/health` stays minimal (no warnings there).
- Previews of pictures and meshes carry `"sandbox": "weak"` and `"sandbox_warning"` (the Turkish
  limited-mode text) when the workers ran in limited mode.

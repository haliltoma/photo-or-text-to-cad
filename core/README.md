# cadai-core

Python core of cadai-maker: contracts, project store, line engine. Test with
`uv run pytest -q`, lint with `uv run ruff check src tests`.

## Hat motoru (line engine)

`ProjectStore(root)` keeps everything on disk; `Engine(store, stations, policy, clock)`
drives runs down the 11 stations (rules R1-R10 in `cadai_core/line/api.py`).

```
<root>/projects/<pid>/project.json
<root>/projects/<pid>/runs/<rid>/run.json         current state (atomic replace)
                              /events.jsonl       append-only, one event per line, fsync'd
                              /answers.json       user answers, accumulated
                              /artifacts.json     artifact manifest (id -> Artifact)
                              /stations/<NN>-<station>/attempt-<k>/   files of one attempt
```

- Ids (`p_`, `r_`, `a_` + 24 hex) are random and filename-safe; anything else is rejected.
- Whole-file writes go to a temp file in the same directory, then `os.replace`. A crash
  leaves the old file or the new one, never half of one. A torn last line in
  `events.jsonl` is dropped on read and repaired on the next append.
- A state change = events appended, `run.json` written with `revision + 1`, then
  subscribers are notified. Progress/artifact events take a `seq` but no revision.
- Artifact paths are stored relative to the run directory (POSIX); paths that resolve
  outside it (including through symlinks) are refused.

Recovery (done in `Engine.__init__`, idempotent): a station left `RUNNING` by a crash
becomes `FAILED` with `error="interrupted"` and the run `HALTED`; a run left `RUNNING`
between two stations becomes `HALTED` too, and `advance` resumes it. Nothing is re-run
automatically after a crash: the user (or AI) calls `retry`. Evidence is never deleted;
interrupted attempt directories stay on disk.

Concurrency: one lock per run serialises `advance/retry/rerun_from/answer/cancel`;
`get`/`events` are lock-free. `cancel` lets the station in flight finish, then stops.

`cadai_core/line/fakes.py` has `ScriptedStation`/`build_line` for tests and demos.

## Daemon (HTTP + SSE)

Contract: `API.md`. Code: `cadai_core/daemon/` (Starlette + uvicorn; `create_app(store, engine,
token, port, allowed_origins)` is the factory the tests use).

```
uv run python -m cadai_core.daemon --demo-stations --data-dir /tmp/cadai   # try it
```

- stdout: one JSON line `{"port","token","pid","version","decision_key"}`; the same object
  WITHOUT `decision_key` goes to `<data_dir>/daemon.json` (0600, atomic, removed on clean exit;
  a stale one is replaced). See "The user's decisions" below for the key.
- Flags: `--data-dir` (or `CADAI_DATA_DIR`), `--port` (0 = free), `--parent-watch` (exit on
  stdin EOF), `--dev-origin http://localhost:PORT` (repeatable), `--demo-stations`,
  `--demo-delay S`, `--demo-fail-at STATION` / `--demo-ask-at STATION` (or the env vars
  `CADAI_DEMO_FAIL_AT` / `CADAI_DEMO_ASK_AT` / `CADAI_DEMO_DELAY`).
- Exit codes: 0 clean, 1 error, 2 bad flags, 3 a healthy daemon already owns the data dir
  (its JSON line is printed). A `flock` on `daemon.lock` settles simultaneous starts.
- Line work runs on a worker pool, one job per run; a second mutating call while it runs is
  409. `cancel` is the exception (it is not queued; it returns after the station in flight).
- SIGTERM/SIGINT/stdin EOF: streams end, the gate file is removed, the process exits without
  waiting for a running station; the engine recovers it as `failed`/`interrupted` on restart.
- Heavy libraries load in a background thread (`Readiness`); `/v1/health` `ready` flips when done.

## MCP

`python -m cadai_core.mcp` is a stdio MCP server with two tools, `project` and `line`
(contract: `API.md`, "MCP tools"). It finds the daemon through `<data_dir>/daemon.json` or
starts one detached (it is left running when the MCP server exits). `--no-spawn` disables
that; `--data-dir` / `CADAI_DATA_DIR` pick the data directory.

```
claude mcp add cadai -- uv run --directory /path/to/cadai-maker/core python -m cadai_core.mcp
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "cadai": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/cadai-maker/core",
               "python", "-m", "cadai_core.mcp"]
    }
  }
}
```

Add `--daemon-arg=--demo-stations` to the args to try it against the scripted fake stations.

### The user's decisions: what the rule is, and what it is NOT

Approving the summary, accepting a failed check (`waive`), confirming the print setup,
calibration, the run options, the settings and the folders the AI may read are the USER's
decisions. One table lists them (`daemon/user_decisions.py`, `USER_ONLY`), one function guards
them (`Daemon.require_user`), and a test walks every mutating route of the app so a new one
cannot be forgotten. A request that carries `X-Cadai-Client: mcp` (the MCP server always sends
it) is refused with `403`.

**This is not a security boundary.** Any local process that has the token can call the daemon
without that header and behave like "the app". The token sits in the gate file (`0600`), which
any process of the same user can read. The rule exists so that the AI, driving the line through
MCP tools, cannot decide for the user by accident or by over-eagerness. It does not protect
against a malicious program running as the same user.

A small hardening goes one step further: the **decision key**. The daemon makes a second
secret at start and prints it ONLY in the stdout handshake, to the process that started it. It is
never written to the gate file, and the MCP server (which starts daemons with stdout discarded
and reads the gate file) never learns it. With `--decision-key required` (or
`CADAI_DECISION_KEY=required`) the decision endpoints also need it in the
`X-Cadai-Decision-Key` header; the default `optional` only checks it when sent, so nothing
breaks until the app sends it. The same key marks the app's own requests: with it, a file path
the user picked (drag and drop) skips the AI's folder allow-list. A same-user process that
reads the app's memory still gets the key: the key keeps a process that merely reads the gate
file (the MCP layer, a script) out of the decisions, nothing more.

If the daemon was started by MCP (no key issued) and the app only attaches, the app has no
key. With `required` the answer is `403 decision_key_required` ("karar verilemez: uygulamayı
önce başlatın ya da daemon'u yeniden başlatın"). The least friction: when the app attaches to a
daemon that issued no key it asks `GET /v1/settings` (`decision_key`), and if it is `required`
or the app wants keyed mode it stops the idle daemon (SIGTERM to the pid of the gate file; runs
are on disk) and starts its own with `--decision-key required`.

### Sharing the daemon with the desktop app

The MCP server and the app (`../app`) use the same daemon when they use the same data
directory (`CADAI_DATA_DIR`). Whoever starts the daemon, it is started with `--idle-exit 600`:
it keeps running while a line job runs, an event stream is open or any client talks to it, and
exits by itself 10 minutes after the last use (change with `--daemon-arg=--idle-exit=<s>`).
Closing the app therefore never kills a daemon that Claude is still using. While its session
lives, the MCP server sends a heartbeat every `--heartbeat` seconds (default 5, `0` = off);
the app shows it as "Claude oturumu açık (MCP)" via `GET /v1/clients`. The heartbeat never
starts a daemon.

## Geometri arka ucu (build123d)

`cadai_core.backends.build123d_backend.Build123dBackend` (sözleşme: `backends/api.py`). Model kaynağı kuralı:

- Düz Python + `build123d`; mm, Z yukarı. Betik dosya yazmaz, dışa aktarmayı arka uç yapar (STEP, STL, GLB).
- Parametreler betiğin başında tek bir sabit sözlükte: `PARAMS = {"w": 40.0}`. `build(params={"w": 50})`
  bunları geçersiz kılar; `PARAMS`'ta olmayan ad açık hatadır.
- Sonuç `result` değişkeninde bir `Part`/`Solid`/`Compound` (hacmi > 0) olmalı.
- `build` istisna fırlatmaz: `ok=False`, kısaltılmış `error` ve betikteki `error_line` döner.
- `mesh_watertight` gerçek STL üzerinde sınanır (küre kutbundaki sıfır alanlı üçgen de "açık" sayılır).

Sandbox (`backends/sandbox.py`): her betik ayrı, öldürülebilir bir süreçte çalışır (POSIX'te süreç grubu SIGKILL, Windows'ta Job Object sonlandırma).

- `seatbelt` (macOS, `sandbox-exec`): ağ yok, fork/exec yok, yalnızca çıktı/scratch klasörüne yazma,
  başka sürece sinyal yok, `sysctl` ile süreç ortamı okunamaz, POSIX shm adlarının hiçbiri açık değil.
  Okuma bir izin listesidir: Python çalışma zamanı + venv, `/usr/lib`, `/System/Library`, `/System/Cryptexes`,
  `/Library/Apple`, `/Library/Fonts`, saat dilimi verisi, birkaç `/dev` düğümü, `read_dirs` ve yazılabilir
  dizinler. Ev dizini, `/Volumes`, `/tmp`, `/etc`, `/opt`, `/Library/Preferences`, `/private/var/db` (dyld
  önbelleği ve saat dilimi hariç) okunamaz ve listelenemez.
  **Kalan açık yollar (gerekçeli):** (1) herhangi bir yolun `stat`/varlık bilgisi (`file-read-metadata`):
  kapatınca yorumlayıcı yol çözümlemesi başlayamıyor; içerik ve dizin listesi kapalı. (2) `/` dizin listesi
  (yalnızca üst düzey adlar): dyld bunsuz abort ediyor. (3) `/Library/Fonts`: build123d açılışta tarıyor ve
  uyarı basıyor. (4) `/usr/lib`, `/System/Library`, `/System/Cryptexes`: dyld paylaşımlı önbelleği ve
  sistem kütüphaneleri; kullanıcı verisi içermez. (5) `/Library/Apple`, `/private/var/db/dyld`,
  `/private/var/db/timezone`, `/private/etc/localtime`, `/usr/share/icu`: platform verisi. (6) Python
  kurulum kökü ve venv tümüyle okunabilir (alt dizin düzeyinde daraltmak, paket yükleme düzenini bozar).
- `bwrap` (Linux, bubblewrap + kullanıcı ad alanları): yeni user/pid/ipc/uts/net/cgroup ad alanları
  (ağ yok, kendi pid uzayı), `--die-with-parent`, `--new-session`, `--cap-drop ALL`, kök dosya sistemi
  salt-okunur (`--remount-ro /`). İçeriden görünen: `/usr`, `/bin`, `/lib*`, `/etc/ld.so.cache`,
  Python çalışma zamanı (venv + taban kurulum + sembolik bağ zincirinin adları), `read_dirs` (salt-okunur),
  yazılabilir dizinler. Ev dizini ve proje yoktur; bağ noktası olan üst dizinler `0111` (geçilebilir,
  listelenemez; Seatbelt'teki "metadata evet, liste hayır" ile aynı). İşçi, ilk iş olarak bir **seccomp**
  süzgeci kurar (geri alınamaz): `fork/vfork/clone(thread olmayan)/execve/execveat/kill/unshare/setns/
  mount/pivot_root/ptrace` EPERM, `clone3` ENOSYS (glibc `clone`'a düşer, o da süzülür). İş parçacıkları
  çalışır. Süzgeç ayrıca x32 ABI'yi, `io_uring_*`, `bpf`, `userfaultfd`, `keyctl/add_key/request_key`, `perf_event_open`, `process_vm_*` çağrılarını reddeder. Süzgeç x86-64 ve aarch64 içindir; başka mimaride kip yoktur. **Kanıt:** işçi süzgeci kurunca çekirdeğin `Seccomp: 2` dediğini doğrular ve ebeveynin tek kullanımlık jetonunu bir işaret dosyasına yazar; ebeveyn işareti görmeden sonucu kabul etmez (`killed_for="seccomp"`). Özel işçi komutunda (`CADAI_WORKER_COMMAND`) aynısı geçerlidir ve ilk deneme koşusu onu da sınar. `bwrap` yalnızca `/usr/bin:/bin:/usr/local/bin` içinde aranır; başarısız deneme 60 sn sonra yeniden yapılır (kurunca yeniden başlatma gerekmez). Kip, ilk kullanımda gerçek bir
  deneme koşusuyla sınanır (`python -m cadai_core.backends.sandbox` sonucu yazar); bubblewrap yoksa ya da
  kullanıcı ad alanları kapalıysa (AppArmor `apparmor_restrict_unprivileged_userns`, Docker varsayılanı,
  `user.max_user_namespaces=0`) güçlü kip YOKTUR: neden ve kurulum ipucu (`apt install bubblewrap`)
  `sandbox_status()` ile (ve `GET /v1/settings`) bildirilir.
  Seatbelt'ten farklar: ağ hatası `EPERM` değil `ENETUNREACH` türündendir; `kill(getppid())` pid ad
  alanında EPERM verir (seccomp); `/proc` içeridekileri gösterir.
- `weak` ("sınırlı kip"; Windows, bubblewrap'siz Linux, `sandbox-exec`siz macOS): yalnızca süreç sınırları
  (süre, bellek, süreç sayısı, çıktı kuyruğu, temiz ortam; POSIX'te rlimit'ler, Windows'ta **Job Object**:
  ağaç öldürme, iş belleği tavanı, etkin süreç tavanı, CPU süresi, UI kısıtları). Ağ/dosya erişimini
  ENGELLEMEZ. **Varsayılan olarak çalıştırılmaz.**
- **Sandbox ilkesi** (`sandbox_policy`): `strong_only` (varsayılan) | `allow_limited`. Güçlü kip yoksa ve
  ilke `strong_only` ise `Build123dBackend` kurulur ama `build` hiçbir şey çalıştırmadan `ok=False`
  (açıklayıcı `error`, kurulum ipucu) döner, diğer yöntemler `BackendError` fırlatır. `allow_limited`'ı
  YALNIZCA kullanıcı uygulamadan açar (`PUT /v1/settings`; MCP istemcisi `403` alır; ayar
  `<veri dizini>/settings.json`'a yazılır, geçersiz/bozuk dosya = güvenli varsayılan). Açıkken yapay
  zekânın kodu bu bilgisayarda kısıtsız dosya ve ağ erişimiyle çalışır; bu yüzden her üretim raporunda
  (`delivery.md` en üstte, `delivery.json` `sandbox`, BUILD istasyonunun `build.sandbox` uyarısı) şu
  metin görünür: "Sınırlı kipte çalıştı: yapay zekânın yazdığı kod bu bilgisayarda kısıtsız dosya ve ağ
  erişimiyle çalıştı." Kurucuda `Build123dBackend(sandbox_policy=...)` o arka uç için ayarı sabitler;
  `allow_weak_sandbox=True` eski, yalnızca-test yoludur (istasyon yine reddeder, `[sandbox=weak]` başlığı
  kalır). `require_strong_sandbox` geriye uyum için durur; tek başına `False` `ValueError` verir.
- Her kipte: duvar saati zaman aşımı, süreç ağacı RSS tavanı (varsayılan 2 GB, 20 ms'de bir yoklanır),
  çocuk süreç tavanı, stdout/stderr kuyruğu sınırlı, ortam değişkenleri sıfırdan kurulur, **disk kotası**:
  çıktı + scratch toplamı için boyut (`max_disk_mb=1024`) ve girdi sayısı (`max_files=2000`), 50 ms'de bir
  yoklanır, aşılırsa süreç grubu öldürülür ve `ok=False` ("disk quota") döner (bir yoklama aralığındaki
  taşma kadar sapma olur; dosya başına tavan ayrıca 512 MB).

**İşçi komutu (paketlenmiş uygulama için).** İşçi süreci tek yerden başlatılır
(`backends/worker_cmd.py`). Varsayılan `[sys.executable, "-I", ".../_worker.py"]`'dir; paketlenmiş
ikilide `sys.executable` Python değildir, bu yüzden komut yapılandırılır:

- ortam değişkeni `CADAI_WORKER_COMMAND` = JSON dizi, örn.
  `["/Applications/CadAI.app/Contents/MacOS/cadai-core", "--worker"]`, ya da
- `Build123dBackend(worker_command=[...])` (değişkenden önceliklidir).

Komut, çalışma dizini scratch olarak çalıştırılır ve `python -I _worker.py` gibi davranmalıdır:
`job.json`'u okur, `result.json`'u yazar, 0 ile çıkar. `--worker` alt komutu yalnızca
`from cadai_core.backends._worker import main; raise SystemExit(main())`dir (`_w_*` modüllerini düz ya da
paket adıyla yükler). `argv[0]` mutlak yol olmalıdır; dizini sandbox içinde okunabilir yapılır
(Seatbelt'te `process-exec` yalnızca bu dosyaya izin verir). Linux'ta bwrap işçiye `CADAI_SECCOMP=1`
verir; `_worker.main` kendi seccomp süzgecini kurar (varsayılan Python komutunda bunu kabuk yapar).
Sınır: işçi komutu `--worker` ile bile kendi alt süreç başlatmamalıdır (fork/exec yasaktır).

**Tasarım notu: Windows'ta güçlü kip (sonraki iş, AppContainer).** Bugün Windows'ta yalnızca sınırlı kip
vardır. Güçlü kip için plan: (1) işçiyi **AppContainer** kapsamında başlat (`CreateAppContainerProfile` +
`PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES`, yetenek yok: ağ yok, kullanıcı dosyaları yok); (2) AppContainer
yalnızca ACL'i ona açık yerlere erişir: scratch ve çıktı dizinine, çalışma zamanı ve venv'e
(salt-okunur) AppContainer SID'i için açıkça ACE eklenir (`SetNamedSecurityInfo`), iş bitince ACE'ler
geri alınır; (3) aynı Job Object (tek süreç, UI kısıtları, bellek/CPU tavanı) ve `KILL_ON_JOB_CLOSE`;
(4) düşük bütünlük düzeyi + `PROCESS_CREATION_CHILD_PROCESS_POLICY` (`CHILD_PROCESS_RESTRICTED`) ile alt
süreç yaratma kapatılır (Seatbelt'teki fork/exec yasağının karşılığı); (5) `ctypes` ile ya da `pywin32`
ile uygulanır; paketlenmiş python/ikili AppContainer'dan okunabilmeli (kurulum dizini `ALL APPLICATION
PACKAGES` okuma ACE'i alır); (6) sınama: bu dosyadaki kaçış testlerinin aynısı (`requires_kernel_sandbox`)
Windows'ta da koşar. Bilinen riskler: `python.exe` venv başlatıcısı bir alt süreç yaratır (çözüm: gerçek
yorumlayıcıyı doğrudan başlat), OCP DLL'lerinin AppContainer'da yüklenmesi, `%TEMP%` yönlendirmesi. Windows
10 ve sonrası; Windows Server'da AppContainer sınırlı olabilir.

Ebeveyn süreç güven sınırı (`build123d_backend.py`, `_safe_fs.py`): ebeveyn, sandbox'ın yazabildiği hiçbir
yola güvenmez.

- Model kaynağı sandbox'ın yalnızca OKUYABİLDİĞİ ayrı bir geçici dizindedir; `out_dir/model.py` kopyasını
  sandbox bittikten sonra ebeveyn yazar (`O_EXCL|O_NOFOLLOW`, önce `lstat`). Ebeveynin okuduğu her şey
  (`result.json`, girdi modeli, PNG/GLB çıktısı) `O_NOFOLLOW|O_NONBLOCK` + `fstat` ile açılır: yalnızca
  normal, tek bağlantılı, boyutu sınırlı dosya kabul edilir (bağ, FIFO, cihaz, dizin reddedilir; FIFO
  hiçbir zaman bloklamaz).
- `build(source, out_dir)` davranışı: `out_dir` yoksa oluşturulur. Varsa gerçek bir dizin (bağ değil) ve ya
  boş ya da yalnızca önceki build'in normal dosyalarını (`model.py/.step/.stl/.glb`) içeriyor olmalı;
  onlar silinir. Başka her şey (başka ad, bağ, FIFO, alt dizin) `ok=False` ile reddedilir ve dizine
  dokunulmaz. Betik `out_dir`'e `model.step` (ve ikinci işçi `model.stl`/`model.glb`) dışında bir şey
  bırakırsa ya da bunlar normal dosya değilse build `ok=False` olur ve `out_dir` temizlenir.
- Ayrıştırma sandbox içindedir: STEP/STL/GLB/OBJ/PLY/3MF'i yalnızca işçiler (`_w_analyze.py`,
  `_w_render.py`: build123d/trimesh/Pillow) okur. Ebeveyn bu kütüphaneleri içe aktarmaz (testle kanıtlı)
  ve yalnızca işçilerin yazdığı `result.json`'ı ayrıştırır: en çok 1 MiB, `NaN`/`Infinity` reddedilir,
  alan kümesi ve türleri kesin doğrulanır (bilinmeyen alan, yanlış tür, 5000'den çok özellik, aşırı derin
  iç içe yapı `ok=False`/`BackendError` olur, çökme olmaz). PNG/GLB ebeveynde yalnızca boyut ve sihirli
  sayı denetimiyle kopyalanır, içeriği açılmaz.

Render: tek kontak sayfası PNG, GPU/GL gerektirmeyen numpy z-buffer + Pillow (`backends/_w_render.py`).
Her `build` iki işçi süreç başlatır (betik, sonra STEP'ten ölçüm), ~3 sn sıcak; ana süreç build123d içe aktarmaz.
Test: `uv run pytest -q tests/backends` (kullanılmayan kip testleri atlanır).

## Test katmanları ve CI (Linux, Windows, macOS)

`tests/conftest.py` her teste tam bir katman işareti verir (`fast` hariç her şey `geometry` ya da `slicer`
değilse `fast` olur; yani yeni bir test CI'dan düşemez):

| Katman | İçerik | CI'da |
|---|---|---|
| `fast` | sözleşmeler, motor, depo, daemon, MCP, istasyon mantığı (gerçek OCP/OrcaSlicer yok) | her PR, 3 sistem |
| `geometry` | build123d/OCP + sandbox + doğrulama + basılabilirlik (üç parça: `kernel`, `stations`, `mcp`) | her PR, 3 sistem |
| `slicer` | gerçek OrcaSlicer indirir (önbellekli) | haftalık ya da elle (`workflow_dispatch`, `slicer=true`); Linux'ta Ubuntu 24.04 |

`uv run pytest -q -m fast`, `-m geometry`, `-m slicer`. Yerel tam koşu (`uv run pytest -q`) hepsini çalıştırır.
Elle hızlı yineleme için `workflow_dispatch` girdisi `only` (örn. `tests/backends/test_sandbox.py`) üç
sistemde yalnızca o dosyaları koşar. Her iş özeti kaç testin neden atlandığını yazar
(`.github/scripts/ci_summary.py`); koşuda hiç test yoksa iş başarısız olur. Ortam değişkenleri (yalnızca
test düzeneği): `CADAI_REQUIRE_STRONG_SANDBOX=1` (Linux/macOS'ta güçlü sandbox kaybı atlama değil hata
olur), `CADAI_CI_ALLOW_LIMITED=1` (Windows CI'sında gerçek hattı sınırlı kipte koşturur; ürünün anahtarı
kullanıcı ayarıdır).


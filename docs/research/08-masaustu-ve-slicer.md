# 08 - Masaüstü çatısı, Python çekirdeği paketleme, iletişim, görüntüleyici ve slicer yönetimi

Araştırma tarihi: 2026-12-01. Sürüm, yıldız ve tarih bilgileri bu tarihte GitHub/PyPI/npm/crates API'lerinden veya resmi sayfalardan alındı. "Yerel ölçüm" işaretli bulgular bu makinede (Mac mini M4, macOS, arm64) benim çalıştırdığım komutlardan gelir. "Çıkarım" benim yorumumdur, kaynakta yazmaz. "Doğrulanamadı" teyit edemediğim şeydir.

Önceki raporlar tekrarlanmadı: `03-slicer-karari.md` (Orca CLI bulguları, profil sistemi, `SlicerBackend` arayüzü) ve `01-rakipler-github.md` (rakip depolar). Bu rapor onlara atıf yapar.

## Kısa cevap

Çatı olarak **Electron** öneriyorum: üç platformda aynı Chromium (tutarlı WebGL2), Python yan süreci için olgun yaşam döngüsü, `electron-builder` ile tek geliştiricilik GitHub Actions matrisi ve alandaki benzer uygulamaların (Zoo Design Studio, Studio, OpenCode) hepsinin seçtiği yol. Tauri 2 boyutta kazanır ama Linux WebKitGTK ve macOS WKWebView üzerinde 3D için resmi dokümanın kendisi "WebGL'siz yedek hazırla" diyor. Python çekirdeği **PyInstaller `--onedir`** ile dondurulabiliyor (macOS arm64'te yerel olarak denedim: çalışıyor, ama düz derleme `lib3mf` yüzünden kırılıyor ve 373 MB oluyor). Çekirdek tek bir **başsız daemon** olmalı; arayüz de MCP de ona 127.0.0.1 üzerinden bağlanmalı. Slicer için "uygulama yönetimli, sürüm sabitli, duman testinden geçmeden etkinleşmeyen" model; kullanıcının kurulu slicer'ı yalnızca aynı testten geçerse ikinci kaynak olarak kullanılmalı.

---

## 1. Masaüstü çatısı

### 1.1 Güncel sürümler (2026-12-01)

| Çatı | Güncel | Kaynak |
|---|---|---|
| Electron | 45.5.0 (`latest`), 46 alfa aşamasında; son 3 kararlı ana sürüm destekleniyor, ana sürümler 8 haftada bir | https://registry.npmjs.org/electron , https://raw.githubusercontent.com/electron/electron/main/docs/tutorial/electron-timelines.md |
| Tauri | `tauri` 2.13.0 (2026-11-28), `wry` 0.58.2, `@tauri-apps/cli` 2.13.0 (3.0 alfa var) | https://crates.io/api/v1/crates/tauri , https://registry.npmjs.org/@tauri-apps%2fcli |
| Wails | v3.1.0 (2026-11-01, depoda "Latest"; haftalık sürüm, minör numara zamanla artıyor), v2.17.1 de var | https://github.com/wailsapp/wails/releases/tag/v3.1.0 |
| Flutter | kararlı 3.50.1 (2026-11-20) | https://storage.googleapis.com/flutter_infra_release/releases/releases_linux.json |
| PySide6 | 6.12.1; Windows x64/arm64, macOS universal2, Linux x86_64/aarch64 tekerlekleri | https://pypi.org/pypi/PySide6/json |

Wails v3 durumu kaynaklar arasında çelişkili: Wails sürüm sayfası v3.1.0'ı "Latest" gösteriyor ve macOS/Linux için CGO'suz arka uçları "experimental" diye anıyor; arama sonuçlarında ise belge sitesinin hâlâ "Beta" dediği görüldü. Kesin kararlılık etiketi doğrulanamadı. Wails ayrıca Go gerektirir ve Go bu geliştirme makinesinde kurulu değil.

### 1.2 Karşılaştırma

| Ölçüt | Electron 45 | Tauri 2.13 | PySide6/Qt | Flutter | Wails 3 |
|---|---|---|---|---|---|
| Web görüntüleyici motoru | Paketli Chromium, her OS'ta aynı | Windows WebView2 (Chromium), macOS WKWebView, Linux WebKitGTK | QtWebEngine (Chromium) veya Qt'nin kendi 3D'si | Gömülü web görünümü resmi olarak olgun değil | Sistem web görünümü (Tauri ile aynı sorun sınıfı) |
| three.js tutarlılığı | En iyi | Linux ve macOS'ta riskli (aşağıda) | İyi, ama Qt'ye özgü hatalar var | Zayıf | Tauri ile aynı |
| Python yan süreci | Node `child_process`, olgun | `externalBin` + shell eklentisi | Aynı süreçte Python (yan süreç gerekmez) | Dart `Process` | Go `os/exec` |
| Boyut (çatı payı) | ~121 MB (macOS arm64 zip), ~159 MB (Win x64), ~124 MB (Linux x64) | Birkaç MB (sistem webview kullanır; sayı ölçülmedi) | PySide6 tekerlekleri 80-116 MB (Essentials) + 40-91 MB (Addons), WebEngine ayrı | Doğrulanamadı | Doğrulanamadı |
| Güncelleme | `electron-updater`; macOS'ta imza şart | Yerleşik eklenti, Tauri imzası şart | Yok (kendin yaz) | Yok | Yok |
| Geliştirici makinesi | node 26, pnpm kurulu | cargo kurulu | python/uv kurulu | Flutter kurulu değil | Go kurulu değil |

Kaynaklar: Electron zip boyutları https://github.com/electron/electron/releases/tag/v45.5.0 (Content-Length başlıklarından, yerel ölçüm); PySide6 boyutları https://pypi.org/pypi/PySide6-Essentials/json , https://pypi.org/pypi/PySide6-Addons/json ; Tauri webview motorları https://v2.tauri.app/reference/webview-versions/ .

### 1.3 Tauri 2 için doğrulanmış sorunlar (3D açısından)

- **Linux:** Resmi Tauri belgesi: WebKitGTK ile grafik sürücüsü anlaşamayınca (en sık NVIDIA'da) boş pencereden ince çizim hatalarına kadar sorun çıkar. Aynı sayfa: "WebGL2 context creation succeeds even when the result is backed by a software rasterizer or a slow presentation path", WebKitGTK oluşturucu dizgisini maskeler (`WEBGL_debug_renderer_info` Linux'ta "Apple GPU" der) ve "WebGL-heavy views" için WebGL'siz yedek ile kullanıcı ayarı önerir. Ortam değişkenleri: `WEBKIT_DISABLE_DMABUF_RENDERER=1`, `__NV_DISABLE_EXPLICIT_SYNC=1`, `WEBKIT_DISABLE_COMPOSITING_MODE=1`. Kaynak: https://v2.tauri.app/develop/debug/linux-graphics/
- Tauri'nin NVIDIA sorunlarını derleyen açık issue #9394 (Nisan 2024'ten beri açık, `platform: Linux`): X11'de WebGL kırık, Wayland'de "Error 71", yeniden boyutlandırmada pencere ölümü; 2026 boyunca birçok proje aynı geçici çözümleri uygulamış. Kaynak: https://github.com/tauri-apps/tauri/issues/9394
- WebKitGTK'de WebGPU: sürüm notlarında (2.50, 2.52, 2.53.x) WebGPU yok; "[GTK] WebGPU support" hata kaydı çözülmemiş görünüyor. Yani Linux'ta WebGPU'ya güvenilemez; WebGL2 tek güvenli taban. Kaynaklar: https://webkitgtk.org/2025/11/26/webkitgtk-2.50.html , https://webkitgtk.org/2026/03/18/webkitgtk-2.52-highlights.html , https://bugs.webkit.org/show_bug.cgi?id=257694 . (Arama özetine dayanır, 2.54 notları bulunamadı.)
- **macOS:** WKWebView'in requestAnimationFrame'i macOS 13-15'te 60 fps ile sınırlı, macOS 26'da bu sınır kalkmış (üçüncü taraf Tauri eklentisinin README'si). Bir Babylon.js kullanıcısı Tauri'de oyunun Chrome ve Safari'ye göre takıldığını bildirmiş (tek anekdot). Safari'de three.js performans şikayetleri var ama Tauri'ye aktarılabilirliği kanıtlanmadı. Kaynaklar: https://docs.rs/crate/tauri-plugin-macos-fps/0.1.0 , https://forum.babylonjs.com/t/performance-between-safari-and-wkwebview-tauri/60811
- OpenCode masaüstü uygulaması Tauri'den Electron'a geçti; yazarın gerekçesi: sistem WebKit'i (macOS ve Linux) uygulamayı çizerken Chromium'dan "worse performance" ve stil tutarsızlığı veriyor, ayrıca paketli CLI yan sürecinin başlangıcı yavaşlatıp bazen başarısız olması. Makale tarihi "April 19" (yıl doğrulanamadı). Kaynak: https://dev.to/brendonovich/moving-opencode-desktop-to-electron-4hip
- Tauri yan süreçleri otomatik öldürmüyor ve PyInstaller `--onefile` bir başlatıcı + gerçek yorumlayıcı olmak üzere iki süreç yaratıyor; Tauri'nin tuttuğu PID başlatıcıya ait olduğundan çocuk yetim kalıyor. Bu, tek bir blog yazarının kendi hata ayıklamasına dayanıyor (resmi düzeltme bulunamadı). Kaynaklar: https://timetobuildbob.github.io/blog/the-launcher-is-not-the-process/ , https://stuffbucket.github.io/skills/catalog/tauri-sidecar/ . Çıkarım: `--onedir` bu sorunu büyük ölçüde ortadan kaldırır (başlatıcı/çocuk ayrımı onefile'a özgü).
- Tauri iyi yanı: yan süreç mekanizması resmi ve basit (`externalBin`, hedef üçlüsü soneki, `shell:allow-spawn` yetkisi). Kaynak: https://v2.tauri.app/develop/sidecar/ . Linux'ta `webkit2gtk-4.1` gerekir; macOS 10.15+, Windows 7+: https://v2.tauri.app/start/prerequisites/

### 1.4 Electron için doğrulanmış noktalar

- macOS'ta otomatik güncelleme için uygulama imzalı olmak zorunda: "Your application must be signed for automatic updates on macOS" (Squirrel.Mac şartı). Linux'ta yerleşik `autoUpdater` yok. Kaynak: https://www.electronjs.org/docs/latest/api/auto-updater . (`electron-updater` ayrı paket; Linux hedeflerini kendi dokümanından açamadım: `electron.build` sayfaları 404 verdi. AppImage dışındaki Linux biçimlerinin desteği doğrulanamadı.)
- İmzasız dağıtım mümkün ama "users need to go through multiple advanced and manual steps"; Windows'ta SmartScreen uyarıları. Kaynak: https://www.electronjs.org/docs/latest/tutorial/code-signing
- Destek politikası son 3 kararlı ana sürüm, her 8 haftada yeni ana sürüm: bakım yükü (çıkarım: yerel ve yalnızca kendi içeriğini yükleyen bir uygulamada güvenlik baskısı düşük, ama yükseltme borcu birikir). Benzer uygulamalar geride kalıyor: Zoo `electron ^40.8.5`, Studio `44.10.1`, güncel 45.5.0.

### 1.5 İmzasız kişisel dağıtım

- Tauri belgesi: macOS Apple Silicon'da "code-signing is required for all apps from the Internet"; `signingIdentity: "-"` (ad-hoc) imza işe yarar ama kullanıcı yine Gizlilik ve Güvenlik'ten onay vermek zorunda kalabilir; ücretsiz geliştirici hesabı noter onayı yapamaz. Kaynak: https://v2.tauri.app/distribute/sign/macos/
- Tauri güncelleyicisi kendi anahtar çifti ister ve devre dışı bırakılamaz; Apple/Windows sertifikası bu sayfada ele alınmıyor. Linux'ta yalnızca AppImage biçimi belgelenmiş. macOS'ta ad-hoc imzalı uygulamanın Tauri güncelleyicisiyle yerinde güncellenip güncellenemediği doğrulanamadı. Kaynak: https://v2.tauri.app/plugin/updater/
- Çıkarım (kişisel kullanım): uygulamayı kendi makinende derleyip çalıştırırsan indirme karantinası yoktur; dağıtım sorunu esas olarak başka makinelere kopyalamada ortaya çıkar. En ucuz güncelleme yolu: GitHub Release'e koyulan arşivi uygulamanın kendisinin indirip değiştirmesi (imza şartı olmayan özel güncelleyici) veya `git pull` + yerel derleme. Bu, **spike 5**'in konusu.

### 1.6 Öneri

**Electron + Vite + React + TypeScript**, `electron-builder` ile paketleme. Gerekçe sırası: (1) 3D görüntüleyici tutarlılığı en yüksek öncelik ve Chromium her yerde aynı; (2) üç benzer proje aynı seçimi yaptı (bölüm 6); (3) Python çekirdeği zaten ~370 MB, Electron'un ~120 MB'ı toplamı belirleyici ölçüde değiştirmiyor; (4) geliştirici makinesinde node 26 ve pnpm hazır, Rust işi gerekmez.

Tauri'yi seçmenin tek güçlü gerekçesi boyuttur; seçersen Linux için WebGL'siz yedek, `WEBKIT_DISABLE_DMABUF_RENDERER` mantığı ve macOS'ta kare hızı testi zorunlu olur. PySide6'yı seçersen tek dilli olursun ama 3D için QtWebEngine'e düşersin: PYSIDE-3090'da PySide6 6.9.0'dan itibaren Windows'ta WebGL hatası bildirilmiş (kayıt "Out of scope" kapatılmış, çözülmediği anlamına gelir), Linux'ta `libwebgl.so` eksikliği bildiren bir forum başlığı var (cevapsız): https://bugreports.qt.io/browse/PYSIDE-3090 (arama sonucundan; doğrudan açılmadı), https://forum.qt.io/topic/158744/pyside-6-missing-libwebgl-so . PySide6 lisansı PyPI meta verisinde boş geldi; LGPL olduğu bu araştırmada doğrulanamadı. Flutter ve Wails elendi: Flutter'da gömülü ve üç masaüstünde olgun bir web görünümü eklentisi bulunamadı (pub.dev eklentileri ya ayrı pencere açıyor ya CEF/prototip), Wails sistem web görünümüne dayanıyor ve Go gerektiriyor.

### 1.7 Üç platform için GitHub Actions

Resmi etiketler (2026-12-01): `ubuntu-24.04`, `ubuntu-24.04-arm`, `windows-2025`, `windows-11-arm`, `macos-15` (arm64), `macos-26`, `macos-15-intel`. `macos-13` ve `macos-14` sayfada yok. Genel (public) depolarda ücretsiz ve sınırsız; özel depolarda hesabın dakika kotasından düşer. Kaynak: https://docs.github.com/en/actions/reference/runners/github-hosted-runners . `tauri-action` v1.0.0 (2026-06-29) var, Electron için `electron-builder` 26.x kullanılır. Matris önerisi: `macos-15`, `ubuntu-24.04`, `windows-2025` ile başla; Intel Mac ve Linux arm64 yalnızca gerçekten kullanacaksan ekle (aşağıda OCP kapsamı).

---

## 2. Python çekirdeğini paketleme

### 2.1 Tekerlek kapsamı (PyPI, 2026-12-01)

- `cadquery-ocp` 8.0.1.1.0, Python >=3.11 <3.15, Apache-2.0. cp311-cp314 için: macOS arm64 (macosx_11_0) ve x86_64, Linux manylinux_2_28 x86_64 ve aarch64, Windows win_amd64. **Windows arm64 ve musl (Alpine) yok.** Tekerlek boyutu 48-68 MB. Kaynak: https://pypi.org/pypi/cadquery-ocp/json
- `build123d` 0.13.0 yalnızca `cadquery-ocp-novtk` (8.0.x) bağımlı; yani VTK gelmiyor (VTK'lı tekerlekler 80-140 MB olurdu, `vtk` 9.7.2). Başka ağır bağımlılıklar: `scipy`, `scikit-learn`, `sympy`, `ipython`, `ezdxf`, `fonttools`, `lib3mf` (Linux aarch64'te `py-lib3mf`), `threejs-materials`, `bd_materials`. Python <3.15, >=3.11. Kaynak: https://pypi.org/pypi/build123d/json
- `manifold3d` 3.5.5: macOS universal2/arm64/x86_64, manylinux x86_64 ve aarch64, Windows amd64 ve arm64; her biri 0.9-1.4 MB. Kaynak: https://pypi.org/pypi/manifold3d/json
- `trimesh` 5.2.2: saf Python, MIT. Kaynak: https://pypi.org/pypi/trimesh/json
- Sonuç: üç ana hedef (macOS arm64, Windows x64, Linux x64) tamamen kapsanıyor; Intel Mac ve Linux arm64 de kapsanıyor; **Windows arm64 çekirdek için desteklenmiyor** (OCP yok).

### 2.2 Yerel ölçüm: PyInstaller 6.22.3, macOS arm64, Python 3.12.15

Deney: `uv venv` ile `build123d trimesh manifold3d pyinstaller` kuruldu; küçük bir betik kutu eksi silindir üretip STEP ve STL yazdı, trimesh ile okudu, manifold3d ile küp oluşturdu.

| Ölçüm | Sonuç |
|---|---|
| `site-packages` toplamı | 602 MB (OCP 235 MB, threejs_materials 87, scipy 83, sklearn 37, sympy 29, jedi 29) |
| Düz `pyinstaller --onedir` | Derleme tamam (34 sn), ama çalışınca hata: `lib3mf.dylib could not be found` (`build123d/mesher.py` -> `lib3mf/__init__.py`) |
| `--collect-all lib3mf --collect-all build123d` ile | Çalıştı: hacim 3497.35, ağ kapalı (watertight), 520 yüz; çıktı klasörü 373 MB; `tar.gz` 129 MB |
| Süre | İlk çalıştırma 34,7 sn (venv'deki Python'da da ilk çalıştırma 25 sn); ikinci çalıştırma 1,34 sn |
| İmza | Dondurulmuş ikili `codesign -dv` ile yalnızca ad-hoc/imzasız arm64 Mach-O |

Yorumlar:
- Bu, "build123d PyInstaller ile donar" için ilk doğrudan kanıt; düz derleme tuzağı `lib3mf` (veri dosyası olarak gelen `.dylib`). Linux ve Windows'ta aynı denemeyi yapmadım; başka tuzaklar çıkabilir (**spike 1**).
- İlk çalıştırmanın 25-35 sn sürmesinin nedeni doğrulanamadı (yalnızca macOS'ta, venv'de de oluyor; muhtemelen OCP'nin ilk yüklenişi veya sistem taraması). Dağıtımda "ilk açılış" deneyimi için ayrıca ölçülmeli.
- Boyut kırpma adayları (denenmedi): `ipython`, `jedi`, `sympy`, `scikit-learn`, `threejs_materials` (87 MB) başka kodun içe aktarmasına bağlı olduğu için güvenle çıkarılabilir mi bilinmiyor.
- Topluluk kaynakları PyInstaller'ın karmaşık paketlerde kırılgan olduğunu söylüyor: CadQuery issue #1655 (açık, Ağustos 2024) cevabı "Pyinstaller is difficult to work with for complex packages, and the builds break often in CI" ve CQ-editor'ün conda-constructor'a geçtiğini OCP issue #133 belirtiyor. Kaynaklar: https://github.com/CadQuery/cadquery/issues/1655 , https://github.com/CadQuery/OCP/issues/133 . PyInstaller 6.22.3 (2026-11) o zamandan beri değişti; benim denemem güncel sürümle yapıldı.

### 2.3 Yolların karşılaştırması

| Yol | Artı | Eksi | Durum |
|---|---|---|---|
| **PyInstaller `--onedir`** | Tek klasör, başlatıcı/çocuk yetim sorunu yok, `--collect-all` ile kuruldu, macOS arm64'te çalıştı | 373 MB, CI'da kırılgan olabilir, hook'lar elle | Yerel denendi (macOS) |
| PyInstaller `--onefile` | Tek dosya | Her açılışta açma maliyeti, yetim süreç sorunu, boyut aynı | Önerilmez (çıkarım + blog kanıtı) |
| **uv ile ilk çalıştırmada kurulum (python-build-standalone)** | Paket küçük, Python/bağımlılık güncellemesi kolay; text-to-cad bu yolu kullanıyor (`uv tool install --managed-python`) | İlk çalıştırmada ağ gerekir, uv'ye bağımlı, çevrimdışı kurulum yok | Doğrulanmış desen (text-to-cad), benim denemem yok |
| Gömülü python-build-standalone + önceden indirilmiş tekerlekler (kurulum paketine) | Çevrimdışı, tekrarlanabilir, `uv pip install --target` ile kilit dosyası | Platform başına paketleme betiği yazmak gerekir | Denenmedi |
| Nuitka | Derlenmiş çıktı | Lisansı AGPL-3.0; derlenmiş çıktının lisans etkisi doğrulanamadı; OCP gibi yerel eklentilerde tuzak dokümanı bulunamadı | Denenmedi, önerilmez (kanıt yok) |
| conda-pack / pixi | OCP conda-forge'da yaşıyor; pixi (BSD-3, 8030 yıldız) ve conda-pack (BSD-3) aktif | Ağır, conda ortamı kopyalama kırılganlığı; conda-forge OCP paketi doğrulanamadı | Denenmedi |

Kaynaklar: uv/PBS depoları https://github.com/astral-sh/uv , https://github.com/astral-sh/python-build-standalone (son sürüm 20261124); text-to-cad `cad_mcp` README https://github.com/earthtojake/text-to-cad/blob/main/packages/cad/src/cad_mcp/README.md ; pixi https://github.com/prefix-dev/pixi ; conda-pack https://github.com/conda/conda-pack ; Nuitka lisansı https://pypi.org/pypi/nuitka/json .

### 2.4 Öneri

1. **Birincil:** PyInstaller `--onedir`, çıktıyı Electron `extraResources` altına koy, uv kilit dosyasından üretilen sabit ortamla. CI'da her platformda aynı duman testi (spike 1).
2. **Yedek:** hata çıkarsa uv yönetimli ortam yolunu (text-to-cad modeli) aç; kişisel kullanımda ağ zaten var.
3. Her iki durumda: `ipython`, `jedi` vb. hariç tutmayı ancak duman testi yeşil kaldığı sürece dene; boyut kazancı öncelik değil.
4. Windows arm64 ve musl hedeflerini kapsam dışı yaz (OCP yok).

---

## 3. Arayüz, çekirdek ve MCP iletişimi

### 3.1 MCP spesifikasyonunun şu anki hali

Güncel sürüm **2026-07-28**. Taşıyıcılar: **stdio** (satır sınırlı JSON-RPC) ve **Streamable HTTP**. Bu sürümde değişenler: protokol düzeyinde oturumlar (`Mcp-Session-Id`) ve GET akışı kaldırıldı; her istek kendi `_meta` içinde protokol sürümünü taşıyor; sunucu istemciye bağımsız istek göndermiyor (örnekleme/sorgu "MRTR" ile sonuç içinde dönüyor); değişiklik bildirimleri `subscriptions/listen` isteğinin cevap akışında geliyor. Streamable HTTP güvenlik kuralları: sunucu **MUST** `Origin` başlığını doğrulayıp geçersizse 403 dönmeli (DNS rebinding), yerelde **SHOULD** yalnızca 127.0.0.1'e bağlanmalı, **SHOULD** kimlik doğrulamalı. stdio'da sunucu stdin kapanınca "promptly" çıkmalı ("the only portable [graceful-shutdown signal]"). Özel taşıyıcılar (Unix soketi, TCP) stdio çerçevelemesini yeniden kullanmalı. Kaynaklar: https://modelcontextprotocol.io/specification/2026-07-28/basic/transports , .../transports/streamable-http.md , .../transports/stdio.md

İstemci tarafı:
- Claude Code: stdio, http (önerilen uzak), sse (kullanımdan kalkmış), ws. `claude mcp add --transport http <ad> <url> --header "Authorization: Bearer ..."` ve `claude mcp add ... -- <komut> <arg>`. Kaynak: https://code.claude.com/docs/en/mcp
- Claude Desktop: yerel sunucuları `claude_desktop_config.json` içinde `command`/`args` ile (stdio) başlatıyor; belgedeki tek örnek stdio. Yani Desktop için pratik yol **stdio kısa programı (shim)**. Dosya yolları: macOS `~/Library/Application Support/Claude/claude_desktop_config.json`, Windows `%APPDATA%\Claude\...`, Linux `~/.config/Claude/...`. Kaynak: https://modelcontextprotocol.io/docs/develop/connect-local-servers . Desktop'ın uzak HTTP sunucularını yapılandırma dosyasından destekleyip desteklemediği bu sayfada yok (doğrulanamadı).
- Python SDK: PyPI `mcp` 2.3.0, `fastmcp` 4.2.6 (https://pypi.org/pypi/mcp/json). Bu sürümlerin 2026-07-28 spesifikasyonunu uyguladığı doğrulanamadı; spike 3'te denenmeli.

### 3.2 Önerilen desen: tek başsız daemon, üç kapı

```
Claude Code ──HTTP (Streamable, Bearer)──┐
Claude Desktop ─stdio─> cadai-mcp shim ──┤──> cadai-core daemon (Python, 127.0.0.1)
Electron arayüzü ─HTTP + SSE/WS──────────┘        |-- hat (aşamalar, hata durdurma)
                                                   |-- iş kuyruğu, olay günlüğü
                                                   |-- build123d/OCP işçi süreçleri
                                                   '-- SlicerBackend alt süreçleri
```

- Daemon arayüze bağlı değil; arayüz yalnızca bir istemci. Uygulama kapalıyken `cadai-mcp` shim'i (veya Claude Code HTTP'si) daemon'u başlatır/ona bağlanır. Pencere açıksa kullanıcı aynı olay akışını görür. Bu, "yerel kontrol portu" modelinin aynısı.
- Daemon bulma: kullanıcı veri dizininde bir "kapı dosyası" (port + token + sürüm). text-to-cad bunu uyguluyor: shim her istekte "server's door"dan HTTP uç noktasını ve token'ı soruyor, çalışan sunucu yoksa başlatıyor, eski sürümse durdurup yenisini başlatıyor, `initialize` için 20 sn bekliyor. Kaynak: https://github.com/earthtojake/text-to-cad/blob/main/packages/cad/src/cad_mcp/README.md
- Güvenlik: 127.0.0.1, rastgele token, `Origin` kontrolü (spesifikasyon şartı), kapı dosyası yalnızca kullanıcıya okunur izinli. Kod yürütme araçlarında sandbox boşlukları yaygın (build123d-mcp #314, mcp-for-blender #447; bkz. 01 raporu).
- Süreç ömrü: Electron ana süreci çekirdeği `--onedir` ikilisinden başlatır; çekirdek stdin kapanınca çıkar (spesifikasyonun taşınabilir sinyali) ve ebeveyn öldü mü kontrolü yapar; Windows'ta Job Object, POSIX'te süreç grubu ile ağaç öldürme. Ancak daemon'u MCP ya da kullanıcı başlattıysa arayüz kapanınca öldürülmemeli: sahiplik kapı dosyasında tutulur.
- Büyük veri: JSON-RPC'ye gömme; GLB/PNG dosya yolu veya `GET /artifacts/{id}` (ETag) ile akıt. Ağır CAD işleri ayrı işçi süreçte (build123d-mcp ADR-0002 çökme yalıtımı: https://github.com/pzfreo/build123d-mcp/blob/main/docs/adr/0002-worker-subprocess-crash-containment.md , 01 raporundan).

### 3.3 Örnek açık kaynak projeler (bu desenin parçaları)

- **text-to-cad `cad_server`**: bilgisayar başına tek daemon, görüntüleyici ve MCP uç noktası aynı dinleyicide, stdio shim, uv ile kurulum ve kendi güncellemesi. MIT. https://github.com/earthtojake/text-to-cad/blob/main/packages/cad/src/cad_server/README.md
- **OrcaSlicer resmi MCP**: GUI sürecinin içinde, yalnızca loopback, bearer token, varsayılan port 13619, `--mcp-stdio` köprüsü; **başsız değil** (03 raporu). Ders: daemon'u arayüzün içine gömme.
- **openscad-studio** (Tauri 2, GPL-2.0): masaüstünde harici ajanlar için localhost MCP sunucusu açıyor; masaüstü uygulaması yalnızca macOS. https://github.com/zacharyfmarion/openscad-studio
- **freecad-mcp** (MIT): FreeCAD içinde RPC sunucusu + ayrı MCP sunucusu; en çok yorum alan açık issue başsız çalışma isteği (#14) (01 raporu).
- **SolidCraft** (bu oturumdaki sunucu): pencere açıkken kullanıcı modeli izliyor, değilse başsız oturum kuruyor; kontrol portu `127.0.0.1:27878` (araç talimatından, kod incelenmedi). Aynı ürünün modeli.

Çıkarım: ayrı bir "UI ↔ çekirdek" protokolü icat etme; arayüz çekirdeğin MCP araçlarıyla aynı komut katmanını çağıran ince bir HTTP/SSE yüzeyi kullansın, böylece Claude'un yaptığı her şey arayüzde görünür.

---

## 4. 3D görüntüleyici

### 4.1 Sürümler (npm, 2026-12-01)

`three` 0.187.0 (2026-10-30), `@react-three/fiber` 9.8.2 (React >=19 <19.4), `@react-three/drei` 10.7.9, `three-mesh-bvh` 0.10.0 (2026-11-24), `@gltf-transform/core` 4.5.1, `three-cad-viewer` 5.2.2 (2026-12-01, MIT, `three` 0.187.0'a sabit), `gcode-preview` 2.18.0 (2024-08-12) ve 3.0.0-alpha.7 (2026-10-25). Kaynak: https://registry.npmjs.org/ altında ilgili paket sayfaları.

### 4.2 B-rep: tessellation çekirdekte mi, tarayıcıda OCCT mi?

**Çekirdekte yap, GLB (veya üçgen/kenar JSON) gönder.** Gerekçe:
- Tarayıcıda OCCT için canlı bir yol yok: `opencascade.js` son GitHub itme 2023-08-15, npm kararlı sürümü 2020, LGPL-2.1; `occt-import-js` son itme 2024-12-03, yalnızca içe aktarma (BREP/STEP/IGES), LGPL-2.1. Kaynaklar: https://github.com/donalffons/opencascade.js , https://github.com/kovacsv/occt-import-js . (`replicad` 1.2.1 Kasım 2026'da güncel ama ayrı bir JS CAD çekirdeği; bu proje için konu dışı.)
- Çekirdek zaten OCP ile B-rep'i tutuyor; ikinci bir OCCT kopyası (WASM) yüzey/kenar kimliklerini senkron tutma sorunu yaratır. Çıkarım.
- Kanıt: Zoo uygulaması geometri motorunu bulutta tutup arayüze video akışı veriyor (arayüz yalnızca three.js ile kamera/UI), `three-cad-viewer` tessellate edilmiş veri alıyor (vertices/triangles/normals/edges), text-to-cad STEP'i motor tarafında sunuyor. Kaynaklar: https://github.com/KittyCAD/modeling-app , https://github.com/bernhard-42/three-cad-viewer , https://github.com/earthtojake/text-to-cad/blob/main/packages/cad/src/cad_server/README.md
- Tasarım: GLB yüzeyleri + ayrı "topoloji haritası" JSON (üçgen aralığı -> B-rep yüz id, kenar çizgileri, ölçü adayları). Böylece seçilen yüz/kenar çekirdeğe geri adreslenir. Çıkarım.

### 4.3 Kütüphane eşlemesi

| İhtiyaç | Aday | Not |
|---|---|---|
| Hazır CAD görüntüleyici (kesit, patlatma, mesafe, özellik, ağaç) | `three-cad-viewer` 5.2.2 (MIT) | Kesit "clip" sekmesi, patlatma, mesafe aracı var; tek kare ölçü etiketleri derinliği belirsiz (README yalnızca "distance" anahtarını anıyor). Kullanıcı yok görünüyor, 400 yıldız. Kaynak: https://github.com/bernhard-42/three-cad-viewer |
| Üçgen verisini üreten Python tarafı | `ocp-tessellate` 3.7.0 (PyPI'de var) | Bu paketin `three-cad-viewer` ile ilişkisi bu raporda doğrulanamadı |
| STL/3MF/GLB yükleme | three.js `STLLoader`, `3MFLoader`, `GLTFLoader` | r180-r187 geçiş notlarında bunları etkileyen değişiklik yok (https://github.com/mrdoob/three.js/wiki/Migration-Guide). Çekirdek GLB'ye normalize etsin; 3MF'i yalnızca çıktı olarak ver. |
| Büyük mesh | `three-mesh-bvh` (MIT, aktif); GLB sıkıştırma için `@gltf-transform` (Draco/meshopt) | Büyük mesh performansı bu raporda ölçülmedi |
| Kesit düzlemi | three.js yerleşik kırpma düzlemleri + damgalı kapak; `three-cad-viewer` içinde var | |
| Ölçü etiketleri | three.js CSS2DRenderer (addon) | Bu araştırmada açılmadı; çekirdekten gelen ölçüleri HTML etiket olarak yerleştirmek yeterli |
| Sarkma (overhang) ısı haritası | Hazır kütüphane bulunamadı | Çekirdek yüz başına eğim/ısı değerini hesaplar; arayüz köşe rengi veya `Lut` ile boyar. Çıkarım. |
| G-code katman önizlemesi | `gcode-preview` (MIT) | Uyarı aşağıda |
| React sarmalayıcı | R3F 9.8.2 + drei 10.7.9 | Gerekli değil: Zoo ham `three` kullanıyor; imperatif bir görüntüleyici modülü büyük meshte ve `three-cad-viewer` entegrasyonunda daha basit. Çıkarım. |

**`gcode-preview` sürüm uyarısı:** 2.18.0 `three ^0.159.0`'a bağımlı (2024), 3.0.0-alpha.7 `three >=0.166.0 <0.186.0` istiyor; güncel `three` 0.187.0 ve `three-cad-viewer` 0.187.0'a sabit. Aynı pakette iki `three` kopyası veya uyumsuz aralık riski var. Seçenekler: (a) G-code'u çekirdekte ayrıştırıp katman başına çizgi/tüp GLB'si olarak göndermek (tek `three` sürümü), (b) `gcode-preview`'i ayrı bir iframe/bundle'da kendi `three` sürümüyle çalıştırmak. Depo aktif (son itme 2026-11-23, 205 yıldız, 100% test kapsamı CI şartı), ama 3.0 hâlâ alfa. Kaynaklar: https://registry.npmjs.org/gcode-preview , https://github.com/xyz-tools/gcode-preview

### 4.4 WebGL mi WebGPU mu

`WebGPURenderer`, WebGPU yoksa WebGL2 arka ucuna düşer (`forceWebGL` seçeneği var): https://threejs.org/docs/pages/WebGPURenderer.html . Ama Linux WebKitGTK'de WebGPU görünmüyor ve Electron'un Linux'taki WebGPU durumu doğrulanamadı. Öneri: `WebGLRenderer` ile başla, WebGPU'yu istenirse sonra dene. `three-cad-viewer` zaten WebGL tabanlı.

---

## 5. Slicer: komut satırı seçenekleri ve "her zaman güncel" stratejisi

### 5.1 Motorların durumu (2026-12-01)

| Motor | Sürüm / bakım | Başsız CLI | Lisans | Not |
|---|---|---|---|---|
| OrcaSlicer | v2.5.3 (2026-11-28); varlıklar: macOS universal .dmg 365 MB, Windows x64 portable .zip 202 MB ve installer, Linux AppImage (Ubuntu 24.04, x86_64 ve aarch64) ~200 MB, flatpak; her varlıkta GitHub API'sinde `sha256` özeti | Var, aktif bakım; ama 03 raporundaki sessiz hatalar (kalıtım, #15450, #15604) | AGPL-3.0 | 72 vendor profil dizini (03). Linux'ta ekran gerektirip gerektirmediği resmi belgede yok; üçüncü taraf bir MCP sarmalayıcı bazı derlemelerin `xvfb-run` istediğini söylüyor (doğrulanamadı) |
| PrusaSlicer | 2.9.7 (2026-11-02); 3.0 alfa | Var; sistem profilini isimle seçme belgesiz, `.ini` gerekir (03) | AGPL-3.0 | Varlıklar: setup.exe 97 MB, dmg 142 MB, zip 107 MB (Linux AppImage bu API çıktısında görünmedi) |
| CuraEngine / Cura | CuraEngine depo aktif (2026-12-01); Cura 5.14.0 (2026-11-05) | `CuraEngine slice -j` | AGPL-3.0 (motor) | Farklı profil biçimi, Orca profilleri kullanılamaz (03) |
| Bambu Studio | v02.09.02.62 (2026-11-24) | Orca'nın atası | AGPL-3.0 | Bambu odaklı |
| SuperSlicer | Sürüm 2.7.61.9 görüldü (üçüncü taraf özeti), kesin tarih doğrulanamadı; 2.5 dalı yalnızca hata düzeltme | Doğrulanamadı | AGPL-3.0 (kaynak: depo etiketi doğrulanmadı) | Güvenilir bakım kanıtı yok, önerilmez |
| Kiri:Moto motoru (`GridSpace/grid-apps`) | MIT, depo aktif (2026-11-24) | Belgede CLI var ama "docs.grid.space'te belgelenmemiş" (forum); sözdizimi doğrulanamadı | MIT | Profil ekosistemi dar (kendi aygıt tanımları), Orca/Prusa profilleriyle karşılaştırılamaz |

Kaynaklar: https://api.github.com/repos/OrcaSlicer/OrcaSlicer/releases/latest , https://api.github.com/repos/prusa3d/PrusaSlicer/releases/latest , https://github.com/Ultimaker/Cura/releases , https://github.com/bambulab/BambuStudio/releases , https://github.com/GridSpace/grid-apps , https://docs.grid.space/projects/kiri-moto/apis , https://forum.grid.space/t/kiri-moto-as-a-cli-cam-software/363 , https://github.com/supermerill/SuperSlicer/releases , https://www.orcaslicer.com/wiki/cli/cli_mode

Sonuç (03 ile tutarlı): yazıcıdan bağımsız, geniş profil, başsız CLI birleşiminde **OrcaSlicer** tek gerçekçi birincil seçim; **PrusaSlicer** ikinci arka uç adayı, başka bir şey değil. Lisans: ayrı süreç olarak çağırmak AGPL'yi cadai-maker'a taşımaz (03 raporundaki FSF çıkarımı; hukuki görüş değildir).

### 5.2 Kullanıcının kurulu slicer'ı mı, uygulamanın yönettiği mi?

| | Kurulu slicer'ı bul ve kullan | Uygulama yönetimli, sürüm sabitli |
|---|---|---|
| Güncellik | Kullanıcının kendi güncellemesine bağlı; 2.4.2 gibi hatalı sürüm gelebilir | Uygulama istediği sürümü getirir |
| Tekrarlanabilirlik | Zayıf: kaynağı, profil JSON'u, sürüm belirsiz | Güçlü: sürüm + özet + profil etiketi her çıktıya yazılır |
| Kurulum | Yok | İndirme ~200-360 MB |
| Konumlar | Platforma göre değişir, bulmak kırılgan | Kendi dizinin |
| Risk | CLI'nin sessiz yanlış çıktısını fark etmek zor (03: 2.4.2 çıkış 0 ile 200 °C yerine doğru 220 °C) | Güncelleme hatalıysa geri dönüş mümkün |

**Öneri (çıkarım, 03 rapor bulgularına dayanır): uygulama yönetimli** birincil; kullanıcı kendi slicer'ını "kendi slicer'ımı kullan" seçeneği olarak gösterebilir, ama o da aynı duman testinden geçmedikçe etkinleşmez.

### 5.3 Güncelleme akışı

1. **Yoklama:** `GET https://api.github.com/repos/OrcaSlicer/OrcaSlicer/releases/latest` (kimliksiz sınır 60 istek/saat, kişisel kullanıma yeter; yeterliyse `If-None-Match`). `prerelease` ve taslakları ele; varlığı platform ve mimariye göre eşle (ad kalıpları: `*_Mac_universal_*.dmg`, `*_Windows_*_x64_portable.zip`, `*_Linux_AppImage_Ubuntu2404_*.AppImage`).
2. **İndir ve doğrula:** API'nin her varlık için döndürdüğü `digest: sha256:...` ile eşleştir (2.5.3 için gözlendi). macOS'ta 03 raporu noterli imzayı da doğruladı.
3. **Hazırla:** `slicers/orca/2.5.3/` altına çıkar (zip aç / AppImage `--appimage-extract` veya FUSE / dmg'yi bağlayıp kopyala). Aynı sürümün profil JSON'larını aynı git etiketinden al (03: v2.5.x paketinde yalnızca `.opc` var, JSON yok) ve özetini kaydet.
4. **Duman testi** (5.4). Geçerse `current` işaretçisini atomik değiştir; başarısızsa `current` önceki sürümde kalır, yeni sürüm "karantinada" işaretlenir ve hata raporlanır.
5. **Geri dönüş:** en az bir önceki sürümü tut. Etkinleştirmeden önce her işe sürüm ve özet yazılır (03 önerisi 4).
6. **Kullanıcı onayı:** yeni sürüme otomatik geçişi varsayılan yapma; "yeni sürüm hazır, testi geçti, etkinleştir" bildirimi daha güvenli (çıkarım; Orca haftalık yama sürümü çıkarıyor: 2.5.0-2.5.3 Kasım'da).

### 5.4 Asgari duman testi (benim tasarımım; 03 bulgularından türetildi)

Sabit girdiler: 20 mm küp STL, üç profil (makine, proses, filament) ve sabit geçersiz kılmalar; `--curr-bed-type` açık verilmiş. Her sürümde aynı:

1. **Çıkış kodu = 0** ve `--strict` ile temiz; `--export-statistics` dosyası (2.5.x'te var) oluşmuş ve ayrıştırılabilir.
2. **Profil çözümleme doğruluğu (2.4.2 hatasını yakalayan test):** G-code sonundaki ayar dökümünü oku; `nozzle_temperature`, `bed_temperature`, `filament_max_volumetric_speed`, `layer_height`, `nozzle_diameter`, `printable_area` ve `curr_bed_type` değerlerini **uygulamanın kendi bağımsız profil çözücüsünün** değerleriyle karşılaştır. (2.4.2'de 200 °C ve 2 mm³/s çıktı, doğru değerler 220 °C ve 12 mm³/s.) Çıkış kodu 0 tek başına kanıt değil.
3. **Negatif kontrol:** test düzeneğini bilinen hatalı sürümle (2.4.2) bir kez çalıştırıp testin kırmızı verdiğini göster; kırmızı vermeyen test güvenilmezdir (text-to-cad SKILL.md kuralı: "never trust a check you haven't seen fail" ruhu: https://github.com/earthtojake/text-to-cad/blob/main/skills/cad/SKILL.md).
4. **Geometrik sağlık:** katman sayısı = yükseklik / katman yüksekliği (±1), G-code sınırları tabla içinde, `M104/M109` ve `M140/M190` komutları var, gerçek filament uzunluğu > 0, süre ve ağırlık mutlak aralıkta (önceki sürüme göre ±%10 gibi; eşik elle kalibre edilmeli).
5. **Önceki sürümle altın karşılaştırma:** aynı girdide yeni ve eski sürümün çözülmüş ayar dökümleri arasındaki farkları listele; beklenmeyen fark varsa etkinleştirme.
6. **Uyumsuzluk testi:** bilerek yanlış makine+proses vererek reddedildiğini (çıkış kodu sıfır dışı) doğrula (03: #15450 benzeri sessiz kabul riski).
7. **Başsız çalışma:** Linux'ta ekran olmayan ortamda (CI veya `DISPLAY` boş) çalıştığını doğrula; çalışmazsa `xvfb-run` yedeği (resmi belgede yok, doğrulanamadı).
8. **macOS notu:** `result.json` yazılmıyor (03), bu yüzden hata nedenini çıkış kodundan ve stderr'den al.

---

## 6. Benzer masaüstü uygulamaları

| Uygulama | Çatı ve mimari | Not |
|---|---|---|
| **Zoo Design Studio** (`KittyCAD/modeling-app`, MIT) | Electron (`electron ^40.8.5`, `electron-forge`, `electron-builder`, `electron-updater`), React 19, `three ^0.187.0`, XState, CodeMirror; geometri motoru bulutta, 3D görünüm WebSocket ile gelen video akışı | https://github.com/KittyCAD/modeling-app (package.json, README). Tauri'den geçiş olup olmadığına dair Zoo kaynağı bulunamadı |
| **Studio** (`amywork777/studio`, MIT) | T3 Code (`pingdotgg/t3code`) çatalı; Electron 44.10.1, `electron-updater`, `electron-builder`; text-to-cad alt modül olarak, "uygulama kendi CAD araçlarının kopyasını gönderir" ve verisini `~/.text-to-cad-studio` altında tutar; Mac ve Windows için indirme (Linux yok) | https://github.com/amywork777/studio |
| **text-to-cad** (MIT) | Masaüstü uygulaması değil; `cad` PyPI paketi, uv ile kurulan yerel daemon, HTTP görüntüleyici, stdio MCP shim | 01 raporu ve yukarı |
| **openscad-studio** (GPL-2.0) | Tauri 2 + React; masaüstü yalnızca macOS; localhost MCP | https://github.com/zacharyfmarion/openscad-studio |
| **CADAM** (GPL-3.0) | Masaüstü yok; React 19 web uygulaması, OpenSCAD WASM, Supabase | masaüstü sürümü bulunamadı; 01 raporu |
| **OpenCode** (AI kodlama) | Tauri'den Electron'a geçti, gerekçe WebKit performansı ve yan süreç başlangıcı | https://dev.to/brendonovich/moving-opencode-desktop-to-electron-4hip |

Okuma: AI + CAD alanında masaüstü uygulaması yapan iki ciddi açık kaynak proje (Zoo, Studio) Electron seçmiş; Tauri'yi seçen tek örnek (openscad-studio) masaüstünü yalnızca macOS'ta sunuyor. Bu bir nedensellik kanıtı değil, ama Linux'ta Tauri 3D'sinin zorluğuyla uyumlu bir örüntü (çıkarım).

---

## 7. Önerilen yığın

| Katman | Seçim | Gerekçe |
|---|---|---|
| Masaüstü kabuk | Electron 45.x (kararlı hatta sabitle), `electron-builder` 26.x | Tutarlı Chromium; benzer ürünlerin seçimi |
| Arayüz | Vite + React 19 + TypeScript, panel/aşama/rapor ekranları | Geliştirici makinesi hazır (node 26, pnpm) |
| 3D | Ham `three` 0.187 + `three-cad-viewer` (veya onun fikirleriyle kendi görüntüleyicin), `three-mesh-bvh`, GLB; WebGLRenderer | WebGL2 taban; R3F zorunlu değil |
| Tessellation | Çekirdekte (OCP), GLB + topoloji haritası | Tarayıcıda OCCT canlı değil |
| G-code önizleme | Çekirdekte ayrıştırıp GLB/çizgi katmanları (öncelik) veya yalıtılmış `gcode-preview` | `three` sürüm çakışması riski |
| Çekirdek | Python 3.12, build123d/OCP, trimesh, manifold3d, tek başsız daemon | |
| Paketleme | PyInstaller `--onedir` (+ `--collect-all lib3mf`); yedek: uv yönetimli ortam | Yerel denendi (macOS) |
| İletişim | Daemon: HTTP+SSE/WebSocket (arayüz), Streamable HTTP MCP (Claude Code), stdio shim (Claude Desktop); 127.0.0.1, token, Origin kontrolü | MCP 2026-07-28 şartları |
| Slicer | Uygulama yönetimli OrcaSlicer ≥ 2.5.3, `SlicerBackend` arkasında; GitHub API ile güncelleme, sha256 doğrulama, duman testi, atomik geçiş, geri dönüş | 03 bulguları |
| CI | GitHub Actions: `macos-15`, `ubuntu-24.04`, `windows-2025` (+ isteğe bağlı Intel Mac, Linux arm64) | Etiketler 2026-12-01 resmi sayfasından |
| İmza/güncelleme | Kişisel: ad-hoc imza, GitHub Release + özel basit güncelleyici (veya yerel derleme); Developer ID olmadan Squirrel.Mac güncellemesine güvenme | Electron belgesi |

## 8. Riskler

1. **PyInstaller ile OCP/lib3mf kırılganlığı** (Linux ve Windows'ta denenmedi); sürüm yükseltmelerinde `collect-all` kırılabilir. Azaltma: duman testi CI'da her sürümde; yedek uv yolu.
2. **Çekirdek paketi 370 MB**, ilk açılış 25-35 sn (yerel ölçüm, nedeni bilinmiyor). Azaltma: boyut kırpma, ısınma çağrısı, ilk açılışta ilerleme göstergesi.
3. **Electron yükseltme borcu** (8 haftalık ana sürümler, son 3 destekli). Azaltma: yalnızca yerel içerik yükle, sabit sürümde kal, düzenli aralıkla bir yükseltme.
4. **macOS imza ve güncelleme:** imzasız ortamda otomatik güncelleme çalışmaz (Electron belgesi). Azaltma: özel güncelleyici veya yerel derleme (spike 5).
5. **Orca CLI davranış kayması** (03: sessiz yanlış çıktı). Azaltma: duman testi, sürüm sabitleme, her işe sürüm/özet yazmak.
6. **MCP sürüm kayması:** 2026-07-28 spesifikasyonu eski oturumlu davranışı kaldırdı; Python SDK'nın ve Claude istemcilerinin uyumu doğrulanamadı. Azaltma: spike 3, stdio shim'i bağımsız ince tutmak.
7. **Yerel HTTP kapı:** DNS rebinding ve diğer yerel süreçlerin kötüye kullanımı. Azaltma: token + Origin + 127.0.0.1.
8. **Linux/Windows GPU çeşitliliği** yalnızca Mac'te geliştirdiğin için geç fark edilir. Azaltma: CI'da yazılım render ile görsel regresyon, gerçek donanımda elle test.
9. **AGPL:** slicer'ı ayrı süreç olarak çağırmak yeterli görünüyor (03), ama slicer'ı uygulamaya gömüp dağıtırsan yükümlülüklerin ayrıca değerlendirilmesi gerekir (hukuki görüş değildir).
10. **`gcode-preview` / `three` sürüm çakışması** (bölüm 4.3).

## 9. İlk hafta kanıt denemeleri (spike)

**Spike 1: Çekirdeği üç platformda dondur (1 gün).**
Yap: yukarıdaki yerel denemeyi GitHub Actions matrisine taşı (`macos-15`, `ubuntu-24.04`, `windows-2025`, istersen `macos-15-intel` ve `ubuntu-24.04-arm`): PyInstaller `--onedir --collect-all lib3mf --collect-all build123d`; betik kutu-silindir üretip STEP + STL + GLB yazar, trimesh ve manifold3d çağırır.
Geçme ölçütü: her hedefte çıkış 0; hacim 3497.35 ± 0.01; `is_watertight` doğru; ısınmış ikinci çalıştırma < 3 sn; açılmış boyut ve `tar.gz` boyutu kaydedilir (mac arm64 referansı: 373 MB / 129 MB); hiçbir hedefte elle `--hidden-import` eklemeden geçemiyorsa hangi bayraklar gerektiği belgelenir.

**Spike 2: Görüntüleyici tutarlılığı (1 gün).**
Yap: Electron'da `three` + `three-cad-viewer` ile 1 milyon üçgenli GLB, kesit düzlemi, yüz seçimi ve köşe rengiyle sarkma haritası. Kontrol olarak aynı sayfayı Tauri/WKWebView'de macOS'ta aç.
Geçme ölçütü: M4'te 1 M üçgen yükleme < 3 sn ve yörünge dönüşü ≥ 30 fps; WebGL2 bağlamı üç CI platformunda oluşuyor ve ekran görüntüsü karşılaştırması eşik içinde; kesit ve seçim çalışıyor; Tauri kontrolünden kare hızı farkı ölçülmüş ve rapora yazılmış (Linux için gerçek donanım yoksa "ölçülemedi" diye açıkça not düşülür).

**Spike 3: Tek daemon, üç kapı (1-1,5 gün).**
Yap: minimal Python daemon: 127.0.0.1'de arayüz için HTTP+SSE ve Streamable HTTP MCP, bir de stdio shim; iki sahte aşama ve bir "hata → dur → düzelt → devam" akışı. Python `mcp`/`fastmcp` sürümünün 2026-07-28 ile çalıştığını sına.
Geçme ölçütü: `claude mcp add --transport http` ile bearer başlığı kullanılarak bağlanır ve araç çağrılır; Claude Desktop shim ile bağlanır; araç çağrısı arayüz SSE akışında < 500 ms içinde aşama değişimi olarak görünür; yabancı `Origin` ile istek 403 alır; arayüz kapatılınca daemon yaşar; shim daemon yokken başlatır; stdin kapanınca çocuk süreç 2 sn içinde çıkar ve süreç listesinde yetim kalmaz (macOS, Linux, Windows).

**Spike 4: Slicer yöneticisi ve duman testi (1 gün).**
Yap: GitHub API'den platform varlığını bulan, `sha256` özetini doğrulayan, sürüm dizinine açan, 5.4'teki testi çalıştıran ve `current` işaretçisini atomik değiştiren bir betik; Orca 2.5.3 ile yeşil, 2.4.2 ile kırmızı.
Geçme ölçütü: 2.5.3 yeşil; 2.4.2 çalıştırılınca kalıtım sorunu (sıcaklık/hacimsel hız farkı) nedeniyle test kırmızı; bozuk indirme (özet uyuşmuyor) reddedilir; yeni sürüm testten kalırsa `current` önceki sürümde kalır; macOS dışında Linux'ta başsız (ekran yok) sonuç kaydedilir.

**Spike 5: İmzasız dağıtım ve güncelleme (0,5 gün).**
Yap: ad-hoc imzalı Electron paketini zip'le, `com.apple.quarantine` özniteliği ekleyerek (indirme benzetimi) aç; ayrıca GitHub Release'ten özel güncelleyici akışı dene.
Geçme ölçütü: kullanıcı adımları sayılır ve ≤ 3 manuel adımla uygulama açılır (yoksa belgelenir); özel güncelleyici yeni sürümü indirir, özetini doğrular, uygulamayı yeniden başlatır ve geri dönüş mümkündür; `electron-updater`'ın imzasız macOS'ta çalışmadığı (beklenen) not edilir.

## 10. Belirsizlikler ve eksikler

- Linux ve Windows'ta PyInstaller denemesi yapılmadı; boyutlar yalnızca macOS arm64'e ait.
- İlk açılışın 25-35 sn sürmesinin nedeni bilinmiyor.
- Tauri'nin macOS/Linux'ta three.js kare hızı farkı ölçülmedi; kanıt dokümana, issue'lara ve tek anekdota dayanıyor.
- `electron-updater`'ın Linux hedefleri ve imzasız Windows güncellemesi doğrulanamadı (belge sayfaları açılmadı).
- Tauri güncelleyicisinin ad-hoc imzalı macOS uygulamasında yerinde güncelleme yapıp yapmadığı doğrulanamadı.
- Wails v3 kararlılık etiketi, Flutter'da gömülü web görünümü durumu ve PySide6 lisansı doğrulanamadı.
- Python `mcp` 2.3.0 / `fastmcp` 4.2.6'nın 2026-07-28 spesifikasyonuna uyumu doğrulanamadı; Claude Desktop'ın uzak HTTP yapılandırması doğrulanamadı.
- Orca'nın Linux'ta ekran gerektirip gerektirmediği resmi olarak doğrulanamadı.
- SuperSlicer'ın son sürüm tarihi ve Kiri:Moto CLI sözdizimi doğrulanamadı; Nuitka çıktısının lisans etkisi ve conda-forge OCP durumu doğrulanamadı.
- `three-cad-viewer` ve `ocp-tessellate` ilişkisi ile ölçü etiketi yeteneği doğrulanamadı; CSS2DRenderer bu araştırmada açılmadı.
- Zoo'nun Tauri'den Electron'a geçip geçmediği ve gerekçesi doğrulanamadı.
- GitHub kimliksiz API sınırı araştırma sırasında doldu; bazı depo sayıları (ör. Orca profil dizini sayısı) bu rapor için yeniden çekilemedi, 03 raporundaki değerler kullanıldı.

## Kaynaklar

- Electron: https://registry.npmjs.org/electron , https://raw.githubusercontent.com/electron/electron/main/docs/tutorial/electron-timelines.md , https://www.electronjs.org/docs/latest/api/auto-updater , https://www.electronjs.org/docs/latest/tutorial/code-signing , https://github.com/electron/electron/releases/tag/v45.5.0
- Tauri: https://v2.tauri.app/develop/sidecar/ , https://v2.tauri.app/plugin/updater/ , https://v2.tauri.app/distribute/sign/macos/ , https://v2.tauri.app/develop/debug/linux-graphics/ , https://v2.tauri.app/reference/webview-versions/ , https://v2.tauri.app/start/prerequisites/ , https://github.com/tauri-apps/tauri/issues/9394 , https://crates.io/api/v1/crates/tauri
- WebKitGTK/WKWebView: https://webkitgtk.org/2025/11/26/webkitgtk-2.50.html , https://webkitgtk.org/2026/03/18/webkitgtk-2.52-highlights.html , https://bugs.webkit.org/show_bug.cgi?id=257694 , https://docs.rs/crate/tauri-plugin-macos-fps/0.1.0 , https://forum.babylonjs.com/t/performance-between-safari-and-wkwebview-tauri/60811
- Yan süreç yetimleri: https://timetobuildbob.github.io/blog/the-launcher-is-not-the-process/ , https://stuffbucket.github.io/skills/catalog/tauri-sidecar/
- OpenCode geçişi: https://dev.to/brendonovich/moving-opencode-desktop-to-electron-4hip
- Wails / Flutter / PySide: https://github.com/wailsapp/wails/releases/tag/v3.1.0 , https://storage.googleapis.com/flutter_infra_release/releases/releases_linux.json , https://pypi.org/pypi/PySide6/json , https://pypi.org/pypi/PySide6-Essentials/json , https://pypi.org/pypi/PySide6-Addons/json , https://forum.qt.io/topic/158744/pyside-6-missing-libwebgl-so
- Paketleme: https://pypi.org/pypi/cadquery-ocp/json , https://pypi.org/pypi/build123d/json , https://pypi.org/pypi/manifold3d/json , https://pypi.org/pypi/trimesh/json , https://pypi.org/pypi/pyinstaller/json , https://pypi.org/pypi/nuitka/json , https://github.com/CadQuery/cadquery/issues/1655 , https://github.com/CadQuery/OCP/issues/133 , https://github.com/astral-sh/python-build-standalone , https://github.com/prefix-dev/pixi , https://github.com/conda/conda-pack
- GitHub Actions: https://docs.github.com/en/actions/reference/runners/github-hosted-runners
- MCP: https://modelcontextprotocol.io/specification/2026-07-28/basic/transports , https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http.md , https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio.md , https://code.claude.com/docs/en/mcp , https://modelcontextprotocol.io/docs/develop/connect-local-servers , https://pypi.org/pypi/mcp/json
- Benzer uygulamalar: https://github.com/KittyCAD/modeling-app , https://github.com/amywork777/studio , https://github.com/earthtojake/text-to-cad , https://github.com/zacharyfmarion/openscad-studio , https://github.com/Adam-CAD/CADAM
- Görüntüleyici: https://github.com/bernhard-42/three-cad-viewer , https://github.com/xyz-tools/gcode-preview , https://registry.npmjs.org/gcode-preview , https://github.com/kovacsv/occt-import-js , https://github.com/donalffons/opencascade.js , https://threejs.org/docs/pages/WebGPURenderer.html , https://github.com/mrdoob/three.js/wiki/Migration-Guide
- Slicer: https://api.github.com/repos/OrcaSlicer/OrcaSlicer/releases/latest , https://api.github.com/repos/prusa3d/PrusaSlicer/releases/latest , https://github.com/Ultimaker/Cura/releases , https://github.com/bambulab/BambuStudio/releases , https://github.com/GridSpace/grid-apps , https://docs.grid.space/projects/kiri-moto/apis , https://forum.grid.space/t/kiri-moto-as-a-cli-cam-software/363 , https://www.orcaslicer.com/wiki/cli/cli_mode
- Önceki raporlar: `docs/research/03-slicer-karari.md`, `docs/research/01-rakipler-github.md`

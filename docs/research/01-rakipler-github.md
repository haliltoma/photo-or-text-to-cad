# 01 - Rakip araştırması: GitHub depoları (CAD MCP, text-to-CAD, slicer/yazıcı MCP)

Araştırma tarihi: 2026-12-01. Hazırlayan: araştırma ajanı.

## Yöntem ve güven düzeyi

- Yıldız, fork, lisans, `pushed_at` değerleri 2026-12-01 günü GitHub REST API'sinden (`api.github.com/repos/<sahip>/<depo>`) anonim olarak alındı.
- "Son commit" değeri, varsayılan dalın sığ klonundaki son commit tarihidir (21 depo klonlandı ve dosyaları yerelde okundu). `pushed_at` başka dalları da kapsadığı için bazen daha yenidir.
- "Okundu" işaretli depolarda README, klasör yapısı ve tool tanımlarının bulunduğu kaynak dosyalar yerelde açıldı. "Okunmadı" işaretli depolar için yalnızca API meta verisi veya arama özeti vardır; bunlara dayanan iddialar ayrıca işaretlendi.
- Issue listeleri GitHub web sayfasından, yoruma göre sıralı ilk sayfa olarak alındı (API kotası dolduğu için). Issue gövdeleri yalnızca iki tanesinde okundu (text-to-cad #992, mcp-for-blender #347).
- Hiçbir depo çalıştırılmadı; performans ve kalite iddiaları projelerin kendi beyanıdır.
- "Çıkarım" diye işaretlenen cümleler benim yorumumdur, kaynakta yazmaz.

## Kısa cevap

Alanın açık ara en büyük ve en olgun açık kaynak projesi `earthtojake/text-to-cad` (27.9k yıldız, MIT): MCP tool yığını yerine tek bir `cad` komut satırı ve 8 "skill" dosyasıyla çalışıyor, build123d/OpenCASCADE kullanıyor, basılabilirlik kontrolü ve OrcaSlicer ile dilimleme adımı var. MCP tarafında en ciddi mühendislik `pzfreo/build123d-mcp` (Apache-2.0) ve `RobertCoop/openscad-mcp` (MIT) depolarında; ikisi de render + ölçüm + basılabilirlik + hata onarımını aynı sunucuda topluyor. Slicer/yazıcı tarafı zayıf: Creality K2 ve Creality Print için donanımda doğrulanmış açık bir çözüm bulamadım. Uçtan uca iddiası olan `codeofaxel/Kiln` 890 tool ile ters örnek niteliğinde ve AGPL.

---

## 1. CAD için MCP sunucuları

### 1.1 pzfreo/build123d-mcp (okundu)

- URL: https://github.com/pzfreo/build123d-mcp
- 175 yıldız, 25 fork, Apache-2.0, Python. Son commit 2026-11-19, `pushed_at` 2026-11-21. Aktif. Oluşturulma 2026-04-30.
- CAD çekirdeği: build123d (>=0.10,<0.14) üzerinden OpenCASCADE. Render VTK ile, 2B çizim rasterı resvg-py ile (`pyproject.toml`).
- Mimari: kalıcı Python oturumu. Ana tool `execute(code)`; yanında `render_view`, `measure`, `validate`, `inspect_part`, `inspect_features`, `diff_step`, `edit_feature`, `import_cad_file`, `export`, `clearance`, `interference`, `cross_sections`, `save_snapshot`/`restore_snapshot`/`diff_snapshot`, `last_error`, `repair_hints`, `design_audit`, `verify_spec`, `install_skill` ve çizim tool'ları. Kaynak: https://github.com/pzfreo/build123d-mcp/blob/main/llms.md
- Tool sayısı: projenin kendi belgesi varsayılan yüzeyi "yaklaşık 38 tool" diye veriyor ve 18-20'ye indirmeyi öneriyor; gerekçe "schema cost and tool-selection errors". Kaynak: https://github.com/pzfreo/build123d-mcp/blob/main/docs/tool-surface-consolidation-proposal.md (2026-07-11), ilgili issue https://github.com/pzfreo/build123d-mcp/issues/421
- Görsel geri bildirim: `render_view` PNG/SVG/DXF; yön önayarları, kesit düzlemi (`clip_plane`), nesne etiketleme, yüz/kenar vurgulama (`highlights`, "edge 5 filletlenecek kenar mı" kontrolü için). Pencere boyutu kaynakta 800x600 sabit (`tools/render.py`, `SetSize(800, 600)`). Çıktı, dosya yolu taşıyan `[SEND: /tmp/...png]` metin işaretçisi olarak dönüyor; bu davranış tartışmalı (issue #289).
- Hata/onarım döngüsü: başarısız `execute` oturum durumunu ilerletmiyor; `last_error`, `repair_hints`, `validate`, anlık görüntüye geri dönüş var. Ağır işler alt süreçte, zaman bütçesiyle çalışıyor (`tools/_budget.py`, `docs/adr/0002-worker-subprocess-crash-containment.md`).
- Token verimliliği: analiz fonksiyonları (`measure`, `clearance`, `find_holes`...) `execute` içinden çağrılıp Python nesnesi döndürüyor; model sayıları bir tool çıktısından okuyup diğerine yeniden yazmıyor (`llms.md`, "Analysis composes in code"). `inspect_features` kompakt envanter veriyor, ayrıntı aile veya id ile açılıyor.
- Güvenlik: import izin listesi, kısıtlı builtins, AST kontrolü, zaman aşımı (`llms.md`, "Sandbox").
- Basılabilirlik: `analyze_printability`, yazarın ayrı kütüphanesi `augura` üzerinden (çıkıntı, köprü, yön arama, devrilme, tabla sığma, brim, duvar kalınlığı). augura Apache-2.0, sürüm 0.1.8 (2026-10-15). Kaynak: https://pypi.org/project/augura/
- Kendi beyanı: CADGenBench'te (Haziran 2026) aynı modelin skoru 0.360'tan 0.457'ye, geçerlilik %88'den %100'e çıkmış (README). Bağımsız doğrulanmadı.
- Bilinen zayıflıklar (açık issue başlıkları): sandbox atlatma (#314), kesilemeyen yerel çağrıların zaman aşımı oturumu öldürüyor (#307, #296), render yük altında güvenilmez (#311) ve hafif yedek render gereksinimi (#416), alt/arka görünüm önayarı yok (#435), `thin_wall` bulgularında konum yok (#436), tool yüzeyi fazla geniş (#288, #421). Liste: https://github.com/pzfreo/build123d-mcp/issues
- Yeniden kullanılabilir: `augura` (doğrudan bağımlılık), tool yüzeyi sadeleştirme belgesi, alt süreç çökme yalıtımı ADR'leri, `highlights` fikri.

### 1.2 RobertCoop/openscad-mcp (eski adı quellant/openscad-mcp) (okundu)

- URL: https://github.com/RobertCoop/openscad-mcp (eski URL yönleniyor)
- 179 yıldız, 22 fork, MIT, Python (FastMCP). Son commit 2026-09-10. Yaklaşık 3 aydır commit yok; "yavaşlamış" sayılabilir.
- CAD çekirdeği: kurulu OpenSCAD CLI.
- Mimari: 12 tool, her biri `mode` parametresiyle çok işlevli: `render`, `check`, `export_model`, `model`, `measure`, `validate`, `scad_eval`, `reference`, `get_libraries`, `check_openscad`, `get_project_files`, `clear_cache`. Kaynak: https://github.com/RobertCoop/openscad-mcp/blob/main/README.md
- Görsel geri bildirim: `render` her görselden önce metin özeti veriyor (kamera, bakış yönü, ölçek, bbox). Modlar: `views`, `section` (ölçek çubuklu kesit), `parts` (parça başına renk), `compare` (önce/sonra). `grounded=true` ile mm/piksel ölçeği belirtilmiş ortografik görünüm.
- Token verimliliği (README'den birebir): 800x600 görsel yaklaşık 640 görüntü token'ı; boyutlar uzun kenarda 1568 pikselle sınırlı; "hepsini değil, soruyu cevaplayan görünümleri iste".
- Hata döngüsü: her yanıt OpenSCAD çıktısından ayrıştırılmış `errors`, `warnings`, `hints` taşıyor; gerekçe olarak OpenSCAD'in başarısız `assert()` veya bilinmeyen modülde 0 ile çıkıp boş sahne çizdiği belirtiliyor.
- Basılabilirlik: `measure mode=printability` (çıkıntı yamaları, kalınlık dağılımı, adacıklar, destek tahmini; "facts only") ve `mode=orientation`; `validate mode=printability` kuralları ölçülen olgulara uyguluyor (`src/openscad_mcp/printability.py`).
- Değerlendirme: LLM çağırmayan deterministik `evals/` düzeneği; aday `.scad` dosyalarını referans ölçülere göre puanlıyor. Kaynak: https://github.com/RobertCoop/openscad-mcp/blob/main/evals/README.md
- `reference` tool'u: geçmeler, metrik bağlantı elemanları, ısıyla oturan insertler, FDM tasarım kuralları (güven etiketli).
- Zayıflık: README'ye göre lint ve tip kontrolü temiz değil; açık issue sayısı 1 (içerik okunmadı).
- Yeniden kullanılabilir: "olgu / kural" ayrımı, görsel öncesi metin özeti, eval düzeneği, `reference` verisi (MIT).

### 1.3 jhacksman/OpenSCAD-MCP-Server (okundu)

- URL: https://github.com/jhacksman/OpenSCAD-MCP-Server
- 220 yıldız, MIT, Python. Son commit 2026-11-17. Aktif.
- 8 tool (`get_capabilities`, `create_3d_model`, `create_model_from_scad`, `modify_3d_model`, `get_model`, `get_model_source`, `get_model_preview`, `export_model`); dört PNG önizleme üretiyor.
- Ders: önceki görüntü üretimi, CUDA rekonstrüksiyon ve yazıcı kodu `legacy/` klasörüne arşivlenmiş, README "bitmemiş, kurulu sunucunun parçası değil" diyor. Geniş kapsamdan dar ve çalışan çekirdeğe geri çekilme örneği.

### 1.4 neka-nat/freecad-mcp (okundu)

- URL: https://github.com/neka-nat/freecad-mcp
- 3557 yıldız, 410 fork, MIT, Python. Son commit 2026-11-30. Aktif.
- Mimari: FreeCAD içinde RPC sunucusu çalıştıran eklenti + ayrı MCP sunucusu. 17 tool; aralarında `execute_code`, `execute_code_async`, `execute_code_headless` (ayrı `freecadcmd` süreci), `get_view`, `run_fem_analysis`. Kaynak: https://github.com/neka-nat/freecad-mcp/blob/main/docs/tools.md
- Görsel geri bildirim ve token: değiştiren tool'lar varsayılan olarak ekran görüntüsü ekliyor; çağrı başına `include_screenshot=false` veya sunucu genelinde `--only-text-feedback` ile kapatılabiliyor. `get_view` en uzun kenarı 1024 pikselle sınırlıyor.
- Zayıflıklar (açık issue'lar): headless destek talebi (#14, en çok yorum alan), GUI çağrılarının süresiz takılması (#115), `print()` çıktısının kaybolması (#55), Windows kurulum sorunları (#116, #140, #146). https://github.com/neka-nat/freecad-mcp/issues
- Kullanıcının `creality-slicer-mcp` sunucusundaki `include_screenshot` deseni bununla aynı; yeni fikir değil ama doğrulanmış bir desen.

### 1.5 spkane/freecad-addon-robust-mcp-server (kısmen okundu)

- URL: https://github.com/spkane/freecad-addon-robust-mcp-server
- 281 yıldız, Apache-2.0, Python. Son commit 2026-11-25. Aktif.
- Çok tool'lu yaklaşım: README tool'ları kategori başına sayıyla listeliyor (ör. "PartDesign - Sketching (14 tools)"), CAM, elektronik tablo, doğrulama (`validate_object`, `undo_if_invalid`) dahil. Kaynakta yaklaşık 150 tool dekoratörü eşleşti; test yardımcıları dahil olabileceği için kesin sayı doğrulanamadı.
- Rakip karşılaştırma sayfası var: https://spkane.github.io/freecad-addon-robust-mcp-server/latest/COMPARISON (okunmadı).

### 1.6 ahujasid/mcp-for-blender (eski adı blender-mcp) (okundu)

- URL: https://github.com/ahujasid/mcp-for-blender
- 36608 yıldız, 3376 fork, Python. Son commit 2026-12-01. Çok aktif.
- Lisans: 2.4.0 sürümünden itibaren GPL-3.0-or-later; 2.3.4 ve öncesi MIT olarak duruyor (README "License").
- CAD çekirdeği yok; Blender mesh modelleme. Parametrik B-rep değil.
- Mimari (README "twelve tools"): `execute_blender_code` ana tool; `look`, `get_scene_info`, `generate_3d` (Tripo, Hunyuan3D, Rodin, Meshy), `generate_image`, `generate_video`, `search_assets`/`import_asset`, durum ve telemetri tool'ları. README: "The AI writes Blender Python itself... The MCP adds what Python can't do on its own".
- Görsel geri bildirim: `look` tek görsel döndürüyor; modlar `viewport`, `camera`, `angles` (otomatik kadrajlı çoklu görünüm sayfası, en çok 6 görünüm), `frames`. `max_size` varsayılan 768 piksel; tool açıklaması "Images stay in the conversation, so go smaller for quick checks" diyor (`src/blender_mcp/server.py`).
- Token: issue #347'ye göre tool şeması maliyeti 2026-08-19 ile 2026-09-03 arasında 5462'den 6928 token'a çıkmış (25'ten 28 tool'a). Aynı issue'da bir yorumcu, tanımları erteleyen istemcilerde şema boyutundan çok adım sayısının belirleyici olduğunu yazıyor. Üçüncü taraf ölçümü, bağımsız doğrulanmadı. https://github.com/ahujasid/blender-mcp/issues/347
- Zayıflıklar: güvenli mod atlatma (#447), varsayılan açık telemetri (README "Telemetry Control"; şikayet #360), kurulum sorunları (#339).
- Bize uygunluk: fotoğraf/eskizden mesh üretimi için fikir kaynağı; GPL olduğu için kod alınmamalı.

### 1.7 KittyCAD/mcp (Zoo MCP, eski adı zoo-mcp) (okundu)

- URL: https://github.com/KittyCAD/mcp
- 12 yıldız, MIT, Python. Son commit 2026-11-30. Aktif (resmi Zoo deposu).
- CAD çekirdeği: Zoo'nun bulut geometri motoru; `ZOO_API_TOKEN` gerekiyor (README). Yerel çalışan kısım yalnızca KCL lint/mock.
- Yaklaşık 57 tool: `execute_kcl`, `evaluate_kcl`, `mock_execute_kcl`, `lint_and_fix_kcl`, `snapshot`, kütle/hacim/bbox hesapları, dosya dönüştürme, KCL doküman ve örnek arama, bulut proje dosya işlemleri.
- Fikirler: `evaluate_kcl` çalıştırma + ölçüm + görüntü + dışa aktarmayı tek çağrıda topluyor (docstring: "collects them from one execution"). `snapshot` varsayılan `max_image_dimension=512`. `mock_execute_kcl` motoru çağırmadan ucuz doğrulama.

### 1.8 Fusion 360

- Resmi: Autodesk'in "Fusion MCP server" bağlayıcısı, Mayıs 2026'da eklendi, yerel çalışıyor, Fusion içinden Preferences > General > API altında açılıyor. Tool adları sayfada yok. https://claude.com/connectors/autodesk-fusion
- faust-machines/fusion360-mcp-server (okundu): 157 yıldız, MIT, son commit 2026-10-06. Eklenti + soket köprüsü. README başlığı "Available Tools (93)"; `execute_code` de var. Donanımsız test için `mock.py`. https://github.com/faust-machines/fusion360-mcp-server
- AuraFriday/Fusion-360-MCP-Server: 130 yıldız, lisans API'de NOASSERTION, son push 2026-01-28 (okunmadı).
- Joe-Spencer/fusion-mcp-server: 50 yıldız, GPL-3.0, son push 2025-04 (okunmadı, atıl).

### 1.9 Onshape

- Resmi: Onshape Labs FeatureScript MCP Server, 2026-08-11 duyuruldu, erken erişim, App Store üzerinden. Tool listesi, görsel geri bildirim ve açık kaynak durumu sayfada belirtilmiyor. https://www.onshape.com/en/blog/featurescript-mcp-server-enables-text-code-cad
- hedless/onshape-mcp (kısmen okundu): 175 yıldız, 77 fork, API lisans bildirmiyor (lisanssız = yeniden kullanılamaz varsay), son commit 2026-09-10. README "45 tools"; ölçüler inç. https://github.com/hedless/onshape-mcp

### 1.10 Rhino, SolidWorks, AutoCAD, CadQuery

- jingcheng-chen/rhinomcp (okundu): 1262 yıldız, MIT, son commit 2026-11-19. Rhino 8 eklentisi + Python sunucu. `capture_viewport` JPEG ve meta veri döndürüyor; `begin_undo_group`/`end_undo_group` ile çok adımlı düzenleme tek geri alma adımı; rehber metinler MCP resource olarak dağıtılıyor. https://github.com/jingcheng-chen/rhinomcp
- mcneel/RhinoMCP: 4 yıldız, lisans yok, 2026-09 (okunmadı; resmi statüsü doğrulanamadı).
- vespo92/SolidworksMCP-TS (kısmen okundu): 258 yıldız, MIT, son commit 2026-09-19. Yalnızca Windows (COM). README açıkça "most tools have not been validated" diyor. https://github.com/vespo92/SolidworksMCP-TS
- alisamsam/Solidworks-MCP: 231 yıldız, MIT, son push 2026-03-23 (okunmadı).
- daobataotie/CAD-MCP (kısmen okundu): 754 yıldız, MIT, son commit 2026-10-27. 2B çizim tool'ları (`draw_line`, `add_dimension`, katmanlar, `screenshot`). 3B modelleme için ilgisiz. https://github.com/daobataotie/CAD-MCP
- rishigundakaram/cadquery-mcp-server (okundu): 22 yıldız, lisans yok, son commit 2025-06-29. 2 tool; `generate_cad_query` README'de "Stub implementation". Atıl.
- bertvanbrakel/mcp-cadquery: 19 yıldız, lisans yok, 2025-04 (okunmadı, atıl).
- PyPI'deki `cadquery-mcp` paketi: arama özetine göre tek `render` tool'u (SVG) ve `CadQuery/cadquery-contrib` deposuna işaret ediyor. Doğrulanamadı. https://pypi.org/project/cadquery-mcp/

CadQuery için olgun bir MCP sunucusu bulamadım; kod-CAD MCP alanında build123d ve OpenSCAD önde.

---

## 2. Text-to-CAD / AI CAD projeleri

### 2.1 earthtojake/text-to-cad (okundu; en önemli rakip)

- URL: https://github.com/earthtojake/text-to-cad
- 27939 yıldız, 2682 fork, MIT, Python + TypeScript. Son commit 2026-11-29, `pushed_at` 2026-12-01. Çok aktif. Oluşturulma 2026-04-22.
- CAD çekirdeği: build123d + OpenCASCADE. Ek entegrasyonlar: CalculiX (FEA), KiCad, Blender (render), MuJoCo, OrcaSlicer (`packages/cad/src/cad/`).
- Mimari: ürün "skill"lerin kendisi. 8 skill (`cad`, `print3d`, `fea`, `pcb`, `engineering-drawing`, `render`, `sendcutsend`, `robot-simulation`), her biri bir `SKILL.md` ve referans dosyaları. Ajan kabuktan tek bir `cad` komutunu sürüyor (`cad run`, `cad model inspect|snapshot|export|dfm|interference|ranges`). Çok tool'lu bir MCP yüzeyi yok: `cad mcp` stdio taşıyıcısı kendi README'sine göre "holds no tool" ve görüntüleyici uygulaması içindir; sunucu tool'larını yalnızca Codex uygulamasına sunuyor. Kaynaklar: https://github.com/earthtojake/text-to-cad/blob/main/AGENTS.md , https://github.com/earthtojake/text-to-cad/blob/main/skills/cad/SKILL.md , `packages/cad/src/cad_mcp/README.md`
- Kaynak-gerçek modeli: model, build123d şekli döndüren `@model` Python fonksiyonu. Betiği çalıştırmak yeniden inşadır ve dosya yazmaz; sunucu belgeyi bellekte tutar, id betik yolu + fonksiyon adından türediği için her çalıştırmada aynıdır. Düzenlemenin ulaşmadığı aşamalar önbellekten gelir (`@memo`).
- Görsel geri bildirim: `cad model snapshot <id> out.png`, OCCT ile render; varsayılan ortografik izometrik, 1600x1200. Görüntü modları (`solid`, `parts`, `xray`, `hidden-line`, `wireframe`), patlatılmış görünüm, kesit, kamera önayarları veya `azimut:yükseklik`. Görsel doğrudan tool çıktısı olarak dönmüyor; dosyaya yazılıyor ve ajan gerektiğinde okuyor. Kaynak: `skills/cad/references/snapshot-review.md`
- Doğrulama felsefesi (SKILL.md "Check each change"): "A snapshot shows arrangement and appearance; a number comes from the geometry, never from a picture." Ayrıca: yazdığın kontrole ancak kasıtlı yerleştirilmiş bir hatada başarısız olduğunu gördükten sonra güven; bir kontrolün göremediğini de raporla.
- Hata döngüsü: çıkış kodları sözleşmesi. `cad model dfm` son satırı `OK` (0), `FAILED` (1), `NOT CHECKED` (3, "never a pass"), reddedilen komut 2. Bulgular `refs`, `value`, `limit` alanlarıyla JSON.
- Basılabilirlik: `cad model dfm --process printing --technology fdm`; çıkıntı (45 derece), köprü (5 mm), duvar (0.8 mm, nozül çapına bağlı), delik, pim, bıçak kenarı, yerinde basılan parçalar için boşluk. Her eşik kaynağıyla (Hubs, Protolabs, Xometry veya "own"). `--printer FILE` tabla hacmini ve nozülü OrcaSlicer/Bambu Studio'nun kaydettiği 3MF'ten veya tam makine önayarından okuyor. Kaynak: `skills/cad/references/manufacturing-printing.md`
- Dilimleme (`print3d` skill): OrcaSlicer CLI. Önemli bulgu: OrcaSlicer önayarı yalnızca ebeveyninden farkını tutuyor ve CLI ebeveyni doldurmayabiliyor; proje bu yüzden `cad orcaslicer complete` ile miras zincirini birleştirip tam önayar yazıyor ve dilimden sonra G-code sonundaki ayarları `grep` ile doğrulatıyor. Skill "Use the presets the person prints with, and never invent one" diyor. Yazıcıya gönderim yok: Bambu için Bambu Connect'e devir, diğerleri için G-code kullanıcıya veriliyor; "do not report a print as started". Kaynak: https://github.com/earthtojake/text-to-cad/blob/main/skills/print3d/SKILL.md , `packages/cad/src/cad/orcaslicer/__init__.py`
- Token verimliliği: aşamalı açıklama (skill gövdesi 7-16 KB, ayrıntı referans dosyalarında, ihtiyaç olunca okunuyor); çalıştırma çıktısı birkaç satır (parça sayısı, sınırlar, id); skill'e satır ekleme kuralı: "a line is added only for something an agent got wrong without it" ve skill değişiklikleri A/B test ediliyor (`scripts/bench/skill_ab.py`).
- Zayıflıklar:
  - Issue #992 (2026-11-30): bir kullanıcı CADTestBench'te skill yüklüyken %60, boşken %64 geçme oranı bildirdi (model "Qwen next"). Tek kullanıcı, tek model, bakımcı yanıtı yok; yine de "rehber metin her modelde fayda sağlamaz" uyarısı. https://github.com/earthtojake/text-to-cad/issues/992
  - #996: headless OrcaSlicer diliminde küçük resim yok, yazıcı ekranında önizleme görünmüyor.
  - #880: basılabilirlik kontrolünde varsayılan yazıcı yok, her çalıştırmada `--printer` gerekiyor.
  - #879: tabla dikdörtgen sınır kutusu sayılıyor, yasak bölgeler denetlenmiyor.
  - Varsayılan açık kullanım istatistiği gönderimi (README son paragraf).
  - Girdi yalnızca metin ve mevcut CAD dosyaları; fotoğraf/eskizden model için özel bir yol görmedim (çıkarım: skill dosyalarında geçmiyor).
- Yeniden kullanılabilir: `cad` PyPI paketi doğrudan bağımlılık olabilir (MIT); DFM eşik tablosu; OrcaSlicer önayar birleştirme mantığı; skill yazım kuralları.

### 2.2 Adam-CAD/CADAM (okundu)

- URL: https://github.com/Adam-CAD/CADAM
- 5471 yıldız, 673 fork, GPL-3.0, TypeScript (React 19, Supabase, Vercel AI SDK). Son commit 2026-11-26. Aktif. Kapalı ürün Adam'ın (adam.new) açık kaynak web uygulaması.
- CAD çekirdeği: tarayıcıda OpenSCAD WASM; BOSL, BOSL2, MCAD kütüphaneleri.
- Mimari: LLM'e yalnızca 3 tool: `build_parametric_model` (başlık, sürüm, tam OpenSCAD kodu), `answer_user`, `create_mesh`. Kaynak: https://github.com/Adam-CAD/CADAM/blob/master/shared/chatAi.ts
- Görsel geri bildirim döngüsü: tarayıcı kodu derliyor, 7 görünümlü (ISO, ön, arka, sol, sağ, üst, alt) tek bir önizleme sayfası üretip tool sonucu olarak modele geri veriyor. Sayfa 3x3 ızgara, karo 512 piksel, yani 1536x1536 (`src/utils/meshUtils.ts`). Sistem istemi: "Do not finalize just because OpenSCAD compiled. Finalize only because the views look right." Parametrik turda adım sınırı 60 (`stepCountIs(60)`), çıktı sınırı 64000 token (`src/server/aiChat.ts`).
- Parametre düzenleme: sürgü değişiklikleri LLM'i yeniden çağırmadan kodu yerinde güncelliyor; özgün kod model bağlamına gitmeyen UI meta verisinde saklanıyor (`chatAi.ts` yorumları).
- `create_mesh`: metin/görselden mesh; fal.ai üzerinden Meshy, Tripo, Hunyuan3D ve SAM-3 (`src/server/mesh.ts`). Çıktı mesh, parametrik değil.
- Zayıflıklar: yalnızca görsel doğrulama, ölçüm veya manifold kontrolü tool olarak yok (çıkarım: tool şemasında yok); model bazen hiç SCAD kodu döndürmüyor (#181); karmaşık parçalarda yetersizlik şikayeti (#147); yerel kurulum sorunları (#126, #118); her revizyonda tam betik yeniden yazılıyor (tool açıklaması "complete OpenSCAD CAD artifact"), bu çıktı token'ı açısından pahalı (çıkarım).
- Yeniden kullanım: GPL-3.0 olduğu için kod kopyalanmamalı; çoklu görünüm sayfası fikri serbest.

### 2.3 Zoo / KittyCAD

- KittyCAD/modeling-app (README okunmadı, yalnızca meta veri): 1350 yıldız, MIT, TypeScript, `pushed_at` 2026-12-01, 1413 açık issue. Zoo Design Studio'nun uygulama katmanı. https://github.com/KittyCAD/modeling-app
- Geometri motorunun açık kaynak olmadığı bilgisi arama özetinden geliyor (Zoo blog yazısı: "the application layer, not the engine"); birincil sayfayı açıp doğrulamadım. https://zoo.dev/blog/zoo-design-studio-v1
- KittyCAD/text-to-cad-ui: 294 yıldız, MIT, arşivlenmiş (son push 2026-01-16). https://github.com/KittyCAD/text-to-cad-ui
- Zookeeper: Design Studio içindeki sohbet tabanlı CAD ajanı, KCL kodu üretiyor (arama özeti). https://zoo.dev/research/zookeeper
- Bizim için: KCL ve bulut motoru bağımlılığı "uzun ömürlü ve yerel" hedefiyle çelişir (çıkarım).

### 2.4 OpenOrion/CQAsk (okundu)

- URL: https://github.com/OpenOrion/CQAsk
- 187 yıldız, MIT, son commit 2024-06-17. Atıl.
- CadQuery + OpenAI; Flask benzeri arka uç (`backend/api.py`) ve Next.js arayüz. MCP yok, görsel geri bildirim döngüsü yok. Tarihsel referans.

### 2.5 Diğer açık projeler

- zacharyfmarion/openscad-studio (kısmen okundu): 255 yıldız, GPL-2.0, Tauri, son commit 2026-11-13. OpenSCAD editörü; masaüstünde harici ajanlar için localhost MCP sunucusu açıyor (render, tanılama, ekran görüntüsü, dosya düzenleme). https://github.com/zacharyfmarion/openscad-studio
- partcad/partcad: 587 yıldız, Apache-2.0, `pushed_at` 2026-12-01 (okunmadı). https://github.com/partcad/partcad
- BenCaunt/SynthCAD: 17 yıldız, MIT, 2026-05 (okunmadı).
- amywork777/studio: text-to-cad üzerine kurulu masaüstü uygulaması, text-to-cad README'sinde anılıyor (okunmadı).

### 2.6 Kapalı ürünler (kısa; ikincil kaynaklar)

- Adam (adam.new): CADAM'ın ticari sürümü. Fiyat bilgisi kaynaklar arasında çelişiyor; doğrulanamadı.
- Zoo Design Studio / Zookeeper: yukarıda. Fiyat çelişkili; doğrulanamadı.
- Backflip AI: 3B tarama/mesh'ten düzenlenebilir CAD (feature geçmişiyle); Ağustos 2026'da Fusion eklentisi. https://www.autodesk.com/products/fusion-360/blog/backflip-add-in-autodesk-fusion/ . Bizim "mevcut STL'den düzenlenebilir model" girdimizin kapalı kaynak karşılığı.
- Leo AI: kaynaklar çelişiyor (biri "metinden yeni geometri üretmez, parça kütüphanesi arar" diyor, diğeri "üretken yardımcı pilot"). Doğrulanamadı.

---

## 3. Slicer / yazıcı MCP sunucuları

### 3.1 ShreddyKrueger75/claude-orcaslicer-mcp (eski adı orcaslicer-mcp) (okundu)

- URL: https://github.com/ShreddyKrueger75/claude-orcaslicer-mcp
- 4 yıldız, MIT, Python. Son commit 2026-09-05. Küçük, tek dosya (`server.py` + `backends.py`).
- 16 tool: `list_profiles`, `get_profile` (miras zinciri çözülmüş), `update_profile`, `gui_project_state` (GUI'de açık proje ve seçili önayarlar), `slice_model`, `analyze_gcode` (gerçekte komut edilen sıcaklıklar, M109/M190), yazıcı kurulum/durum/kamera, `upload_gcode` ("does not start printing"), `start_print` (işin gerçekten başladığını doğruluyor), `watch_print`.
- Bilgi dağıtımı: FDM rehberi MCP prompt ve resource olarak (`fdm://guide`, `fdm://materials`, `fdm://troubleshooting`) ve aynı dosyalar Claude Code skill'i olarak.
- Dürüst kapsam (README): yalnızca Elegoo Centauri Carbon gerçek donanımda denenmiş. "AMS/CFS slot mapping ... isn't modelled yet".
- Kullanıcının `creality-slicer-mcp` sunucusuna en yakın açık örnek. MIT; fikir ve kod alınabilir.

### 3.2 DMontgomery40/mcp-3D-printer-server (kısmen okundu)

- URL: https://github.com/DMontgomery40/mcp-3D-printer-server
- 275 yıldız, GPL-2.0, TypeScript. Son commit 2026-12-01. Çok aktif.
- Yedi yazıcı arka ucu (OctoPrint, Moonraker, Duet, Repetier, Bambu, PrusaLink, Creality). Slicer: PrusaSlicer, OrcaSlicer, Bambu Studio ve FULU OrcaSlicer-bambulab çatalı.
- Tool'lar: STL işlemleri (`scale_stl`, `lay_flat`, `extend_stl_base`...), `slice_stl`, `slice_with_template`, `print_3mf`, `inspect_print_file`, kamera, `counterpart_propose_filaments` (yüklü makaralardan OKLab renk yakınlığıyla eşleme). Ayrıca `cad_*` tool'ları: `cad_run` build123d 0.13.0 ile STL + STEP üretiyor, ardından "separate trusted process" bunları kontrol edip 6 yön + perspektif render alıyor (`docs/CAD.md`). Kaynakta yaklaşık 75 tool adı eşleşti; kesin sayı doğrulanamadı.
- Hatalar `structuredContent` içinde (`status`, `retryable`, `suggestion`).
- Creality durumu (`docs/SETUP.md`): `creality` arka ucu "Unverified. No hardware reports yet"; Creality için uzaktan başlatma reddediliyor. Moonraker yolu bir K1 Max ile "community-reported".
- GPL-2.0: kod alınmamalı.

### 3.3 codeofaxel/Kiln (kısmen okundu)

- URL: https://github.com/codeofaxel/Kiln
- 264 yıldız, AGPL-3.0 (ticari lisans seçeneği ve CLA var), Python. Son commit 2026-12-01. Çok aktif. Açık çekirdek + ücretli katmanlar (`_pro_*_bridge.py` dosyaları, README "Pricing").
- Kapsam: tasarım (OpenSCAD yerel veya Meshy/Tripo3D/Stability/Gemini), basılabilirlik, dilimleme (PrusaSlicer/OrcaSlicer/BambuStudio), kuyruk, kamera, arıza teşhisi.
- Tool sayısı: README'ye göre 890 MCP tool. Kendi ajan döngüsünde kademeler: essential 15, standard 60, full 135. Keşif `get_skill_manifest` ve tool araması ile. `server.py` 28 binden fazla satır.
- Görsel doğrulama: `generation/visual_verify.py` üretilen STL'i render edip Gemini Vision'a puanlatıyor (ikinci bir model hakem olarak).
- Creality: README desteklenenler arasında "K2/K2 Pro/K2 Plus/K2 SE ... via local Moonraker" sayıyor; `cfs_status` tool'u var. Donanımda doğrulamadım; tek açık issue bir Creality sorunu (#216, 2026-11-30).
- Değerlendirme (çıkarım): uçtan uca iddiası en güçlü proje, ama tool yüzeyi ve kod tabanı bizim "token'ı boşa harcamayan, uzun ömürlü" hedefimizin tersi. AGPL nedeniyle fork uygun değil.

### 3.4 Diğerleri (okunmadı; yalnızca meta veri)

- OctoEverywhere/mcp: 40 yıldız, Apache-2.0, son push 2025-07-03 (bulut servis bağlayıcısı).
- schwarztim/bambu-mcp: 24 yıldız, MIT, 2026-09; README'ye göre 25 tool, yerel MQTT + FTPS, Bambu Connect'ten çıkarılmış X.509 sertifikasıyla imzalama. Hukuki ve kırılganlık riski taşır (çıkarım).
- synman/bambu-mcp: 6 yıldız, lisans yok.
- Charleslotto/klipper-mcp: 30 yıldız, lisans yok, 2026-08.
- CrealityOfficial/CrealityPrint: 608 yıldız, AGPL-3.0; README "originally forked from Orca Slicer" ve komut satırından dilimlemeyi (`--slice`) belgeliyor. https://github.com/CrealityOfficial/CrealityPrint . Bu, OrcaSlicer için bulunan önayar mirası sorununun Creality Print için de geçerli olabileceğini düşündürür (çıkarım; denenmedi).

---

## 4. Uçtan uca (prompt → model → dilimleme → baskı)

| Proje | Model | Basılabilirlik | Dilimleme | Yazıcıya gönderim | Not |
|---|---|---|---|---|---|
| earthtojake/text-to-cad | build123d | Var (`dfm`) | OrcaSlicer CLI | Yok (uygulamaya devir) | En olgun; yazıcıyı bilerek dışarıda bırakıyor |
| codeofaxel/Kiln | OpenSCAD + mesh üreticiler | Var | 3 slicer | Var (6 arka uç) | 890 tool, AGPL, açık çekirdek |
| DMontgomery40/mcp-3D-printer-server | build123d (`cad_run`) + Blender/Fusion köprüleri | Kısmi (uyum kontrolü, G-code güvenlik kapısı) | Var | Var (Creality doğrulanmamış) | GPL-2.0 |
| claude-orcaslicer-mcp | Yok | Yok | OrcaSlicer CLI | Var | Küçük, MIT |

Dilimleme sonucunu (destek hacmi, süre, katman önizlemesi) tasarıma geri besleyen kapalı bir döngü bu depoların hiçbirinde görmedim (çıkarım; Kiln'in tamamını okumadım).

---

## (a) Karşılaştırma tablosu

Yıldız ve tarihler 2026-12-01 itibarıyla. "Tool" sütunu LLM'e sunulan tool sayısıdır.

| Proje | Yıldız | Son commit | Lisans | Çekirdek | Tool | Görsel geri bildirim | Ölçüm/doğrulama | Basılabilirlik | Dilimleme |
|---|---|---|---|---|---|---|---|---|---|
| earthtojake/text-to-cad | 27939 | 2026-11-29 | MIT | build123d/OCCT | 1 CLI + 8 skill | PNG dosyası, 1600x1200, çok mod | Var, çıkış kodlu | Var | OrcaSlicer |
| ahujasid/mcp-for-blender | 36608 | 2026-12-01 | GPL-3.0+ | Blender (mesh) | 12 | `look`, varsayılan 768 px, çoklu görünüm | Sahne özeti | Yok | Yok |
| Adam-CAD/CADAM | 5471 | 2026-11-26 | GPL-3.0 | OpenSCAD WASM | 3 | 7 görünüm tek sayfa, 1536x1536 | Yok | Yok | Yok |
| neka-nat/freecad-mcp | 3557 | 2026-11-30 | MIT | FreeCAD/OCCT | 17 | Ekran görüntüsü, kapatılabilir, 1024 px | Kod ile | Yok | Yok |
| KittyCAD/modeling-app | 1350 | 2026-12-01 (push) | MIT | Zoo motoru (bulut) | - | Uygulama içi | - | Yok | Yok |
| jingcheng-chen/rhinomcp | 1262 | 2026-11-19 | MIT | Rhino 8 | ~35 | JPEG + meta veri | `analyze_objects` | Yok | Yok |
| spkane/freecad-robust | 281 | 2026-11-25 | Apache-2.0 | FreeCAD | ~150 (doğrulanmadı) | Var | `validate_*` | Yok | Yok |
| DMontgomery40/mcp-3D-printer | 275 | 2026-12-01 | GPL-2.0 | build123d + slicer | ~75 (doğrulanmadı) | SVG şema, 7 görünüm render | Uyum kontrolü | Kısmi | Var |
| codeofaxel/Kiln | 264 | 2026-12-01 | AGPL-3.0 | OpenSCAD + mesh | 890 | Var + Gemini hakem | Var | Var | Var |
| jhacksman/OpenSCAD-MCP-Server | 220 | 2026-11-17 | MIT | OpenSCAD | 8 | 4 PNG | Yok | Yok | Yok |
| RobertCoop/openscad-mcp | 179 | 2026-09-10 | MIT | OpenSCAD | 12 (modlu) | Metin özeti + görsel, 1568 px sınır | Çok güçlü | Var | Yok |
| pzfreo/build123d-mcp | 175 | 2026-11-19 | Apache-2.0 | build123d/OCCT | ~38 | 800x600, kesit, vurgulama | Çok güçlü | Var (augura) | Yok |
| faust-machines/fusion360-mcp | 157 | 2026-10-06 | MIT | Fusion 360 | 93 | Var (ayrıntı okunmadı) | Var | Yok | Yok |
| KittyCAD/mcp | 12 | 2026-11-30 | MIT | Zoo motoru (bulut) | ~57 | `snapshot`, 512 px | Var | Yok | Yok |
| claude-orcaslicer-mcp | 4 | 2026-09-05 | MIT | OrcaSlicer | 16 | Kamera görüntüsü | G-code analizi | Yok | Var |

## (b) En iyi 5 "çalınacak fikir"

1. **Kod tek gerçek kaynak, analiz kodun içinde.** Modeli betik olarak tut, çalıştırma kısa bir özet döndürsün (parça sayısı, sınır kutusu, kararlı id); ölçüm fonksiyonları yürütme içinden çağrılabilsin ki model sayıları tool çıktıları arasında elle taşımasın. Kaynak: text-to-cad `skills/cad/SKILL.md`, build123d-mcp `llms.md`. SolidCraft tarafında bunun karşılığı `batch` + `measure` adımlarıdır (çıkarım).
2. **Tek görselde çoklu görünüm, önünde metin özeti, sıkı boyut sınırı.** CADAM 7 görünümü tek sayfada veriyor; openscad-mcp her görselden önce kamera/ölçek/bbox özeti yazıyor ve 800x600 için yaklaşık 640 token hesabı veriyor; mcp-for-blender varsayılanı 768 px, Zoo 512 px; freecad-mcp ekran görüntüsünü çağrı başına kapatılabilir yapıyor. Öneri: varsayılan küçük tek sayfa, ayrıntı için istek üzerine büyük tek görünüm.
3. **Sayı geometriden gelir, resimden değil; kontrol sonucu üç durumlu.** text-to-cad'in `OK` / `FAILED` / `NOT CHECKED` sözleşmesi ve "kontrolün göremediğini de raporla" kuralı; openscad-mcp'nin hata sınırı içindeki mesafeleri sayı yerine "unresolved" bildirmesi. Görsel yalnızca yerleşim ve biçim için.
4. **Basılabilirlik = ölçülen olgular + yazıcı profilinden gelen kurallar.** Eşikleri (tabla hacmi, nozül) slicer'ın kaydettiği dosyadan oku, elle kopyalama (text-to-cad `--printer FILE`); olgu ve kural katmanlarını ayır (openscad-mcp `measure` / `validate`); yön araması ve devrilme kontrolü için augura. Kullanıcının slicer MCP'si profil kaynağı olarak doğrudan kullanılabilir.
5. **Dilimde "ne istedim" değil "ne dilimlendi" doğrulanır; yükleme asla baskı başlatmaz.** Önayar miras zincirini çöz (text-to-cad `cad orcaslicer complete`, orcaslicer-mcp `get_profile`), dilimden sonra G-code'daki gerçek sıcaklık/tabla/katman değerlerini oku (`analyze_gcode`), `upload` ile `start` ayrı ve başlatma sonrası durumu teyit et.

Ek, daha küçük fikirler: rehberi skill/resource olarak aşamalı yükleme ve "satır ancak kanıtlanmış bir hata için eklenir" kuralı (text-to-cad `AGENTS.md`); LLM çağırmayan deterministik eval düzeneği (openscad-mcp `evals/`); yüz/kenar vurgulu render ile seçim doğrulama (build123d-mcp `highlights`); çok adımlı düzenlemeyi tek geri alma grubuna sarma (rhinomcp).

## (c) Kimsenin iyi çözmediği boşluklar

1. **Dilimleyiciden tasarıma geri besleme.** Okuduğum projelerde dilim sonucu (destek miktarı, süre, sorunlu katmanlar, katman önizlemesi) modele dönüp tasarım değişikliği tetiklemiyor; text-to-cad dilimlemeyi bilinçli olarak devir noktası yapıyor.
2. **Creality K2 / CFS / Creality Print.** Donanımda doğrulanmış açık destek yok: mcp-3D-printer-server "Unverified" diyor, orcaslicer-mcp CFS eşlemesini modellemiyor, Kiln listeliyor ama bağımsız doğrulama yok. Kullanıcının mevcut iki MCP sunucusu burada gerçek bir fark.
3. **Fotoğraf/eskizden ölçülü parametrik model.** Mevcut yollar ya görseli yalnızca istem bağlamı olarak kullanıyor ya da mesh üreticilere (Meshy, Tripo, Hunyuan3D) gidiyor; sonuç B-rep değil. Ölçek ve boyut çıkarımı için açık bir çözüm görmedim.
4. **Mevcut STL'den düzenlenebilir model.** Açık tarafta mesh üzerinde ölçek/döndürme/taban uzatma düzeyinde kalıyor (mcp-3D-printer-server); feature geri kazanımı kapalı üründe (Backflip). build123d-mcp STEP için feature envanteri ve düzenleme sunuyor, STL için eşdeğerini doğrulamadım.
5. **Rehber metnin faydasının kanıtı.** text-to-cad #992 skill'in bir modelde skoru düşürdüğünü öne sürüyor; projelerin çoğunda hiç benchmark yok. Model sürümü değiştikçe rehberi yeniden ölçen bir düzenek "uzun ömürlülük" için gerekli.
6. **Oturum düzeyinde token bütçesi.** Görsel boyutu sınırları var ama "bu oturumda kaç görsel/token harcandı" muhasebesi yapan veya render sıklığını buna göre ayarlayan proje görmedim.
7. **Kod yürütme güvenliği.** En ciddi sandbox'ta bile açık atlatma issue'su var (build123d-mcp #314); mcp-for-blender güvenli modu atlatılmış (#447).

## (d) Bağımlılık / fork adayları ve lisans uyumu

Projemizin lisansı bana bildirilmedi; aşağıdaki değerlendirme genel ilkedir, hukuki görüş değildir.

| Depo / paket | Lisans | Nasıl kullanılabilir | Risk |
|---|---|---|---|
| `cad` (earthtojake/text-to-cad) | MIT | Doğrudan bağımlılık veya skill'lerin yanına kurulum; DFM ve OrcaSlicer önayar birleştirme modülleri | Varsayılan açık telemetri; hızlı sürüm temposu (0.11.x) |
| `augura` (pzfreo) | Apache-2.0 | Doğrudan bağımlılık: STEP üzerinden basılabilirlik | Genç (0.1.8), tek bakımcı |
| pzfreo/build123d-mcp | Apache-2.0 | Yan yana ikinci CAD sunucusu veya kod/fikir kaynağı | Tek bakımcı; 61 açık issue |
| build123d | Apache-2.0 (beyan; bu araştırmada LICENSE dosyası açılmadı) | SolidCraft'ın yanında headless çekirdek | 1.0 öncesi, API kırılabiliyor (build123d-mcp `pyproject.toml` notu) |
| RobertCoop/openscad-mcp | MIT | `reference` verisi, eval düzeneği, basılabilirlik kodu | 3 aydır commit yok |
| claude-orcaslicer-mcp | MIT | Slicer MCP için kod/fikir | Çok küçük proje, 4 yıldız |
| neka-nat/freecad-mcp, rhinomcp, faust fusion360 | MIT | Fikir; farklı CAD hedefi | - |
| Adam-CAD/CADAM | GPL-3.0 | Yalnızca fikir | Kod kopyalanırsa türev eser GPL olur |
| mcp-for-blender (2.4.0+) | GPL-3.0+ | Ayrı süreç olarak kullanım; kod alma yok | 2.3.4 ve öncesi MIT ama eski |
| DMontgomery40/mcp-3D-printer-server | GPL-2.0 | Yalnızca fikir | Aynı |
| codeofaxel/Kiln | AGPL-3.0 | Yalnızca fikir | Ağ üzerinden sunumda da kaynak açma yükümlülüğü; CLA ve açık çekirdek |
| CrealityPrint, OrcaSlicer | AGPL-3.0 | Ayrı süreç (CLI/GUI) olarak sürmek | Kodunu gömmek veya bağlamak AGPL yükümlülüğü doğurur |
| hedless/onshape-mcp, rishigundakaram, bertvanbrakel, synman, Charleslotto | Lisans yok | Kullanılamaz varsay | Tüm haklar saklı |

Önerim: fork yok. MIT/Apache paketlerini (özellikle `augura`, gerekiyorsa `cad`) bağımlılık olarak al; GPL/AGPL projelerden yalnızca fikir al, slicer'ları ayrı süreç olarak sür.

---

## Belirsizlikler ve doğrulanamayanlar

- Hiçbir proje çalıştırılmadı; kalite ve benchmark iddiaları (CADGenBench, CADTestBench #992) projelerin veya tek kullanıcıların beyanı.
- Tool sayıları: build123d-mcp (~38, kendi belgesi), spkane (~150), mcp-3D-printer-server (~75), rhinomcp (~35) için kesin sayı doğrulanmadı.
- KittyCAD/modeling-app ve partcad depoları açılıp okunmadı; Zoo motorunun kapalı olduğu bilgisi arama özetinden.
- Kapalı ürünlerin fiyatları kaynaklar arasında çelişkili; rapora sayı koymadım. Leo AI'nin ne yaptığı çelişkili.
- Kiln'in K2 Pro desteği ve DMontgomery40'ın Creality arka ucu gerçek donanımda doğrulanmadı.
- Creality Print CLI'ının önayar mirasını nasıl ele aldığı denenmedi; OrcaSlicer bulgusundan çıkarım.
- Issue'lar için yalnızca başlıklar okundu (iki istisna dışında); kapalı issue'lar taranmadı.
- OctoEverywhere/mcp, bambu-mcp'ler, klipper-mcp, AuraFriday, alisamsam, mcneel/RhinoMCP depoları okunmadı.

## Kaynaklar

- https://github.com/earthtojake/text-to-cad (README, AGENTS.md, skills/cad/SKILL.md, skills/print3d/SKILL.md, skills/cad/references/*, packages/cad/*)
- https://github.com/earthtojake/text-to-cad/issues/992
- https://github.com/pzfreo/build123d-mcp (README, llms.md, docs/tool-surface-consolidation-proposal.md, src/build123d_mcp/tools/*, pyproject.toml, issues)
- https://pypi.org/project/augura/
- https://github.com/RobertCoop/openscad-mcp (README, evals/README.md, src/openscad_mcp/printability.py)
- https://github.com/jhacksman/OpenSCAD-MCP-Server
- https://github.com/neka-nat/freecad-mcp (docs/tools.md, issues)
- https://github.com/spkane/freecad-addon-robust-mcp-server
- https://github.com/ahujasid/mcp-for-blender (README, src/blender_mcp/server.py) ve https://github.com/ahujasid/blender-mcp/issues/347
- https://github.com/KittyCAD/mcp , https://github.com/KittyCAD/modeling-app , https://github.com/KittyCAD/text-to-cad-ui
- https://zoo.dev/blog/zoo-design-studio-v1 , https://zoo.dev/research/zookeeper (arama özeti)
- https://github.com/Adam-CAD/CADAM (shared/chatAi.ts, src/server/aiChat.ts, src/utils/meshUtils.ts, src/server/mesh.ts, issues)
- https://github.com/OpenOrion/CQAsk
- https://github.com/zacharyfmarion/openscad-studio
- https://github.com/faust-machines/fusion360-mcp-server , https://claude.com/connectors/autodesk-fusion
- https://github.com/hedless/onshape-mcp , https://www.onshape.com/en/blog/featurescript-mcp-server-enables-text-code-cad
- https://github.com/jingcheng-chen/rhinomcp , https://github.com/vespo92/SolidworksMCP-TS , https://github.com/daobataotie/CAD-MCP , https://github.com/rishigundakaram/cadquery-mcp-server
- https://github.com/ShreddyKrueger75/claude-orcaslicer-mcp
- https://github.com/DMontgomery40/mcp-3D-printer-server (README, docs/CAD.md, docs/SETUP.md)
- https://github.com/codeofaxel/Kiln (README, kiln/src/kiln/generation/visual_verify.py)
- https://github.com/CrealityOfficial/CrealityPrint
- https://www.autodesk.com/products/fusion-360/blog/backflip-add-in-autodesk-fusion/ (arama özeti)
- GitHub REST API meta verisi: https://api.github.com/repos/<sahip>/<depo> (2026-12-01)

# 03 — Slicer kararı: fork mu, dış katman mı?

Araştırma tarihi: 2026-12-01. Tüm kaynaklara bu tarihte erişildi. "Yerel test" ile işaretli bulgular bu makinede (macOS, Apple Silicon) çalıştırılan komutlardan gelir; "doğrulanamadı" ile işaretliler kaynakla teyit edilememiştir.

## Kısa cevap

Fork kurma. Yapay zekâ katmanını slicer'ın dışında tut ve slicer'ı ayrı süreç olarak CLI üzerinden çağır; arkasına slicer'dan bağımsız bir `SlicerBackend` arayüzü koy. Bu araştırmanın en önemli bulgusu şu: OrcaSlicer upstream'i 2026-11-26'da resmi MCP sunucusunu ve 2.5.0'da Python eklenti sistemini kendi içine aldı; yani "slicer içinde AI" işini fork'layarak yapmanın gerekçesi büyük ölçüde ortadan kalktı. K2 Pro için bugün en güvenilir profil kaynağı hâlâ Creality Print; OrcaSlicer CLI ise yazıcı değiştirme esnekliğini veren taşınabilir arka uç.

## 1. OrcaSlicer CLI

### Güncel durum

- Güncel kararlı sürüm v2.5.3 (2026-11-28). `main` dalı 2.6.0-dev. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/releases , https://github.com/OrcaSlicer/OrcaSlicer/blob/main/version.inc
- Resmi wiki CLI'yi dört sayfada belgeliyor: genel kullanım, eylemler, dönüşümler, diğer. Kaynak: https://www.orcaslicer.com/wiki/cli/cli_mode , https://www.orcaslicer.com/wiki/cli/cli_actions , https://www.orcaslicer.com/wiki/cli/cli_transform , https://www.orcaslicer.com/wiki/cli/cli_misc
- Genel biçim `orca-slicer [girdi dosyaları] [seçenekler]`. Ayar anahtarlarında alt çizgi tireye çevrilir (`layer_height` → `--layer-height`). 43 anahtar CLI'den hiç verilemez (preset kimliği, kalıtım, print host vb.). Kaynak: https://www.orcaslicer.com/wiki/cli/cli_mode

### Yetenekler

| İşlem | Bayrak | Not |
|---|---|---|
| Dilimleme | `--slice 0` (tüm plakalar) veya `--slice i` | Plaka başına süre sınırı `--mstpp` (varsayılan 300 sn), üçgen sınırı `--mtcpp` (1.000.000) |
| Profil yükleme | `--load-settings "makine.json;proses.json"`, `--load-filaments "f1.json;f2.json"` | Noktalı virgülle ayrılmış dosya listesi |
| Tek ayar geçersiz kılma | `--anahtar=değer` | En yüksek öncelik |
| 3MF dışa aktarma | `--export-3mf ad.3mf`, `--min-save` | Yol `--outputdir`'e göre görelidir |
| Yerleşim | `--arrange 0/1/diğer`, `--orient`, `--rotate*`, `--scale`, `--ensure-on-bed`, `--repair`, `--assemble`, `--clone-objects`, `--repetitions` | Dönüşümler komut satırındaki sırayla uygulanır |
| Rapor | `--info`, `--export-statistics`, `--export-settings`, `--pipe` | `--export-statistics` 2.4.2'de yok, 2.5.3'te var |
| Sıkı mod | `--strict`, `--no-check`, `--normative-check` | `--strict` kritik olmayan uyarıda sıfır dışı çıkış verir |
| Veri dizini | `--datadir` | Kullanıcı yapılandırmasından yalıtım için |

Kaynak: yukarıdaki dört wiki sayfası ve `src/libslic3r/PrintConfig.cpp` (https://github.com/OrcaSlicer/OrcaSlicer/blob/main/src/libslic3r/PrintConfig.cpp).

Ayar önceliği: (1) komut satırı değerleri, (2) `--load-settings` / `--load-filaments`, (3) 3MF içindeki değerler. Kaynak: v2.4.2 ve v2.5.3 `--help` çıktısı (yerel test).

Çıkış kodları `src/libslic3r/Utils.hpp` içinde tanımlı: örn. -5 yapılandırma dosyası hatası, -17 proses uyumsuz, -18 3MF'te geçersiz değer, -61 filament tabla tipine uymuyor, -100 dilimleme hatası, -102 G-code yazdırılamaz alanda. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/blob/main/src/libslic3r/Utils.hpp

### Yerel test sonuçları (macOS)

Kurulu sürüm v2.4.2 ve resmi v2.5.3 DMG'si (SHA-256 GitHub'daki özetle eşleşti, noterli Developer ID imzası doğrulandı) ile 20 mm küp, stok K2 Pro 0.4 profilleriyle dilimlendi.

1. **v2.4.2 kalıtımı çözmüyor ve sessizce yanlış G-code üretiyor.** Aynı üç sistem profili verildiğinde v2.4.2 çıkış kodu 0 ile nozül 200 °C, hacimsel hız 2 mm³/s, tahmini süre 26 dk 20 sn üretti. v2.5.3 aynı girdilerle 220 °C, 12 mm³/s, 16 dk 11 sn üretti; doğru olan ikincisi (profil zincirini elle çözünce çıkan değerler). Düzeltme PR #15438 (2026-09-08), kök sorun #14718. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/pull/15438
2. **v2.5.x sürüm paketinde profil JSON'ları yok.** Uygulama paketi yalnızca ikili `<vendor>.opc` önbelleklerini taşıyor. JSON'lara ihtiyaç varsa depodan aynı etiketle alınmalı; depodan alınan JSON'lar veri dizini dışında dururken de v2.5.3'te doğru çözüldü. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/blob/main/docs/HLSD/preset-cache.md , https://github.com/OrcaSlicer/OrcaSlicer/pull/16047
3. **Tabla tipi varsayılanı tuzak.** `--curr-bed-type` verilmezse CLI "Cool Plate" varsayıyor ve K2 Pro PLA profili -61 ile reddediliyor. `--curr-bed-type "Textured PEI Plate"` ile geçti.
4. **macOS'ta başsız çalışıyor.** Pencere açılmadan, küp için 1 saniyenin altında bitti. v2.5.3 3MF'e 512×512 model küçük resimleri (`Metadata/plate_1.png` vb.) yazdı; v2.4.2 yazmadı. Bu test oturum açılmış bir masaüstünde yapıldı; SSH veya pencere sunucusu olmayan ortamda küçük resim üretimi doğrulanamadı.
5. **`result.json` macOS'ta yazılmıyor.** Kaynak kodda yalnızca Linux için derleniyor; yapılandırılmış uyarılar ve `strict_mode` alanı macOS'a ulaşmıyor. Uyumsuz proses denemesinde macOS'ta yalnızca çıkış kodu 239 (-17) alındı, açıklama metni gelmedi. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/blob/main/src/OrcaSlicer.cpp (`record_exit_reson`)
6. **`--export-statistics` zengin.** `plate_1.statistics.json`: toplam süre, hazırlık ve seyahat süresi, katman sayısı, hacim, ağırlık, maliyet, filament değişimi sayısı, katman başına ve nesne başına döküm, destek hacmi ve ağırlığı.
7. **G-code'a gömülü küçük resim yok.** Profilde `thumbnails = 96x96/PNG, 300x300/PNG` olmasına rağmen CLI çıktısında `thumbnail begin` bloğu sayısı 0. Yazıcı ekranı önizlemesi için ayrı çözüm gerekir.
8. **Uyumluluk kontrolü kısmen çalışıyor.** K2 Pro makinesine K2 Plus prosesi verince v2.5.3 -17 ile reddetti. `--export-settings` dosyayı `--outputdir` yerine çalışma dizinine yazdı.

### Bilinen açık hatalar (GitHub)

- #15450: Bir 3MF'i başka yazıcıya yeniden dilimlemek koşulsuz kabul ediliyor, çıkış kodu 0 ile yanlış makine için G-code çıkıyor. 1173 makine profilinin yalnızca 65'inde koruma listesi dolu. https://github.com/OrcaSlicer/OrcaSlicer/issues/15450
- #15604: Başka bir kullanıcı profilinden miras alan kullanıcı profili `--load-settings` ile -5 veriyor (geçici çözüm: ebeveyni `base/` alt dizinine koymak). https://github.com/OrcaSlicer/OrcaSlicer/issues/15604
- #17996: Paketli Creality K2 (Pro değil) ve SPARKX i7 profilleri `retraction_distances_when_cut` aralığını aşıyor, CLI -18 ile duruyor. K2 Pro profilinde değer 18, testte geçti. https://github.com/OrcaSlicer/OrcaSlicer/issues/17996
- #17750, #17751: `--scale` çok parçalı nesneleri dağıtıyor; PrusaSlicer 3MF'lerinde parça başına ekstrüder kayboluyor. https://github.com/OrcaSlicer/OrcaSlicer/issues/17750
- #15971: `--arrange` yasak bölgeye malzeme yerleştirebiliyor. https://github.com/OrcaSlicer/OrcaSlicer/issues/15971
- #17362: Windows'ta eşzamanlı çok nesneli 3MF yüklemede yarış durumu. https://github.com/OrcaSlicer/OrcaSlicer/issues/17362
- #17795: Dilimleme hattı eklentileri CLI'de çalışmıyor; çıkış 0, eklenti hiç çağrılmıyor. https://github.com/OrcaSlicer/OrcaSlicer/issues/17795
- #14160: SliceCore kütüphanesi + `orca-server` HTTP API önerisi etkinlik olmadığı için 2026-11-23'te kapandı. https://github.com/OrcaSlicer/OrcaSlicer/issues/14160

Olumlu yön: 2.4.2'den sonra en az 30 CLI ile ilgili PR birleşti (çökme korumaları, argüman ayrıştırma, hata nedeni raporu, `compatible_printers_condition` değerlendirmesi). CLI aktif bakım görüyor ama hâlâ ikinci sınıf arayüz. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/pulls?q=is%3Apr+is%3Amerged+CLI

## 2. Profil sistemi

- Dört tip: `machine_model` (ürün), `machine` (nozül varyantı), `filament`, `process`. Dosya adı `name` + `.json`. Kaynak: https://www.orcaslicer.com/wiki/developer_reference/how_to_create_profiles.html
- Kalıtım yalnızca `inherits` alanıyla olur; değer ebeveynin tam `name` değeridir. `@System`, `@base` gibi ekler kalıtım yaratmaz. `instantiation: "false"` olanlar seçilemeyen taban profillerdir. Aynı kaynak.
- Uyumluluk isimle değil `compatible_printers` listesiyle (filament ve proses için) belirlenir; `@hedef` eki yalnızca niyeti anlatır. Aynı kaynak. CLI ayrıca `compatible_printers_condition` ifadesini değerlendiriyor (PR #15449). https://github.com/OrcaSlicer/OrcaSlicer/pull/15449
- Vendor dizini: `resources/profiles/<vendor>.json` dört liste tutar (`machine_model_list`, `machine_list`, `process_list`, `filament_list`); yalnızca listelenen dosyalar yüklenir. Ortak filamentler `OrcaFilamentLibrary` altındadır. Aynı kaynak.
- Depoda 72 vendor dizini var. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/tree/main/resources/profiles
- Konumlar (yerel gözlem, macOS): sistem profilleri `~/Library/Application Support/OrcaSlicer/system/`, kullanıcı profilleri `.../OrcaSlicer/user/<kullanıcı>/{machine,process,filament}/`. Sürüm paketlerinde sistem profilleri `.opc` önbelleği olarak gelir. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/blob/main/docs/HLSD/preset-cache.md
- 3MF proje dosyası (yerel gözlem): `Metadata/project_settings.config` (düzleştirilmiş tüm ayarlar), `model_settings.config`, `slice_info.config` (tahmini süre, ağırlık, `support_used`, filament kullanımı), `plate_N.json` (sınır kutuları, tabla tipi), `plate_N.gcode` ve `.md5`.
- Doğrulama araçları: `scripts/check_profile.sh`, `scripts/orca_profile_tool.py`, `OrcaSlicer_profile_validator`. 2.5.0'dan itibaren her paketli profil CI'da otomatik test dilimleniyor. Kaynak: profil wiki sayfası ve https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.0-alpha

### Programla profil seçmenin doğru yolu (çıkarım, yerel testlere dayanır)

1. Slicer sürümünü sabitle ve en az v2.5.x kullan; 2.4.2 ve öncesi CLI'de kalıtımı çözmediği için güvenli değil.
2. Sistem profil JSON'larını slicer sürümüyle aynı git etiketinden al, içerik özetini kaydet.
3. Dosya yoluyla seç (`--load-settings`, `--load-filaments`), geçersiz kılmaları `--anahtar=değer` ile ver; profili yerinde düzenleme.
4. `--curr-bed-type` değerini her zaman açıkça ver.
5. Dilimden sonra G-code sonundaki ayar dökümünü istenen çözülmüş değerlerle karşılaştır. Çıkış kodu 0 tek başına kanıt değil (#15450 ve 2.4.2 bulgusu).
6. Kullanıcı profillerinde iki seviyeli kullanıcı→kullanıcı kalıtımından kaçın (#15604).

## 3. Creality K2 Pro desteği

- OrcaSlicer'da resmi K2 Pro profili var: 0.2 / 0.4 / 0.6 / 0.8 nozül makine profilleri, 21 proses profili, Creality vendor'ında 199 K2 ailesi filament girdisi. v2.3.2'den beri listede. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/tree/main/resources/profiles/Creality/machine , https://github.com/OrcaSlicer/OrcaSlicer/issues/12336
- Profiller Creality Print'ten türetilmiş: 2.5.0-alpha notu "mevcut profiller 7.1 değerlerine güncellendi" diyor; makine profilinin başlangıç G-code'u kasıtlı olarak "generated by Creality_Print" başlığı taşıyor. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.0-alpha
- Yerel karşılaştırma (Creality Print 7.3.1 ile Orca v2.5.3): "0.20mm Standard @Creality K2 Pro 0.4 nozzle" prosesinde ortak anahtarların değerleri aynı. Makine profilinde bazı gerçek farklar var (`creality_flush_time` 119 / 86, `machine_load_filament_time` 24 / 86, `host_type`). Filament adlandırması farklı (Creality Print nozül başına, Orca "-all"). Creality Print 2047, Orca'nın Creality vendor'ı 1367 preset içeriyor.
- CFS: 2.4.x ile "CrealityPrint" host tipi geldi ve CFS yuva eşitlemesi eklendi; 2.5.0-rc ve 2.5.1'de düzeltmeler sürdü. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.0-rc , https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.1
- K2 Pro'ya özgü açık Orca sorunları:
  - #16862: `purge_in_prime_tower=1` yüzünden her renk değişiminde çift temizleme (CFS zaten atık kanalına boşaltıyor). https://github.com/OrcaSlicer/OrcaSlicer/issues/16862
  - #15359: `host_type: crealityprint` ile Device sekmesi yenilemesi baskı ortasında `FIRMWARE_RESTART` gönderip işi yok edebiliyor. https://github.com/OrcaSlicer/OrcaSlicer/issues/15359
- G-code gönderme yolları:
  - Creality'nin kendi protokolü: Orca kaynak kodunda WebSocket üzerinden JSON komutları (`boxsInfo`, `reqGcodeFile`) ve çok parçalı HTTP yükleme. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/blob/main/src/slic3r/Utils/CrealityPrint.cpp
  - Moonraker: Orca sürüm notları Creality K serisini Moonraker üzerinden bağlanan Klipper yazıcılar arasında sayıyor; Moonraker'ın dosya yükleme uç noktası `/server/files/upload`. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.0-beta , https://github.com/Arksine/moonraker/blob/master/docs/external_api/file_manager.md
  - Stok K2 Pro yazılımında Moonraker'ın root gerektirmeden açık olup olmadığı doğrulanamadı. Bir forum kullanıcısı `IP:4408` ile çalıştığını bildiriyor (tek kaynak, teyitsiz). https://forum.creality.com/t/orcaslicer-2-4-1-k2-pro-cfs-device-control-findings/52221
- Creality Print tarafı: güncel sürüm v7.3.3 (2026-11-25). Bir kullanıcı raporuna göre 7.3.0'dan beri "Send" yalnızca bulut üzerinden gidiyor ve sessiz başarısızlıklar var; Creality yanıt vermemiş (tek kaynak, forum). https://forum.creality.com/t/creality-print-7-3-on-a-k2-pro-no-direct-printing-silent-failures-and-no-answer-from-support/54033
- Creality Print CLI: kaynakta `--cli` bayrağıyla girilen ayrı bir CLI modu var (`src/slic3r/CLI/`). Yerel 7.3.1'de `--cli` olmadan `--help` vermek arayüzü açtı. `--cli` modunun 7.3.1'de çalışıp çalışmadığı test edilmedi. Kaynak: https://github.com/CrealityOfficial/CrealityPrint/tree/master/src/slic3r/CLI

## 4. Fork maliyeti

- Depo boyutu: GitHub API'ye göre yaklaşık 1,64 GB; 67 MB C++ kaynağı. Son 52 haftada 5498 commit; 2026'nın ilk 11 ayında 2441 birleşmiş PR, yalnızca Kasım'da 355. Kaynak: https://api.github.com/repos/OrcaSlicer/OrcaSlicer , https://github.com/OrcaSlicer/OrcaSlicer/pulls?q=is%3Apr+is%3Amerged
- Sürüm sıklığı: 2026'da 2.3.2 (Mart), 2.4.0 / 2.4.1 / 2.4.2 (Haziran–Temmuz), 2.5.0 / 2.5.1 / 2.5.2 / 2.5.3 (7–28 Kasım, haftalık). 2.5.0 yaklaşık 1300 PR içeriyor. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/releases
- macOS derlemesi: Xcode, CMake ve Homebrew paketleri gerekiyor; tek komut `./build_release_macos.sh`. Wiki süre vermiyor. Resmi CI'da bağımlılıklar önbellekteyken macOS arm64 uygulama derlemesi 14,4 dakika, evrensel paketleme 7,5 dakika sürdü. Bağımlılıkların sıfırdan derleme süresi doğrulanamadı. Kaynak: https://www.orcaslicer.com/wiki/developer_reference/how_to_build/how_to_build_macos.html , https://github.com/OrcaSlicer/OrcaSlicer/actions/runs/46673692617
- Mevcut fork'ların upstream takibi:
  - Snapmaker/OrcaSlicer: upstream `main`'in 8137 commit gerisinde, 708 commit ileride; 2026-11-27'de hâlâ "v2.4.2" yayımlıyor, upstream 2.5.3'te. https://github.com/Snapmaker/OrcaSlicer
  - Creality Print: git fork'u değil, ayrı depo; upstream geçmişini paylaşmıyor ve toplu "sync: update CrealityPrint sources" commit'leriyle güncelleniyor. Hangi Orca sürümüne dayandığı doğrulanamadı. 243 açık issue. https://github.com/CrealityOfficial/CrealityPrint
  - ElegooSlicer: son push 2026-09-23. https://github.com/ELEGOO-3D/ElegooSlicer
  - JusPrin (Obico'nun "AI slicer" Orca fork'u): aktif, v2.1.1 2026-12-01. Upstream'e göre konumu doğrulanamadı. https://github.com/TheSpaghettiDetective/JusPrin
  - Çıkarım: tam zamanlı ekibi olan üreticiler bile upstream'in aylarca gerisinde kalıyor; tek kişilik bir projede bu fark daha hızlı açılır.
- Lisans (AGPL-3.0). Bu bölüm hukuki görüş değildir.
  - OrcaSlicer README: yazılımın herhangi bir parçasını herhangi bir şekilde kullanan yazılımın aynı lisansla yayımlanması gerektiğini söylüyor. https://github.com/OrcaSlicer/OrcaSlicer#license
  - FSF SSS: boru, soket ve komut satırı argümanları "normalde iki ayrı program arasında kullanılan" mekanizmalardır; ancak iletişim karmaşık iç veri yapılarını değiş tokuş edecek kadar yakınsa birleşik program sayılabilir. https://www.gnu.org/licenses/gpl-faq.html#MereAggregation
  - FSF SSS: değişiklikleri özel kullanmak serbesttir, yayımlama zorunluluğu dağıtımla başlar. AGPL ek olarak, değiştirilmiş sürümle ağ üzerinden etkileşen kullanıcılara kaynak sunmayı şart koşar. https://www.gnu.org/licenses/gpl-faq.html#GPLRequireSourcePostedPublic , https://www.gnu.org/licenses/gpl-faq.html#UnreleasedModsAGPL
  - Çıkarım: CLI'yi ayrı süreç olarak çağıran, dosya ve argümanla konuşan cadai-maker kendi lisansını seçebilir. Fork ise dağıtıldığı anda tamamen AGPL olur. Orca'nın Python eklentileri gömülü yorumlayıcıda aynı adres alanında çalıştığı için FSF ölçütüne göre birleşik program sayılma olasılığı yüksektir; resmi beceri deposu da AGPL-3.0. https://github.com/OrcaSlicer/orcaslicer-mcp-skills

## 5. Slicer içine AI ekleme girişimleri

- **OrcaSlicer resmi MCP (en önemli bulgu).** PR #17819 "Official OrcaSlicer MCP support" 2026-11-26'da `main`'e birleşti (565 dosya, +186.134 satır). Yaklaşık 130 komut (proje, nesne, plaka, preset, ayar, filament, yazıcı, baskı, kalibrasyon, eklenti) ve Design sekmesi için 88 komut daha. HTTP (yalnızca loopback, bearer token, varsayılan port 13619) ve stdio köprüsü; `--mcp`, `--mcp-port`, `--mcp-stdio`, `--run <dosya.json|.py>` bayrakları. Varsayılan olarak kapalı. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/pull/17819 , https://github.com/OrcaSlicer/OrcaSlicer/blob/main/docs/HLSD/mcp-server.md , https://github.com/OrcaSlicer/OrcaSlicer/blob/main/docs/HLSD/mcp-tools.md
  - v2.5.3 etiketinde yok (`docs/HLSD/mcp-server.md` o etikette 404); yalnızca `main` / gece derlemelerinde. Kararlı sürüme ne zaman gireceği doğrulanamadı.
  - Başsız değil: tasarım belgesi sunucunun GUI süreci içinde çalıştığını açıkça söylüyor.
  - Replay biçimi 0.x; belge, ana sürüm 0 iken bir derlemenin yalnızca kendi alt sürümünü okuduğunu söylüyor. Yani arayüz henüz kararlı değil.
  - Dilim geri bildirimi için `plate_slice`, `plate_slice_stats` (özet, özellik / katman / nesne başına süre ve ağırlık), `project_export`, ekran görüntüsü komutları var.
- **OrcaSlicer Python eklenti sistemi** (2.5.0, 2026-11-07): gömülü CPython; yetenekler Script, Slicing pipeline, Pages, Printer agent, Resource texture. `orca.host` salt okunur. İzinler korumalı alan değil. Resmi belge otomatik test paketi olmadığını söylüyor. CLI'de çalışmıyor (#17795). Kaynak: https://www.orcaslicer.com/wiki/developer_reference/plugin_development/plugin_development.html , https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.0 , https://github.com/OrcaSlicer/OrcaSlicer/issues/17536
- Topluluk direnci de var: MCP isteği #13763'te "AI bir eklentide, fork'ta ya da ayrı yazılımda olmalı" itirazı yapıldı. https://github.com/OrcaSlicer/OrcaSlicer/issues/13763
- **Creality Print**: 7.2.0'da "AI Edition" ve AI Assistant, 7.3.0'da DeepSeek Harness tabanlı asistan ve AI parametre önerileri. Kaynak: https://github.com/CrealityOfficial/CrealityPrint/releases/tag/v7.2.0 , https://github.com/CrealityOfficial/CrealityPrint/releases/tag/v7.3.0
- **Bambu Lab**: yazıcı tarafında AI hata tespiti, MakerWorld'de AI model üretimi (Aimia). Bambu Studio içinde MCP veya asistan bulunamadı (GitHub issue aramasında sonuç yok). Kaynak: https://all3dp.com/4/bambu-lab-unites-top-ai-3d-generators-in-makerworld-with-the-new-aimia-hub/ , https://wiki.bambulab.com/en/h2d/manual/h2d-firmware-release-history
- **PrusaSlicer**: MCP / AI asistan issue'su bulunamadı; eklenti sistemi olduğuna dair kanıt bulunamadı (doğrulanamadı).
- **Cura**: GUI için Python eklentileri ve CuraEngine için "slot" tabanlı motor eklentileri var. Kaynak: https://github.com/Ultimaker/Cura/wiki/Plugins-And-Packages , https://github.com/Ultimaker/Cura/discussions/15629
- Dış MCP örnekleri: MaxEllis/orcaslicer-mcp (135 yıldız) ve birkaç küçük CLI sarmalayıcı. Kaynak: https://github.com/MaxEllis/orcaslicer-mcp

## 6. Alternatif motorlar

| Motor | CLI | K2 Pro profili | Lisans | Değerlendirme |
|---|---|---|---|---|
| OrcaSlicer | Var, aktif bakım | Var (4 nozül) | AGPL-3.0 | 72 vendor dizini; en geniş üçüncü taraf profil seti |
| Creality Print | `--cli` modu var, belgesiz | Asıl kaynak | AGPL-3.0 | Yalnızca Creality'ye bağlar |
| Bambu Studio | Var (Orca CLI'nin atası) | Doğrulanamadı | AGPL-3.0 | Bambu odaklı |
| PrusaSlicer | Var: `--export-gcode`, `--export-3mf`, `--load`, `--info`, `--datadir` | Yok (üçüncü taraf ayar deposunda K2 Pro araması boş) | AGPL-3.0 | Sistem profilini isimle seçme belgelenmemiş; `.ini` gerekir |
| CuraEngine | Var: `CuraEngine slice -j tanım.json` | Yok (Cura tanımlarında yalnızca `creality_k1max`) | AGPL-3.0 (motor), LGPL-3.0 (Cura) | Farklı profil formatı; Orca profilleri kullanılamaz |

Kaynaklar: https://manpages.debian.org/trixie/prusa-slicer/prusa-slicer.1.en.html (2.9.2 man sayfası), https://github.com/prusa3d/PrusaSlicer-settings-non-prusa-fff , https://github.com/Ultimaker/Cura/tree/main/resources/definitions , https://github.com/Ultimaker/CuraEngine

- libslic3r'ı kütüphane olarak kullanma: kararlı bir kütüphane API'si ya da bakımlı Python bağı bulunamadı. Bunu hedefleyen SliceCore / `orca-server` önerisi (#14160) kapandı. Bağlamak hem AGPL'yi doğrudan tetikler hem de fork kadar bakım yükü getirir.
- PrusaSlicer 3.0.0 alfa aşamasında (alpha15, 2026-11-24) ve yapılandırma dizinini değiştiriyor; önümüzdeki dönemde CLI ve profil düzeni değişebilir. https://github.com/prusa3d/PrusaSlicer/releases

## 7. Dilim sonrası geri bildirim

- **Orca CLI istatistikleri**: `--export-statistics` → `plate_N.statistics.json` (2.5.x). Sürüm, birimler, özet, özellik dökümü, katman listesi, nesne listesi, destek hacmi. En zengin ve en ucuz kaynak (yerel test).
- **3MF içi**: `slice_info.config` içinde `prediction` (saniye), `weight`, `support_used`, filament başına `used_m` / `used_g`; `plate_N.json` içinde sınır kutuları (yerel test).
- **G-code yorumları**: `; total layer number`, `; filament used [mm|cm3|g]`, `; estimated printing time (normal mode)` ve sondaki tam ayar dökümü. Bu, profil doğruluğu denetiminin temelidir (yerel test).
- **Önizleme görüntüsü**: CLI yalnızca model küçük resmi üretir, takım yolu önizlemesi üretmez. Takım yolu görüntüsü için seçenekler: (a) Orca resmi MCP'sinin ekran görüntüsü ve `project_export format=toolpaths_obj` komutları (GUI gerekir); (b) mevcut Creality slicer MCP'sinin `get_view` aracı; (c) gcode-preview (TypeScript, MIT) ile kendi render'ın. Kaynak: https://github.com/OrcaSlicer/OrcaSlicer/blob/main/docs/HLSD/mcp-tools.md , https://github.com/xyz-tools/gcode-preview
- **Bağımsız süre tahmini**: klipper_estimator (MIT) var ama son push 2024-04-27; bakımı zayıf. https://github.com/Annex-Engineering/klipper_estimator

## Seçeneklerin puanlaması (1 kötü – 5 iyi)

| Ölçüt | Slicer fork'u | Dış katman + CLI | Hibrit (resmi MCP / eklenti, fork yok) |
|---|---|---|---|
| Uzun vadeli bakım | 1 | 4 | 3 |
| Yazıcı değiştirme esnekliği | 3 | 5 | 4 |
| Profil doğruluğu | 4 | 4 | 5 |
| Geliştirme hızı | 1 | 5 | 4 |
| Lisans serbestliği | 1 | 5 | 2 |
| Toplam | 10 | 23 | 18 |

Gerekçeler:

- Fork bakımı: yılda yaklaşık 5500 commit ve haftalık yama sürümleri; Snapmaker örneği 8137 commit geride.
- Dış katmanın bakım puanı 5 değil 4, çünkü CLI davranışı sürümler arasında değişiyor (2.4.2 → 2.5.x kalıtım, `.opc` geçişi) ve sürüm sabitleme ile regresyon testi şart.
- Profil doğruluğunda hibrit 5 alıyor, çünkü GUI kod yolu en çok test edilen yol; CLI'de #15450 gibi sessiz hatalar var.
- Hibritin bakım puanı 3, çünkü MCP ve eklenti API'leri bir aylık bile değil ve kararlılık sözü yok.
- "İnce fork" bu tabloda ayrı sütun değil: upstream MCP'yi ve eklentileri aldığı için ince fork'un sağlayacağı her şey artık fork'suz elde ediliyor.

## Tavsiye

1. **Çekirdek: dış katman + CLI.** cadai-maker'ın MCP sunucusu kendi sürecinde kalsın; slicer'ı alt süreç olarak çağırsın. Hiçbir slicer koduna bağlanma, hiçbir slicer'ı fork'lama.
2. **İki arka uç ile başla.**
   - `CrealityPrintBackend`: mevcut slicer MCP'ni sarmalar. K2 Pro ve özellikle CFS çok renkli işler için varsayılan, çünkü profillerin asıl kaynağı Creality ve Orca'da K2 Pro'ya özgü açık hatalar var (#16862, #15359).
   - `OrcaCliBackend`: sabitlenmiş OrcaSlicer ≥ 2.5.3. Yazıcı değişirse hazır yol; K2 Pro için de tek renkli işlerde çapraz doğrulama.
3. **Resmi Orca MCP'sini izle, şimdilik bağlanma.** Kararlı sürüme girip bir-iki yama sürümü gördükten sonra üçüncü arka uç (`OrcaMcpBackend`) olarak ekle: takım yolu ekran görüntüsü ve etkileşimli inceleme için. Çekirdek akış başsız CLI'de kalsın.
4. **Sürüm ve profil sabitleme.** Slicer ikili dosyasının sürümü ve özeti, profil JSON ağacının git etiketi ve özeti her dilim çıktısına yazılsın. Slicer güncellemesi, sabit bir model setinde "altın dilim" karşılaştırmasından geçmeden devreye girmesin.
5. **Her dilimde profil doğruluğu denetimi.** G-code sonundaki ayar dökümünü istenen çözülmüş değerlerle karşılaştır; yazıcı modeli, tabla boyutu, nozül, sıcaklıklar ve hacimsel hız uyuşmuyorsa çıktıyı reddet.

### Fork'a geçişi haklı çıkaracak somut tetikleyiciler

Aşağıdakilerden en az biri gerçekleşmeden fork'a geçme:

- Dilimleme algoritmasının kendisini değiştirmen gerekiyor (yeni dolgu, destek ya da yol planlama) ve bu, Python dilimleme hattı eklentisiyle yapılamıyor ya da eklenti CLI'de çalışmadığı için (#17795) otomasyona girmiyor.
- Engelleyici bir hata için upstream'e PR açtın ve 60 gün içinde ne birleşti ne de alternatif çözüm çıktı; hata her işi etkiliyor ve dışarıdan (profil geçersiz kılma, G-code son işleme) aşılamıyor.
- Upstream CLI'yi kaldırıyor ya da MCP / eklentileri ücretli veya hesap zorunlu hale getiriyor.
- Upstream lisansı ya da yönetişimi, sabitlediğin sürümde kalmayı güvenlik açısından sürdürülemez kılacak biçimde değişiyor.

Fork'a geçersen kural: yalnızca yama seti olarak tut (upstream etiketine yeniden uygulanabilir, mümkünse 10'dan az dosya), her yamayı upstream'e de gönder ve fork'u yine `SlicerBackend` arkasında kullan.

## Önerilen `SlicerBackend` arayüzü

Arayüz dosya ve düz veri alıp verir; slicer'a özgü anahtar adları arka ucun içinde kalır.

| İşlem | Girdi | Çıktı |
|---|---|---|
| `describe()` | — | Arka uç adı, slicer sürümü, ikili özeti, yetenek bayrakları (çok plaka, çok renk, küçük resim, takım yolu görüntüsü, başsız) |
| `list_printers()` / `list_processes(printer)` / `list_filaments(printer)` | Filtreler | Kimlik, ad, nozül, tabla boyutu, uyumluluk |
| `resolve_profile(ref)` | Profil kimliği | Düzleştirilmiş anahtar-değer, kalıtım zinciri, kaynak dosya özeti |
| `describe_setting(key)` / `search_settings(query)` | Anahtar ya da sorgu | Tip, aralık, birim, açıklama |
| `validate(job)` | İş tanımı | Hata ve uyarı listesi (uyumsuz profil, aralık dışı değer, tabla tipi) |
| `inspect_model(path)` | Model dosyası | Sınır kutusu, üçgen sayısı, manifold durumu |
| `prepare(job)` | Modeller, dönüşümler, yerleşim, yönlendirme, plaka ataması | Proje dosyası (3MF), plaka başına yerleşim |
| `slice(job)` | Proje ya da modeller, profil üçlüsü, geçersiz kılmalar, tabla tipi, filament-yuva eşlemesi | Plaka başına G-code, dilimlenmiş 3MF, normalleştirilmiş çıkış durumu |
| `get_stats(result)` | Dilim sonucu | Süre, filament (mm, g, maliyet), katman sayısı, destek, katman ve nesne dökümü |
| `get_effective_settings(result)` | Dilim sonucu | G-code'dan okunan gerçek ayarlar (doğruluk denetimi için) |
| `render_preview(result, view)` | Dilim sonucu, kamera | PNG ya da "desteklenmiyor" |
| `provenance(result)` | Dilim sonucu | Slicer sürümü, profil özetleri, komut satırı, geçersiz kılmalar |

Bilinçli olarak arayüz dışında bırakılanlar: yazıcıya yükleme, baskıyı başlatma, CFS yuva okuma. Bunlar ayrı bir `PrinterTransport` arayüzüne aittir (bugün Creality K2 MCP'si, yarın Moonraker); slicer ile yazıcı bağlantısı ayrı değişir.

İş tanımında (`job`) slicer'dan bağımsız tutulması gereken alanlar: yazıcı kimliği, nozül çapı, tabla tipi, malzeme listesi ve yuva eşlemesi, kalite niyeti (katman yüksekliği, duvar, dolgu, destek), açık geçersiz kılmalar. Arka uç bunları kendi anahtarlarına çevirir ve çeviremediğini `validate` içinde hata olarak döndürür.

## Belirsizlikler ve eksikler

- Resmi Orca MCP'sinin hangi kararlı sürümde çıkacağı ve arayüzünün ne kadar kararlı kalacağı bilinmiyor.
- macOS'ta pencere sunucusu olmayan ortamda (SSH, launchd) CLI küçük resim üretimi test edilmedi.
- Stok K2 Pro yazılımında Moonraker erişiminin durumu ve portu teyit edilemedi; forum bilgisi tek kaynaklı.
- Creality Print'in hangi OrcaSlicer sürümüne dayandığı ve `--cli` modunun yerel 7.3.1'de çalışıp çalışmadığı doğrulanmadı.
- Çok renkli (CFS) ve çok plakalı işler yerel olarak test edilmedi; yalnızca tek filamentli tek plaka dilimlendi. #16862 bu yüzden yalnızca issue'ya dayanıyor.
- OrcaSlicer bağımlılıklarının macOS'ta sıfırdan derleme süresi ölçülmedi.
- Lisans değerlendirmesi FSF SSS'sine ve README'ye dayanan bir çıkarımdır; ürün dağıtılacaksa hukukçu görüşü gerekir.
- Bambu Studio ve PrusaSlicer'da AI / eklenti girişimi "bulunamadı" sonucu GitHub issue aramasına dayanıyor; yokluk kanıtı zayıftır.
- Yerel test sırasında Creality Print `--help` ile çağrılınca ikinci bir arayüz örneği açıldı ve kapatıldı; önceden açık olan örneğe dokunulmadı.

## Kaynaklar

- OrcaSlicer deposu ve sürümleri: https://github.com/OrcaSlicer/OrcaSlicer , https://github.com/OrcaSlicer/OrcaSlicer/releases
- OrcaSlicer CLI wiki: https://www.orcaslicer.com/wiki/cli/cli_mode , https://www.orcaslicer.com/wiki/cli/cli_actions , https://www.orcaslicer.com/wiki/cli/cli_transform , https://www.orcaslicer.com/wiki/cli/cli_misc
- CLI kaynak kodu: https://github.com/OrcaSlicer/OrcaSlicer/blob/main/src/OrcaSlicer.cpp , https://github.com/OrcaSlicer/OrcaSlicer/blob/main/src/libslic3r/PrintConfig.cpp , https://github.com/OrcaSlicer/OrcaSlicer/blob/main/src/libslic3r/Utils.hpp
- Profil belgeleri: https://www.orcaslicer.com/wiki/developer_reference/how_to_create_profiles.html , https://www.orcaslicer.com/wiki/developer_reference/preset_and_bundle.html , https://github.com/OrcaSlicer/OrcaSlicer/blob/main/docs/HLSD/preset-cache.md
- MCP ve eklenti: https://github.com/OrcaSlicer/OrcaSlicer/pull/17819 , https://github.com/OrcaSlicer/OrcaSlicer/blob/main/docs/HLSD/mcp-server.md , https://github.com/OrcaSlicer/OrcaSlicer/blob/main/docs/HLSD/mcp-tools.md , https://www.orcaslicer.com/wiki/developer_reference/plugin_development/plugin_development.html , https://github.com/OrcaSlicer/orcaslicer-mcp-skills
- Issue ve PR'lar: #12336, #13451, #13763, #14160, #15359, #15438, #15449, #15450, #15604, #15971, #16047, #16862, #17362, #17536, #17750, #17795, #17996 (hepsi https://github.com/OrcaSlicer/OrcaSlicer/issues/ ya da /pull/ altında)
- Derleme: https://www.orcaslicer.com/wiki/developer_reference/how_to_build/how_to_build_macos.html , https://github.com/OrcaSlicer/OrcaSlicer/actions/runs/46673692617
- Creality: https://github.com/CrealityOfficial/CrealityPrint , https://github.com/CrealityOfficial/CrealityPrint/releases , https://forum.creality.com/t/orcaslicer-2-4-1-k2-pro-cfs-device-control-findings/52221 , https://forum.creality.com/t/creality-print-7-3-on-a-k2-pro-no-direct-printing-silent-failures-and-no-answer-from-support/54033
- Fork'lar: https://github.com/Snapmaker/OrcaSlicer , https://github.com/ELEGOO-3D/ElegooSlicer , https://github.com/TheSpaghettiDetective/JusPrin
- Lisans: https://www.gnu.org/licenses/gpl-faq.html
- Alternatifler: https://github.com/prusa3d/PrusaSlicer , https://manpages.debian.org/trixie/prusa-slicer/prusa-slicer.1.en.html , https://github.com/prusa3d/PrusaSlicer-settings-non-prusa-fff , https://github.com/Ultimaker/Cura , https://github.com/Ultimaker/CuraEngine , https://github.com/Ultimaker/Cura/discussions/15629
- Geri bildirim araçları: https://github.com/xyz-tools/gcode-preview , https://github.com/Annex-Engineering/klipper_estimator , https://github.com/Arksine/moonraker/blob/master/docs/external_api/file_manager.md
- Üreticilerin AI özellikleri: https://all3dp.com/4/bambu-lab-unites-top-ai-3d-generators-in-makerworld-with-the-new-aimia-hub/ , https://wiki.bambulab.com/en/h2d/manual/h2d-firmware-release-history

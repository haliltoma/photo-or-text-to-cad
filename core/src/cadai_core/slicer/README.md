# slicer: yönetimli OrcaSlicer ve profil kütüphanesi

Hiçbir yazıcıya özel kod yok: yazıcı, filament ve süreç yalnızca OrcaSlicer'ın stok profilleri
(veya kullanıcı profilleri) üzerinden seçilir. `OrcaSlicerBackend`, `backends/api.py`
içindeki `SlicerBackend` sözleşmesini uygular.

## Disk düzeni (`<veri>/`, `CADAI_DATA_DIR` ile değişir)
```
slicers/orca/<sürüm>/          kurulu sürüm (install.json: dosya, sha256, doğrulama kipi, imza)
slicers/orca/state.json        etkin, önceki, duman testi kayıtları, reddedilenler, geçmiş
slicers/downloads/             doğrulanmış indirmeler (+ .part: sürdürülebilir)
slicers/.lock                  aynı anda tek kurulum/etkinleştirme
profiles/orca/<etiket>/        o git etiketinin sistem profili JSON'u (<Üretici>.json + <Üretici>/...)
user_profiles/orca/<tür>/      kullanıcı profilleri (kalibrasyon, kişisel ayar)
cache/http/                    GitHub API yanıtları (ETag, 60 istek/saat sınırına karşı)
```
2.5.x paketleri yalnızca ikili `.opc` önbelleği taşır; okunabilir JSON aynı etiketin kaynak
arşivinden alınır (özet: GitHub kaynak arşivi için `digest` yayımlamıyor, ilk kullanımda
kaydedilir, commit `install` kaydında görünür).

## Güncelleme kuralı
Etkin sürüm = **bu makinede duman testinden geçen en yeni kararlı sürüm.**
`check_latest` -> `install` (boyut + sha256; `digest` yoksa güvenme-ilk-kullanım kaydı,
`status()` ve `InstallResult.warnings` içinde görünür) -> `smoke` -> `activate`.
Duman testi kalırsa sürüm reddedilenlere yazılır, etkin sürüm değişmez, neden
`last_activation_error`'a yazılır; `update()` bir sonraki adayı dener. `rollback()` önceki etkin
sürüme döner. `KNOWN_BAD` (2.4.2: CLI kalıtımı sessizce yanlış çözer, çıkış kodu 0) kurulmaz,
etkinleşmez. Kullanıcının kendi slicer'ı `add_external` ile tanınır, aynı duman testinden
geçmedikçe etkinleşmez. Duman testi: 20 mm küp x {Creality K2 Pro, Prusa MK4S, Voron 2.4 350,
Bambu Lab A1} (farklı kalıtım biçimleri), her biri `verify` + geometri denetimi; önceki
sürümle altın karşılaştırma (süre/filament ±%10, sıcaklıklar birebir) uyarı üretir.

## İzin verilen `overrides` (PRD K12; liste `overrides.py: ALLOWED`)
`layer_height`, `initial_layer_print_height` (makine min/max katman yüksekliği ve nozül sınırı),
`wall_loops`, `top_shell_layers`, `bottom_shell_layers`, `sparse_infill_density` (sayı = yüzde),
`sparse_infill_pattern`, `enable_support`, `support_type`, `brim_type`, `brim_width`,
`speed_scale` (0.25-1.5; mutlak baskı hızlarını çarpar, seyahat hızına dokunmaz).
Başka anahtar ve aralık dışı değer: `ok=False` + açık neden (`validate_overrides` ise
`OverrideError` fırlatır). Sıcaklık, G-code şablonları vb. yoktur.

## verify
`verify(request, result)` G-code'un ayar dökümünü çözülmüş profil + override ile karşılaştırır
(`verify.py: CHECKS`): nozül sıcaklığı (ilk/diğer katman), seçili tabla tipinin sıcaklıkları,
katman ve ilk katman yüksekliği, beş hat genişliği, hacimsel debi sınırı, duvar sayısı, dolgu
oranı/deseni, destek, brim, kabuk katmanları, bazı hızlar, nozül/filament çapı, baskı alanı,
`curr_bed_type`; ayrıca G-code gövdesinden: komutlanan sıcaklıklar, gözlenen katman
yükseklikleri, gözlenen en yüksek debi. Boş sonuç = uyumlu.

## Bilinen sınırlar
- **Windows ve Linux denenmedi.** Dosya seçimi (`releases.ASSET_RULES`) yayın listesi
  fixture'ıyla sınanır; zip açma yolu platformdan bağımsız sınanır; AppImage açma, Windows
  ikili adı (`orca-slicer.exe`) ve Linux başsız çalışma (xvfb gerekebilir) gerçek makinede
  görülmedi. Windows yükleyici `.exe` ve flatpak listelenir, otomatik kurulmaz.
- Uyumluluk ifadeleri: `and/or/not`, karşılaştırmalar, `=~`/`!~` (tam eşleşme, `.` satır
  sonunu da yer), `x[n]`, sayı/dize/`true`/`false`. Aritmetik, `?:`, işlev çağrısı yok;
  tanımsız değişken (`printer_notes` gibi her zaman var olanlar boş dize sayılır) ya da
  desteklenmeyen sözdizimi `Compatibility.UNKNOWN` verir; `compatible()` bunu `True` sayar
  (yalnızca kanıtlanmış uyumsuzluk `False`), `compatibility()` üç değeri de gösterir.
- `PrinterLimits.bed_type`: makine profilindeki `default_bed_type` (ad ya da 1-4 dizini);
  yoksa `Textured PEI Plate`. Filament o tablayı desteklemiyorsa çağıran seçer.
- `support_filament_mm` G-code'daki destek hareketlerinin E toplamıdır (geri çekme hariç).
- Arc (G2/G3) uzunluğu hesaplanır; `--export-statistics` kullanılmaz.
- STEP girdisi yönlendirilemez (önce ağa çevrilmeli); 3MF yönlendirilirse birleştirilmiş ağ olur.
- Testler `~/.cache/cadai-maker-tests/slicer` altında paylaşılan bir veri klasörü kullanır
  (`CADAI_SLICER_TEST_HOME`); 2.4.2 negatif testi `CADAI_SLICER_BAD_APP` ister.

## Tabla tipi ve sıcaklıklar (`bedtype.py`, `materials.py`)
`PrinterLimits.bed_type` yalnızca makine profilinin varsayılanını ya da `Textured PEI Plate`
yedeğini söyler: seçim değildir. Seçim `OrcaSlicerBackend.choose_bed_type(machine, filament)`
ile, filament profilinin kalıtım zincirindeki AÇIK tanımlardan yapılır (`ProfileLibrary.chain_links`
her halkanın kendi tanımladığı anahtarları verir; kök `fdm_filament_common` sayılmaz). Tek tip
açıkça tanımlıysa o seçilir, birden çok ya da hiç yoksa `bed_type=None` döner ve kullanıcıya sorulur.
Bir tablanın anahtarı zincirde hiç yoksa slicer kendi genel varsayılanını (45 °C) kullanır: bu,
PETG'nin 45 °C tablada dilimlenmesinin nedeniydi. `temperatures()` nozül/tabla sıcaklıklarını ve
`materials.py` aralığına göre uyarıları verir. Duman testi komutlanan tabla sıcaklığının
filament türüne uygunluğunu da denetler.

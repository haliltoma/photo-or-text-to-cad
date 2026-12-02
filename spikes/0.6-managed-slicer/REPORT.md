# Deneme 0.6 — Uygulama yönetimli slicer

**Tarih:** 2026-12-01 · **Platform:** macOS arm64 · **Sonuç:** geçti

`./verify.sh` ana oturumda yeniden koşturuldu: 33 test geçti, atlanan test yok, `VERIFY OK`.

## Kanıtlanan

- OrcaSlicer v2.5.3 (macOS universal DMG) indirildi; sha256 GitHub yayın API'sindeki `digest` alanıyla eşleşti.
- Bozuk indirme reddediliyor ve dosya siliniyor.
- Duman testi iki farklı üreticinin profiliyle (Creality K2 Pro, Prusa MK4S) 20 mm küp dilimliyor ve G-code'daki değerleri kendi `inherits` + `include` çözücüsünün hesapladıklarıyla karşılaştırıyor.
- 2.5.3 ikisinde de geçti (220 °C ve 12 mm³/s; 230/220 °C ve 15 mm³/s).
- Kurulu 2.4.2 çıkış kodu 0 verdiği halde kaldı:

```
creality-k2pro: config:nozzle_temperature_initial_layer expected 220.0 got 200.0
creality-k2pro: config:filament_max_volumetric_speed expected 12.0 got 2.0
creality-k2pro: flow:observed_max_reaches_limit expected >= 10.8 got 2.018
prusa-mk4s: slicer failed: rc=239 "process not compatible with printer"
```

- Başarısız sürüm etkinleşmiyor; etkin sürüm 2.5.3 olarak kalıyor.
- Kurulu 2.4.2'ye dokunulmadı; her çalıştırma izole `--datadir` ile, GUI açılmadan yapıldı.

## Tuzaklar

- CLI, sistem profillerinin kalıtımını yalnızca deponun kendi düzeninde (`<Üretici>.json` + `<Üretici>/…`) çözüyor; düz dizinde `Preset was not found in the loaded bundle` veriyor.
- Kalıtım için `inherits` yetmiyor; Prusa filament profilleri `include` anahtarını da kullanıyor.
- `--curr-bed-type` değeri enum adı olmalı (`High Temp Plate`); arayüzdeki "Smooth PEI" etiketi çalışmıyor.
- macOS: programla indirilen dosyada karantina özniteliği olmuyor; `install` yine de temizliyor. Kopyalanan uygulama noter onaylı imzayı koruyor.
- 2.4.2 hata nedenini çalışma dizinine `NNNNN.log` olarak yazıyor.

## Eksik kalanlar

- Ayrı sağlama dosyası yok; bütünlük GitHub `digest` alanına dayanıyor (bakılan 7 yayında dolu). Özet olmayan durum için ilk kullanımda hash kaydeden yedek yol yazıldı ve test edildi, gerçek indirmede kullanılmadı.
- Profil manifestini budama yalnızca bu iki üreticide denendi.
- Rapor 08 §5.4'teki altın karşılaştırma ve uyumsuzluk reddi maddeleri yapılmadı.
- Ayrı bir `rollback` komutu yok (etkinleştirme başarısızsa eski sürüm kalıyor).
- Windows ve Linux dosya adları ve açma yöntemi yazıldı, denenmedi.
- PrusaSlicer ikinci arka uç olursa çözücü, anahtar eşlemesi ve duman testi yeniden yazılır; indirme ve etkinleştirme aynı kalır.

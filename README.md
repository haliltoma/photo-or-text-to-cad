# cadai-maker

Metin, fotoğraf ya da dosyadan yola çıkıp **doğrulanmış, 3D yazıcıda basılabilir model** üreten masaüstü uygulaması. Bir yapay zekâ (MCP üzerinden) kalite kapılı bir "fabrika hattını" sürer; sen uygulamada izler, soruları yanıtlar ve karar verirsin.

> **Durum: geliştirme aşamasında (ön sürüm).** Yalnızca macOS (Apple Silicon) üzerinde geliştirildi ve elle denendi. Windows ve Linux paketleri CI'da derlenip duman testinden geçiriliyor; gerçek bir makinede hiç denenmedi. Hiçbir parça henüz gerçek bir yazıcıda basılarak doğrulanmadı.

## İndir

Kurulabilir paketler [Releases sayfasında](https://github.com/haliltoma/photo-or-text-to-cad/releases) (ön sürüm; en yenisi üstte). Her yayında `SHA256SUMS.txt` vardır.

| Platform | Dosya | Doğrulama düzeyi |
|---|---|---|
| macOS Apple Silicon | `.dmg` / `.zip` | Bu makinede paketli uygulama uçtan uca denendi (gömülü çekirdek, gerçek hat, model üretimi) + CI duman testi |
| macOS Intel | `.dmg` / `.zip` | Yalnızca CI'da derlenir ve duman testinden geçer; elle denenmedi |
| Windows 10/11 x64 | `-setup.exe` (NSIS) / taşınabilir `.zip` | Yalnızca CI; gerçek makinede denenmedi. Model üretimi sandbox yüzünden çalışmayabilir |
| Linux x64 | `.AppImage` / `.deb` | Yalnızca CI; gerçek makinede denenmedi. Model üretimi sandbox yüzünden çalışmayabilir |

Hangi platformun paketinin yayına girdiği ve duman testinin sonucu her yayının notlarında yazar; testi geçemeyen paket yayına konmaz.

**Paketler imzasızdır** (Apple Developer ID ve Windows sertifikası yok; macOS'ta yalnızca ad-hoc imza var). İşletim sistemi bu yüzden uyarır:

- **macOS:** uygulamaya sağ tıklayıp **Aç**'ı seçin ya da Sistem Ayarları > Gizlilik ve Güvenlik > "Yine de aç"; terminalden `xattr -dr com.apple.quarantine /Applications/cadai-maker.app`. İlk açılışta macOS çekirdeğin dosyalarını tarar, 10-30 sn sürebilir.
- **Windows:** SmartScreen'de **Ek bilgi > Yine de çalıştır**.
- **Linux:** AppImage için `chmod +x`; `.deb` için `sudo apt install ./dosya.deb`.

Gereksinimler: yapay zekâ paneli için kurulu Claude Code; dilimleyici (OrcaSlicer) ilk açılışta indirilir (internet gerekir). Paketleme ve yayın çıkarma: `packaging/README.md`.

## Ne yapar

Hat 11 istasyondan oluşur; kapıdan geçemeyen iş orada durur, düzeltilir, devam eder.

| # | İstasyon | Durum |
|---|---|---|
| 1–3 | Kabul, analiz (tasarım özeti, sorular, onay), yol seçimi | Çalışıyor |
| 4 | Üretim: parametrik model (build123d), korumalı ortamda | Çalışıyor |
| 5–6 | Sayısal ve görsel doğrulama | Çalışıyor |
| 7 | Mesh hazırlığı (fotoğraftan doğrudan model) | Henüz yok |
| 8–10 | Basılabilirlik, dilimleme (OrcaSlicer), geri besleme | Çalışıyor |
| 11 | Teslim: STL, STEP, G-code, raporlar | Çalışıyor |

İlkeler: her kontrol "geçti / kaldı / kontrol edilmedi" olarak raporlanır; ölçülemeyen şey geçti sayılmaz; yazıcı, filament ve ayarlar yalnızca dilimleyici profillerinden gelir (hiçbir yazıcıya özel kod yok); kapıları yalnızca insan kabul edebilir.

## Klasörler

| Klasör | İçerik |
|---|---|
| `core/` | Python çekirdeği: hat motoru, istasyonlar, geometri arka ucu ve sandbox, doğrulama, basılabilirlik, dilimleyici yönetimi, yerel sunucu, MCP sunucusu |
| `app/` | Electron + React masaüstü uygulaması |
| `bench/` | 30 parçalık kıyaslama seti, bağımsız hakem ve hat değerlendirme sonuçları |
| `packaging/` | Çekirdeği dondurma (PyInstaller), duman testleri, yayın notu ve simge üretimi |
| `docs/` | Ürün gereksinimleri (`prd.md`), yol haritası, görev panosu, araştırma raporları |
| `spikes/` | Erken kanıt denemeleri (üretim kodu değil) |

## Geliştirme ortamında çalıştırma (macOS)

Gerekenler: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 24+, pnpm 11.

```sh
cd core && uv sync
cd ../app && pnpm install && pnpm exec install-electron
pnpm dev
```

Uygulama çekirdeği kendisi başlatır ve dilimleyiciyi (OrcaSlicer) ilk açılışta kendi veri klasörüne indirir. Yapay zekâ, uygulamanın içindeki "Yapay zekâ" panelinden başlatılır (şimdilik kurulu bir Claude Code gerekir); başka MCP istemcileri için Ayarlar > "Gelişmiş: başka bir programdan bağlan".

## Testler

```sh
cd core && uv run pytest -q          # çekirdek (yaklaşık 25 dk; gerçek OrcaSlicer gerektiren testler önbellek yoksa atlanır)
cd app && ./verify.sh                # arayüz: tip, lint, birim, uçtan uca
cd bench && uv run pytest -q         # kıyaslama seti ve hakem
```

## Bilinen sınırlar

- **Windows ve Linux:** gerçek makinede denenmedi (yalnızca CI duman testi). Güvenilmeyen model kodunu çalıştıran sandbox yalnızca macOS'ta güçlü kipte çalışır; diğer platformlarda çekirdek, güvenli olmadığı için model kodunu çalıştırmayı reddeder.
- **Fotoğraf:** yapay zekâ fotoğrafı referans olarak görebilir; ölçüler kullanıcıdan gelir. Fotoğraftan doğrudan 3D model üretimi yok.
- **Gerçek baskı:** köprü, sarkma ve çarpılma eşikleri kalibrasyon baskılarıyla doğrulanmadı.
- **Yapay zekâ:** ölçümler Claude Sonnet ile yapıldı; başka modellerle başarı ölçülmedi.

## Üçüncü taraf yazılımlar

Uygulama [OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer)'ı (AGPL-3.0) depoya dahil etmez; çalışma anında resmi yayından indirir ve ayrı bir program olarak çalıştırır. Geometri için [build123d](https://github.com/gumyr/build123d) (Apache-2.0) kullanılır.

## Lisans

Henüz bir lisans seçilmedi; seçilene kadar tüm hakları saklıdır.

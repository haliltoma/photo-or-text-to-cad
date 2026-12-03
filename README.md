<div align="center">

# cadai-maker

**Yaz ya da fotoğrafını ver; ölçüleri doğrulanmış, 3D yazıcıda basılabilir model al.**

*Describe a part or drop a photo; get a measured, verified, printable 3D model.*

![durum](https://img.shields.io/badge/durum-alfa-orange)
![platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows%20(s%C4%B1n%C4%B1rl%C4%B1%20kip)-informational)
![python](https://img.shields.io/badge/python-3.12-blue)
![electron](https://img.shields.io/badge/electron-45-9cf)

<img src="docs/assets/hero.svg" width="880" alt="Katman katman basılan ve ölçüleri doğrulanan bir L braketin izometrik çizimi">

</div>

## Bu nedir?

cadai-maker bir masaüstü uygulamasıdır. Ne istediğini bir yapay zekâya yazarsın; yapay zekâ parçanın 3D modelini üretir; uygulama o modeli **sayılarla denetler** ve yazıcına hazır dosyayı verir.

Farkı şurada: yapay zekânın ürettiği modele güvenmez. Model, on bir istasyonlu bir **fabrika hattından** geçer. Her istasyonun sonunda bir kalite kapısı vardır; kapıdan geçemeyen iş orada durur, düzeltilir, sonra devam eder.

<div align="center">
<img src="docs/assets/pipeline.svg" width="880" alt="On bir istasyonlu fabrika hattı: iş sırayla ilerler, beşinci istasyonda durur, düzeltilir ve devam eder">
</div>

> [!WARNING]
> **Geliştirme aşamasında (alfa).** macOS (Apple Silicon) üzerinde geliştirildi. Çekirdek GitHub Actions'ta Linux (Ubuntu 22.04, x64) ve Windows (x64) üzerinde de sınandı (aşağıda ayrıntı); Windows'ta güçlü sandbox yoktur. Hiçbir parça henüz gerçek bir yazıcıda basılarak sınanmadı.

## Nasıl görünüyor

| Hat durduğunda | Dilim raporu ve teslim |
|---|---|
| ![Hat durdu: delik konumu tutmadı](app/evidence/12-delik-sapmasi-koyu.png) | ![Dilim raporu ve teslim edilen dosyalar](app/evidence/54-gercek-dilim-raporu-koyu.png) |
| Beklenen ve ölçülen değer, sapma, önerilen düzeltme ve hangi istasyondan yeniden çalışacağı. | Süre, filament, katman, sıcaklıklar; G-code'un seçilen ayarlarla uyumu. |

<div align="center">
<img src="app/evidence/24-yapay-zeka-paneli-baslamadan-koyu.png" width="720" alt="Uygulamanın içindeki yapay zekâ paneli">

*Yapay zekâ uygulamanın içinden başlar; ayrı bir terminal gerekmez.*
</div>

## Neler yapar

- **Tariften modele.** Metinle anlat ya da fotoğraf ver. Yapay zekâ önce bir *tasarım özeti* çıkarır; tahmin ettiği her ölçüyü sana sorar.
- **Sayısal doğrulama.** Hacim, dış ölçüler, delik çapı ve konumu, duvar kalınlığı model üzerinde ölçülür ve özetle karşılaştırılır. Örnek mesaj: *"Delik kanat1 beklenen konum (15,00; 0,00; 22,00), ölçülen (15,00; 0,00; 26,00): sapma 4,00 mm +Z yönünde."*
- **Görsel doğrulama.** Model çok açıdan çizilir; yapay zekâ çizime bakar. Göremediği özelliği "görünmüyor" diye bildirir, hat o özellik için ek görünüm üretir.
- **Basılabilirlik.** Sarkma, köprü, ince duvar, tablaya sığma, temas alanı ve baskı yönü; eşikler seçtiğin yazıcının profilinden gelir.
- **Dilimleme.** [OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer) ile; çıkan G-code'un içindeki gerçek ayarlar seçtiğin profille karşılaştırılır.
- **Geri besleme.** Dilim sonucundan ölçülmüş öneri: *"baş aşağı çevir: destek 12,1 cm³ → 0"*.
- **Teslim.** STL, STEP, G-code, model kodu ve bir rapor.

### Hattın kuralları

| Kural | Anlamı |
|---|---|
| Geçti / kaldı / kontrol edilmedi | Ölçülemeyen şey asla "geçti" sayılmaz. |
| Yazıcıdan bağımsız | Yazıcı, filament ve ayarlar yalnızca dilimleyici profillerinden gelir; kodda hiçbir yazıcı adı yoktur. |
| Kararı insan verir | Özeti, yazıcı kurulumunu ve bir uyarının kabulünü yalnızca sen uygulamadan onaylarsın; yapay zekâ kendi işini onaylayamaz. |
| Güvenilmeyen kod korumalı çalışır | Yapay zekânın yazdığı model kodu ağsız ve dosyalarına erişemeyen bir sandbox'ta çalışır. |
| Sınırlı ayar | Yapay zekâ yalnızca küçük bir ayar kümesini (destek, brim, duvar sayısı, katman, dolgu) değiştirebilir. |

## İstasyonlar

| # | İstasyon | Ne yapar | Durum |
|---|---|---|---|
| 1 | Kabul | Girdileri alır ve denetler | ✅ |
| 2 | Analiz | Tasarım özeti, sorular, onay | ✅ |
| 3 | Yol seçimi | Parametrik / mesh | ✅ (yalnızca parametrik) |
| 4 | Üretim | build123d modeli, sandbox içinde | ✅ |
| 5 | Sayısal doğrulama | Model ↔ özet | ✅ |
| 6 | Görsel doğrulama | Çizim ↔ tarif | ✅ |
| 7 | Mesh hazırlığı | Fotoğraftan doğrudan model | ⏳ henüz yok |
| 8 | Basılabilirlik | Bulgular, baskı yönü | ✅ |
| 9 | Dilimleme | OrcaSlicer + G-code doğrulaması | ✅ |
| 10 | Geri besleme | Ölçülmüş öneriler | ✅ |
| 11 | Teslim | Dosyalar ve rapor | ✅ |

## Ölçümler

Sayılar bu depodaki testlerden ve değerlendirmelerden gelir; ayrıntılar [`bench/line_eval/results/SUMMARY.md`](bench/line_eval/results/SUMMARY.md) içinde.

- **30 parçalık kıyaslama seti** (kolaydan uzmana: braket, kabuklu kutu, geçmeli tırnak, helis yay, kare-daire geçişi). Her parça, yapay zekânın görmediği beklenen değerlerle çalışan **bağımsız bir hakem** tarafından yargılanır.
- **Üç tur değerlendirme.** İlk turda 30 parçanın 26'sı hattan geçti; bir *sessiz hata* (hat "tamam" dedi, hakem reddetti) ve dört yanlış alarm bulundu, düzeltildi. Son turda 8 parçanın 8'i geçti; bilinen sessiz hata yok.
- **Testler:** çekirdekte 2200'den fazla, arayüzde 700'den fazla otomatik test.

Ölçümler Claude Sonnet ile yapıldı; başka modellerle başarı ölçülmedi.

## Geliştirme ortamında çalıştırma (macOS)

Gerekenler: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 24+, pnpm 11. Yapay zekâ için kurulu bir [Claude Code](https://claude.com/claude-code).

```sh
git clone https://github.com/haliltoma/photo-or-text-to-cad.git
cd photo-or-text-to-cad

cd core && uv sync
cd ../app && pnpm install && pnpm exec install-electron
pnpm dev
```

Uygulama açılınca:

1. Dilimleyici (OrcaSlicer) kendiliğinden indirilir ve bir deneme diliminden geçirilir.
2. Üst çubuktaki **Yapay zekâ** düğmesine bas, ne istediğini yaz, **Başlat**.
3. Soruları yanıtla, özeti onayla, yazıcını seç. Hat G-code'a kadar ilerler.

İlk açılışta bir **başlangıç rehberi** adım adım yol gösterir. Başka bir MCP istemcisi kullanmak istersen: Ayarlar → "Gelişmiş: başka bir programdan bağlan".

<details>
<summary><b>Testleri çalıştırma</b></summary>

```sh
cd core  && uv run pytest -q     # çekirdek (yaklaşık 25 dk)
cd app   && ./verify.sh          # arayüz: tip, lint, birim, uçtan uca
cd bench && uv run pytest -q     # kıyaslama seti ve hakem
```

Gerçek OrcaSlicer gerektiren testler, dilimleyici önbelleği yoksa nedenini yazarak atlanır.
</details>

## Depo yapısı

| Klasör | İçerik |
|---|---|
| [`core/`](core) | Python çekirdeği: hat motoru, istasyonlar, geometri arka ucu ve sandbox, doğrulama, basılabilirlik, dilimleyici yönetimi, yerel sunucu, MCP sunucusu |
| [`app/`](app) | Electron + React masaüstü uygulaması |
| [`bench/`](bench) | Kıyaslama seti, bağımsız hakem, değerlendirme sonuçları |
| [`docs/`](docs) | [Ürün gereksinimleri](docs/prd.md), [yol haritası](docs/roadmap.md), [görev panosu](docs/board.md), [araştırma raporları](docs/research) |
| [`spikes/`](spikes) | Erken kanıt denemeleri (üretim kodu değil) |

## Bilinen sınırlar

- **Platform durumu.** Çekirdeğin testleri üç sistemde GitHub Actions'ta koşar (`.github/workflows/ci.yml`: hızlı, geometri, dilimleyici katmanları).
  - **macOS (arm64):** güçlü sandbox (Seatbelt). Ana geliştirme ortamı.
  - **Linux (x64; Ubuntu 22.04 ve 24.04 koşuldu):** güçlü sandbox bubblewrap ile (ağ yok, yalnızca çıktı dizinine yazma, ev dizini ve proje görünmez, seccomp). `bwrap` kurulu değilse ya da kullanıcı ad alanları kapalıysa (Ubuntu 24.04 varsayılanı: `kernel.apparmor_restrict_unprivileged_userns=1`) güçlü kip yoktur; çekirdek nedenini ve ipucunu bildirir ve model kodunu çalıştırmayı reddeder. OrcaSlicer 2.5.3 AppImage'i **glibc 2.38+ (Ubuntu 24.04 ve sonrası)** ister ve ekransız çalışır; ayrıca `libopengl0`, `libwebkit2gtk-4.1-0`, `libgtk-3-0` gerekir.
  - **Windows (x64):** OrcaSlicer 2.5.3 taşınabilir zip'i kurulur ve CLI kipinde dilimler (üç üretici profiliyle duman testi geçti; 260 karakterlik yol sınırı için çalışma klasörü kısa tutulur). **Güçlü sandbox yoktur.** Model kodu yalnızca kullanıcı uygulamada "Sınırlı kip"i bilinçli olarak açarsa çalışır; bu kipte kod bu bilgisayarda kısıtsız dosya ve ağ erişimiyle çalışır (Job Object yalnızca süre, bellek, süreç sayısını sınırlar) ve her üretim raporu bunu uyarı olarak taşır. AppContainer tabanlı güçlü kip sonraki iş (`core/README.md`).
  - Doğrulanmadı: Linux arm64, Windows arm64, musl tabanlı Linux (OCP tekerleği yok), macOS x64.
  - Bilinen Windows sınırı: AI istemcisi MCP sunucusunun süreç ağacını sonlandırırsa daemon da kapanır; sonraki MCP çağrısı onu yeniden başlatır (veri kaybı yok).
- **Fotoğraf yalnızca referanstır.** Yapay zekâ fotoğrafa bakar, ama ölçüler senden gelir. Fotoğraftan doğrudan 3D model üretimi henüz yok.
- **Gerçek baskıyla doğrulanmadı.** Köprü, sarkma ve çarpılma eşikleri kalibrasyon baskılarıyla sınanmadı.
- **Bazı şekiller ölçülemiyor.** Genel kenar yuvarlatma yarıçapları, geçme toleransı ve dişler doğrudan ölçülmez; raporda "kontrol edilmedi" olarak görünür.
- **Paketler imzasız olacak.** Kurulum dosyaları yayımlandığında işletim sistemi "geliştirici doğrulanamadı" uyarısı verecek.

## English summary

<details>
<summary>What this is, in short</summary>

cadai-maker is a desktop app (Electron + a Python core) in which an AI drives an 11-station, quality-gated "factory line" over MCP: design brief → parametric model (build123d, run in a sandbox) → numeric verification against the brief → visual verification → printability → slicing with OrcaSlicer → G-code verification → delivery (STL, STEP, G-code).

Design rules: every check is *passed / failed / not checked* (an unmeasured check never counts as passed); nothing is printer-specific (printer, material and process come only from slicer profiles); approvals belong to the human, in the app; AI-written model code runs sandboxed; the AI can change only a small closed set of slicer settings.

Status: alpha. Developed on macOS (Apple Silicon); the core is also tested in CI on Linux (Ubuntu, x64: strong bubblewrap sandbox) and Windows (x64: no strong sandbox, an explicit user-enabled "limited mode" only); nothing has been validated on a physical printer yet. The UI and the reports are in Turkish.
</details>

## Üçüncü taraf yazılımlar

OrcaSlicer (AGPL-3.0) depoya dahil değildir; uygulama onu çalışma anında resmi yayından indirir ve ayrı bir program olarak çalıştırır. Geometri için [build123d](https://github.com/gumyr/build123d) (Apache-2.0) kullanılır.

## Lisans

Henüz bir lisans seçilmedi; seçilene kadar tüm hakları saklıdır.

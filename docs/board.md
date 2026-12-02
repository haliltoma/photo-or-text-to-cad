# cadai-maker — Görev Panosu

Canlı durum. Plan ve geçme ölçütleri: `docs/roadmap.md`. Kararlar: `docs/prd.md`.

**Kabul kuralı:** Bir görev, agent'ın beyanıyla değil, ana oturumun doğrulamayı kendisi yeniden koşturmasıyla "bitti" olur.

Durumlar: ✅ bitti ve doğrulandı · 🔄 çalışıyor · ⏳ sırada · 🔒 bir önceki göreve bağlı · ⏸ ertelendi

Son güncelleme: 2026-12-02

## Faz 0 — Kanıt denemeleri

| # | Görev | Agent · model | Durum | Kanıt |
|---|---|---|---|---|
| 0.1 | Depo kurulumu | ana oturum | ✅ | git deposu, klasör düzeni |
| 0.2 | Kıyaslama seti (18 parça + hakem) | developer · Sonnet | ✅ | `bench/`, 226 test |
| 0.3 | Çekirdek kıyası (3 kol) | developer ×3 · Sonnet | ✅ | 3 çekirdek 18/18; `bench/results/` |
| 0.4 | Paketleme denemesi | developer · Sonnet | ✅ | `spikes/0.4-packaging/REPORT.md` |
| 0.5 | Electron + daemon denemesi | developer · Sonnet | ✅ | `spikes/0.5-electron-daemon/REPORT.md` |
| 0.6 | Yönetimli slicer denemesi | developer · Sonnet | ✅ | `spikes/0.6-managed-slicer/REPORT.md`, 33 test |
| 0.7 | Mac'te fotoğraftan 3D | developer · Sonnet | ✅ | `spikes/0.7-image-to-3d/REPORT.md`; görsel başına ~9 dk, 10,5 GB; mesh'ler bağımsız ölçüldü |
| 0.8 | Token ölçümü | 1.4 içinde | ✅ | tool tanımları 2383 karakter (~595 token); durum özeti 343; durmuş çalıştırma 644; sınırlar testle sabit |
| 0.9 | Faz kararı, PRD 0.3 | ana oturum | ✅ | `docs/prd.md` 0.3 |

**Faz 0'dan çıkan kararlar:** ana çekirdek build123d (yetenek gerekçesiyle; kıyaslama ayırt etmedi) · PyInstaller + kalıcı daemon · OrcaSlicer 2.5.3+ ve duman testi zorunlu · Electron · Mac'te fotoğraftan 3D yalnızca yavaş taslak (organik nesne); mekanik parça parametrik yola.

## Faz 1 — Hat iskeleti

| # | Görev | Agent · model | Durum | Kanıt |
|---|---|---|---|---|
| 1.1 | Sözleşmeler (veri, motor kuralları, arka uçlar, HTTP) | ana oturum | ✅ | `core/src/cadai_core/contracts.py`, `core/API.md`, 16 test |
| 1.2 | Hat motoru ve proje deposu | developer · Sonnet | ✅ | 89 test; 2 bağımsız bozma denemesi yakalandı |
| 1.3 | Daemon (HTTP + SSE) | developer · Sonnet | ✅ | 258 test; gerçek daemon elle sürüldü (401/403, 11 istasyon, kilit dosyası) |
| 1.4 | MCP katmanı (`project`, `line`) | developer · Sonnet | ✅ | 95 test; uyarı kabulü tool'larda yok (3 testle sabit) |
| 1.5 | Arayüz tasarımı | designer · Sonnet | ✅ | `app/design/`, 44 kontrast çifti geçti |
| 1.6 | Arayüz kabuğu | developer · Sonnet | ✅ | 104 birim + 14 uçtan uca; gerçek daemon'la 3/3; `app/evidence/` |
| 1.7 | Sözleşme eklemeleri: uyarı kabulü, düzeltmenin hedef istasyonu, girdilere erişim | ana oturum + developer · Sonnet | ✅ | 301 test; kabul edilemez kontrolün reddi gerçek daemon'da denendi |
| 1.8 | Bütünleştirme: Claude (MCP) sürer, arayüz canlı izler; 9 senaryo | developer · Sonnet | ✅ | 13 uçtan uca test (gerçek daemon + gerçek MCP + Electron); 5 kusur bulundu ve düzeltildi |
| 1.9 | İnceleme: güvenlik ve hat mantığı | code-reviewer · Sonnet | ✅ | 11 bulgu (2'si doğrulanmış sandbox kaçışı); düzeltmeler 1.9-A ve 1.9-B'de |
| 1.9-A | İnceleme düzeltmeleri: sandbox (kısayol izleme, FIFO, zayıf kip, disk kotası, okuma yüzeyi) | developer · Sonnet | ✅ | 177 test; incelemenin 2 kaçışı yeniden denendi ve kapalı; ana oturumun 5 kısayol varyantı da engellendi |
| 1.9-B | Sözleşme v3 (Claude'dan iş bekleme) + çekirdek bulguları (7 madde) | developer · Sonnet | ✅ | çekirdek 945 test; uygulama tam doğrulaması + 13 üçlü senaryo (ana oturum koşturdu) |
| 1.9-C | Arayüz: "Claude bekleniyor" durumu + arayüz inceleme notları | developer · Sonnet | ✅ | 242 birim testi (ana oturum koşturdu); 20 + 13 uçtan uca (agent beyanı; bütünleştirmede yeniden koşturulacak); 3 kusur düzeltildi |
| 1.10 | Faz 1 kapanışı | ana oturum | ✅ | çıkış koşulu sağlandı; commit kullanıcı onayını bekliyor |

**Çıkış koşulu:** sahte istasyonlarla bir çalıştırma 11 istasyondan geçer; bilerek bozulan kapıda hat durur; Claude hattı MCP ile sürer; arayüz canlı izler.

## Faz 2 — Metinden doğrulanmış modele

| # | Görev | Agent · model | Durum |
|---|---|---|---|
| 2.0 | Zor kıyaslama kademesi (12 parça) ve keskin hakem | developer · Sonnet | ✅ | 608 test (ana oturum yeniden koşturdu); eski hakemin kaçırdığı 42 ince bozma yakalanıyor |
| 2.1 | Korumalı kod çalıştırma + build123d arka ucu | developer · Sonnet | ✅ | 105+ test; ana oturumun kaçış denemesi 5/5 engellendi; Linux/Windows'ta zayıf kip (Faz 5) |
| 2.2 | Sayısal doğrulama motoru (özet ↔ model; bozma matrisi) | developer · Sonnet | ✅ | 187 test + 2 belgelenmiş kör nokta; ana oturumun 4 modelli denemesi (1 doğru geçti, 3 yanlış doğru kontrolde kaldı); 0,016 sn |
| 2.3 | Render: kontak sayfası ve kesit | 2.1 içinde | ✅ | ana oturumun bulduğu gürültü hatası düzeltildi; 31 render testi; görseller gözle doğrulandı |
| 2.4-X | Gerçek istasyonlar 1–3: kabul, analiz (özet, sorular, onay), yol seçimi | developer · Sonnet | ✅ | 118 test (ana oturum koşturdu) |
| 2.4-Y | Gerçek istasyonlar 4–11: üretim, sayısal, görsel, teslim; kayıt; daemon bağlantısı | developer · Sonnet | ✅ | çekirdek 1196 test (agent beyanı) |
| 2.4-D | İlk gerçek uçtan uca deneme (ana oturum, Claude rolünde, gerçek MCP) | ana oturum | ✅ | L braket: bilerek hatalı model sayısal doğrulamada yakalandı (4,00 mm sapma), düzeltildi, teslim edildi; STL bağımsız ölçüldü (16545,64 / 16545,53 mm³, su geçirmez) |
| 2.4-Z | Denemede bulunan 6 kusur (bağlı konumlar, kesilen soru, ek uyumu, sayaç, yanlış iç boşluk maddesi, kılavuz) | developer · Sonnet | ✅ | çekirdek 1238 test (ana oturum koşturdu) |
| 2.5 | MCP: `guide`, `view`, `artifacts` eylemleri (tool sayısı 2 kalır) | 2.4-Y içinde | ✅ | denemede kullanıldı; tanımlar 2933 / 3000 karakter |
| 2.6 | Skill'ler: tarif analizi, modelleme, doğrulama; skill'li/skill'siz ölçüm | product-manager · Sonnet | 🔒 2.5 |
| 2.7 | Arayüz: tasarım özeti, teslim paneli, gerçek model görünümü, ölçü etiketleri, koyu ızgara | developer · Sonnet | ✅ | 365 birim + 28 + 15 uçtan uca (agent beyanı; değerlendirme bitince ana oturum koşturacak); ekranlar gerçek veriyle gözle doğrulandı |
| 2.7-C | Arayüz cilası: istasyon süreleri, sayısal olmayan değerde birim, eski veride ek uyumu | — | ⏳ |
| 2.8 | Hat değerlendirmesi tur 1: 30 parça gerçek hattan, bağımsız hakemle | developer ×3 · Sonnet | ✅ | 26/30 tamamlandı; 25/26 hakemden geçti; 1 sessiz hata (teslim dosyası temizlenmemiş); 4 görsel yanlış alarm. `bench/line_eval/results/SUMMARY.md` (ana oturum tüm STL'leri yeniden yargıladı) |
| 2.8-F1 | Düzeltme: özetin ifade gücü, giriş yüzü, fazladan delik kuralı, onay kartı, kılavuzlar | developer · Sonnet | ✅ | çekirdek 1799 test (ana oturum koşturdu); tur 2'de 7 yanlış alarmlı parça temiz geçti |
| 2.8-F2 | Düzeltme: teslim dosyası temizliği; görsel kapı; MCP yanıt kısaltma | developer · Sonnet | ✅ kısmen | sessiz hata kapandı (tur 2'de doğrulandı); ama "görünmüyor" akışı gerçek hatta çöktü → 2.8-F3 |
| 2.8-R | Değerlendirme tur 2: 12 parça | developer · Sonnet | ✅ | 9/12 tamamlandı, 9/9 hakemden geçti, sessiz hata 0; 1 çökme + 2 yanlış alarm bulundu (ana oturum STL'leri yeniden yargıladı) |
| 2.8-F3 | Düzeltme: "görünmüyor" çökmesi ve kurtarılabilirlik, görünüm seçimi, denetim listesi, eğik delik girişi, basamaklı delik | developer · Sonnet | ✅ | çekirdek 1850 test (ana oturum koşturdu); tur 3'te doğrulandı |
| 2.8-R3 | Değerlendirme tur 3: 8 parça | developer · Sonnet | ✅ | 8/8 tamamlandı, 8/8 hakemden geçti, sessiz hata 0; "görünmüyor" akışı çökmeden çalıştı (ana oturum STL'leri yeniden yargıladı) |
| 2.8-F4 | Düzeltme: iç yüzeydeki delik ağzı, dikdörtgen yuva, onay kartı, görsel listede eşleşmeyen özellikler, kılavuzlar, istemci adı | developer · Sonnet | ✅ | çekirdek 2023 test (ana oturum koşturdu) |
| 2.7-E | Arayüz: başlangıç rehberi | developer · Sonnet | ✅ | kararsız klavye testi düzeltildi (odak yarışı; 15 koşu) |
| 2.7-F | Uygulama içi yapay zekâ paneli: tek tıkla başlat, otomatik bağlan, gömülü terminal | developer · Sonnet | ✅ | 596 birim testi (ana oturum koşturdu); 58 + 16 uçtan uca (agent beyanı); gerçek `claude` ile tek doğrulama: cadai bağlandı, bayraklar kabul edildi (0,44 USD). Güvenlik incelemesi bekliyor |
| 2.7-B | Arayüz: yapay zekâ bağlantıları ekranı (7 istemci + genel), nötr dil | developer · Sonnet | ✅ | 427 birim testi (ana oturum koşturdu); 32 + 15 uçtan uca (agent beyanı); ekran gözle doğrulandı. Cursor doğrulanamadı |
| 2.7-D | Çekirdek: `/v1/clients` yanıtına istemci adı | — | ⏳ |
| 2.9 | Faz 2 kapanışı | ana oturum | ✅ | üç tur değerlendirme: son durumda sessiz hata 0; çıkış koşulu sağlandı. Bağımsız inceleme Faz 3 ile birlikte yapılacak |
| 2.A | Tasarım özeti sözleşmesi (`brief.py`): kaynak ve onay takibi, makinece denetlenebilir beklentiler | ana oturum | ✅ |

## Faz 3 — Basılabilirlik ve dilimleme

| # | Görev | Durum |
|---|---|---|
| 3.1 | Yönetimli slicer (üretim kodu): indirme, duman testi, geri dönüş, bilinen-kötü sürümler | developer · Sonnet | ✅ | 127 test (ana oturum koşturdu); 2.4.2 negatif testi atlanmadan geçiyor; Windows/Linux denenmedi |
| 3.2 | Profil kütüphanesi (14.818 profil), dilimleme, G-code doğrulaması (`SlicerBackend`) | 3.1 ile birlikte | ✅ | ana oturum denemesi: L braket Prusa MK4S için dilimlendi (41,9 dk, 15,35 g, 170 katman), uyuşmazlık yok, yasak ayar reddedildi |
| 3.3 | Basılabilirlik analizi kütüphanesi | developer · Sonnet | ✅ | 70 test + ana oturumun 4 parçalı denemesi (ince duvar ve tablaya sığmama yakalandı) |
| 3.4 | Baskı yönü seçimi | 3.3 ile birlikte | ✅ | T parçada destek 12,1 cm³ → 0 önerisi |
| 3.5 | Baskı kurulumu, basılabilirlik ve dilimleme istasyonları, G-code doğrulaması, uyumlu profil listesi, MCP ve daemon bağlantısı | developer · Sonnet | ✅ | çekirdek 2242 test (ana oturum koşturdu); ana oturum denemesi: L braket tariften G-code'a (43 dk, 13,3 g, 170 katman) |
| 3.6 | Geri besleme istasyonu ve teslimin G-code ile genişletilmesi | 3.5 ile birlikte | ✅ | agent beyanı: T parçada destek %38 → 0 (1595 sn → 728 sn) |
| 3.5-F | Düzeltme: tabla tipi/sıcaklık; karar sorularının yalnızca uygulamadan yanıtlanması | developer · Sonnet | ✅ | ana oturum denemesi: aynı kurulumda tabla 45 °C → 85/90 °C (G-code'dan okundu); kartta sıcaklıklar ve seçim gerekçesi. Agent'ın tam paket raporu bekleniyor |
| 3.5-G | Yapay zekânın kullanıcı girdilerini görebilmesi | developer · Sonnet | ✅ | ana oturum denemesi: metin okundu; fotoğraf 1536×1024 → 1092×728 (≈1014 token), EXIF yok |
| 2.7-G | Düzeltme (kullanıcının gerçek oturumundan): sıra yapay zekâya gelince kendiliğinden uyandırma; dürüst durum; yalın kip | developer · Sonnet | ✅ | 18 gerçek-daemon senaryosu (ana oturum koşturdu); gerçek Claude Code ile boşta algılama ve satır gönderme doğrulandı; bağlam 96 bin → 46 bin token/çağrı |
| 3.5-H | Çekirdek: kurulum aşamalarının ayrı bildirilmesi; "önceki sürüme dön" uç noktası; üç döngüsel içe aktarma | — | ⏳ |
| 3.0 | Baskı sözleşmeleri (`printing.py`: kurulum, kalibrasyon, bulgu, yön, öneri, raporlar) | ana oturum | ✅ |
| 3.7 | Arayüz: dilimleyicinin kendiliğinden kurulması, yazıcı ve malzeme seçimi, basılabilirlik ve dilim raporları, geri besleme, G-code'lu teslim | developer · Sonnet | ✅ | 657 birim testi (ana oturum koşturdu); 73 + 17 uçtan uca (agent beyanı; biri gerçek OrcaSlicer ile); gerçek veri ekranları gözle doğrulandı. Katman önizlemesi ve kalibrasyon ekranı ertelendi |
| 3.8 | Kalibrasyon baskıları (kullanıcıyla) | ⏳ |
| 3.9 | Skill'ler ve faz kapanışı | ⏳ |

## Faz 4 — Fotoğraf ve referanslar

Görevler `docs/roadmap.md` Faz 4'te. 4.4 (uzak işçi) kullanıcının NVIDIA sunucusunun bağlantı bilgisini bekliyor.

## Faz 5 — Üç platform ve yayın

| # | Görev | Agent · model | Durum | Kanıt |
|---|---|---|---|---|
| 5.0 | Depo: kişisel yollar ve üçüncü taraf örnek dosyalar ayıklandı, README, ilk commit, GitHub'a gönderim | ana oturum | ✅ | https://github.com/haliltoma/photo-or-text-to-cad (public, `main`) |
| 5.1 | Paketleme ve yayın hattı: gömülü çekirdek, macOS/Windows/Linux paketleri, `release.yml`, ön sürüm | devops · Sonnet | 🔄 | dal `release-pipeline` |
| 5.2 | Çekirdeğin Linux/Windows uyumluluğu: Linux sandbox (bubblewrap), Windows sınırlı kip + açık kullanıcı seçimi, platform hataları, `ci.yml` | developer · Sonnet | 🔄 | dal `cross-platform` |

Diğer görevler `docs/roadmap.md` Faz 5'te.

| # | Görev | Agent · model | Durum | Kanıt |
|---|---|---|---|---|
| 5.1 | Yayın dosyaları: çekirdek PyInstaller paketi, electron-builder (macOS arm64+x64, Windows x64, Linux x64), `release.yml`, duman testleri, ön sürüm | developer · Claude | 🔄 | macOS arm64 paketi bu makinede üretildi ve uçtan uca duman testinden geçti (gömülü çekirdek, gerçek hat, STL ölçüsü, kapanınca süreç kalmaz); `release.yml` 4 platformda koştu, sonuçlar yayın notlarında; `packaging/README.md`; çekirdekte bekleyen tek değişiklik: dondurulmuş sandbox okuma kökü (ana oturum/çekirdek agent'ı) |

## Açık konular

| Konu | Sahibi | Not |
|---|---|---|
| NVIDIA sunucu bağlantısı | kullanıcı | Faz 4.4'te gerekecek |
| Commit | ana oturum | Kullanıcı onayı bekliyor; onaylanırsa her faz kapanışında bir commit |
| Windows ve Linux doğrulaması | — | Yalnızca CI'da derlendi ve duman testinden geçti (5.1); gerçek makinede denenmedi; sandbox yalnızca macOS'ta |
| Kıyaslama referansları build123d ile üretildi | — | build123d koluna küçük avantaj olasılığı |

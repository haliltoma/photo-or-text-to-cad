# cadai-maker — Yol Haritası ve Agent Görev Dağılımı

**Tarih:** 2026-12-01 · PRD: `docs/prd.md` (0.2)

## Çalışma kuralları

**Adım adım ilerleme.** Her faz kendi çıkış koşuluyla biter. Çıkış koşulu sağlanmadan sonraki faza geçilmez; her faz sonunda kullanıcıya kısa durum raporu verilir.

**Model kademeleri (token tasarrufu)**

| Kademe | Model | Ne için |
|---|---|---|
| Küçük | Haiku | Dosya arama, kurulum doğrulama, test koşturma, biçimlendirme, basit betikler |
| Orta | Sonnet | Uygulama geliştirme, test yazımı, araştırma, arayüz bileşenleri |
| Büyük | Ana oturum | Mimari kararlar, arayüz sözleşmeleri, kalite kapısı mantığı, kritik inceleme |

**Agent'lara iş verme kuralları**

1. Her görev tek ve dar: bir modül, bir sözleşme, bir çıkış koşulu.
2. Görev tanımı ilgili PRD bölümünü ve rapor dosyasını gösterir; içerik yeniden yazılmaz.
3. Agent ayrıntıyı dosyaya yazar, en fazla 300 kelimelik özet döner.
4. Arayüz sözleşmeleri (ör. `GeometryBackend`) önce ana oturumda yazılır; agent'lar sözleşmeye göre paralel çalışır.
5. Kod önce testle gelir; her modül için kabul testi görev tanımında yazılıdır.
6. Bağımsız görevler paralel, bağımlı olanlar sırayla verilir.
7. Kod incelemesi yazandan farklı bir agent'a verilir.
8. Bir agent'ın "çalışıyor" beyanı kanıt sayılmaz; ana oturum testi kendisi koşturur.

**Kullanılacak skill'ler:** `brainstorming` (tasarım kararları), superpowers `writing-plans`, `test-driven-development`, `systematic-debugging` (kurulum onayı bekliyor), `frontend-design`, `ui-ux-pro-max`, `react-three-fiber`, `threejs-*`, `dfam-check`, `gcode`, `property-based-testing`, `code-review`.

**Kullanılacak MCP'ler:** SolidCraft (ikinci geometri arka ucu ve çapraz doğrulama), creality-slicer (K2 Pro'da karşılaştırma dilimi; ürün bağımlılığı değil).

---

## Faz 0 — Kanıt denemeleri

Amaç: belirsiz kararları kod yazmadan önce sayıyla kapatmak.

| # | Görev | Agent | Model | Geçme ölçütü |
|---|---|---|---|---|
| 0.1 | Depo kurulumu: git, klasör yapısı, uv ve pnpm çalışma alanı, sürüm sabitleme | devops | Küçük | `uv sync` ve `pnpm install` temiz makinede çalışır |
| 0.2 | Kıyaslama seti: 15–20 parça, her biri için beklenen hacim, sınır kutusu, delik konumu | product-manager | Orta | Set ve doğrulama sözleşmesi dosyada; 3 zorluk düzeyi |
| 0.3 | Çekirdek kıyası: build123d, OpenSCAD ve SolidCraft aynı sette | developer ×3 (paralel) | Orta | Her çekirdek için başarı oranı, deneme sayısı, token harcaması tablosu |
| 0.4 | Paketleme denemesi: build123d'li çekirdek PyInstaller ile; ilk açılışın 25–35 sn sürmesinin nedeni | developer | Orta | Paket çalışır; neden bulundu ya da ölçülüp belgelendi |
| 0.5 | Electron + daemon denemesi: pencere, daemon'u başlatma, SSE ile durum, GLB gösterme | developer | Orta | Küp pencerede döner; daemon kapanınca arayüz bunu gösterir |
| 0.6 | Yönetimli slicer denemesi: son OrcaSlicer'ı indir, sha256 doğrula, duman testi, geri dönüş | developer | Orta | Duman testi 2.4.2'deki profil kalıtım hatasını yakalar |
| 0.7 | Mac'te görüntüden-3D denemesi: 16 GB M4'te bir MLX modeli, 3 görsel | developer | Orta | Süre, tepe bellek ve çıktı kalitesi ölçüldü |
| 0.8 | Token ölçümü: kontak sayfası ile ayrı görseller; kısa ile ayrıntılı yanıt | qa-tester | Küçük | Gerçek `usage` sayıları tabloda |
| 0.9 | Faz kararı: K5 (çekirdek) ve K9 (görüntüden-3D kademesi) kesinleştirilir, PRD güncellenir | ana oturum | Büyük | PRD 0.3 |

Paralel: 0.2 → 0.3; 0.4, 0.5, 0.6, 0.7 birbirinden bağımsız.

## Faz 1 — Hat iskeleti

Amaç: boş ama uçtan uca çalışan fabrika hattı.

| # | Görev | Agent | Model | Geçme ölçütü |
|---|---|---|---|---|
| 1.1 | Sözleşmeler: istasyon, kalite kapısı, kontrol sonucu, proje deposu, üç arka uç arayüzü | ana oturum | Büyük | Tipli sözleşmeler ve örnekleri dosyada |
| 1.2 | Hat motoru: durum makinesi, kapıda durma, sınırlı yeniden deneme, kısmi yeniden çalıştırma | developer | Orta | Özellik tabanlı testler: kalan iş asla ilerlemez; kanıt korunur |
| 1.3 | Proje deposu ve daemon (HTTP + SSE, token, Origin denetimi) | developer | Orta | Başsız çalışır; yetkisiz istek reddedilir |
| 1.4 | MCP katmanı: `project`, `line` tool'ları; Claude Desktop için stdio köprüsü | developer | Orta | Claude Code hattı başlatıp durumunu okur |
| 1.5 | Arayüz tasarımı: hat paneli, 3D görünüm, girdi, rapor, ayarlar | designer | Orta | Tasarım dili ve ekran taslakları onaylandı |
| 1.6 | Arayüz kabuğu: hat paneli ve 3D görünüm (GLB) | developer | Orta | 11 istasyon canlı güncellenir; kalan istasyonda neden görünür |
| 1.7 | İnceleme: güvenlik (yerel port, korumalı çalıştırma) ve hat mantığı | code-reviewer | Orta | Engelleyici bulgu yok |

Çıkış: sahte istasyonlarla bir küp 11 istasyondan geçer; bilerek bozulan kapıda hat durur.

## Faz 2 — Metinden doğrulanmış modele

| # | Görev | Agent | Model | Geçme ölçütü |
|---|---|---|---|---|
| 2.1 | Korumalı kod çalıştırma (ağsız, süre ve bellek sınırlı alt süreç) ve `cad_run` | developer | Orta | Ağ erişimi ve sınır aşımı testleri engellenir |
| 2.2 | Sayısal kontrol motoru: hacim, sınır kutusu, delik konumu; geçti / kaldı / kontrol edilmedi | developer | Orta | Kıyaslama setinde yanlış "geçti" yok |
| 2.3 | Render: çok görünümlü kontak sayfası, kesit; `inspect` | developer | Orta | Görsel boyutu bütçe içinde |
| 2.4 | Analiz istasyonu: tasarım özeti şeması, soru akışı | developer + product-manager | Orta | Eksik ölçüde hat "kullanıcı bekleniyor"da durur |
| 2.5 | Skill'ler: `cadai-spec-intake`, `cadai-model-part`, `cadai-render-verify` | product-manager | Orta | Skill'li skor skill'siz skordan düşük değil |
| 2.6 | Kıyaslama koşusu ve hata analizi | qa-tester | Küçük (koşu), Orta (analiz) | Faz 0 taban çizgisinin üstü |
| 2.7 | Arayüz: girdi paneli, tasarım özeti, doğrulama raporu, ölçü etiketleri | developer | Orta | Kullanıcı soruları arayüzden yanıtlayabilir |

Çıkış: metinle tarif edilen parça doğrulanmış STL ve STEP olarak çıkar.

## Faz 3 — Basılabilirlik ve dilimleme

| # | Görev | Agent | Model | Geçme ölçütü |
|---|---|---|---|---|
| 3.1 | Yönetimli slicer: indirme, doğrulama, duman testi, geri dönüş, sürüm ekranı | developer | Orta | Bozuk sürüm etkinleşmez |
| 3.2 | Profil kütüphanesi: yazıcı, filament, proses arama; kalıtımın çözülmesi; `profiles` | developer | Orta | Farklı üreticiden 3 profil doğru çözülür |
| 3.3 | Basılabilirlik denetimi: eşikler profilden; ihlal konumları; `printability` | developer | Orta | Bilinen kusurlu test parçalarında her ihlal bulunur |
| 3.4 | Yön önerisi | developer | Orta | Test setinde destek hacmi elle seçilen yönden kötü değil |
| 3.5 | Dilimleme ve G-code doğrulaması; `slice` | developer | Orta | G-code'daki ayarlar profille birebir |
| 3.6 | Geri besleme kuralları: dilim sonucundan tasarım/ayar önerisi (sınırlı eylem kümesi) | product-manager + developer | Orta | Her öneri ölçülmüş bir teşhise bağlı |
| 3.7 | Arayüz: profil seçimi, sarkma haritası, katman önizlemesi, dilim raporu | developer | Orta | — |
| 3.8 | Kalibrasyon baskıları (köprü, boşluk, sarkma) — kullanıcıyla | qa-tester | Küçük | Eşikler kullanıcı profiline kaydedildi |
| 3.9 | Skill'ler: `cadai-printability`, `cadai-slice-handoff` | product-manager | Orta | Ölçümle doğrulandı |

Çıkış: 5 parça, önerilen ayarlarla sorunsuz basıldı; 3 farklı yazıcı profilinde dilim doğrulandı.

## Faz 4 — Fotoğraf ve referanslar

| # | Görev | Agent | Model | Geçme ölçütü |
|---|---|---|---|---|
| 4.1 | Girdi analizi: fotoğraf ve eskizden nesne türü, parçalar, simetri, görünür ölçü ipuçları; arka plan kaldırma | developer | Orta | Ölçüm setinde yol seçimi doğru |
| 4.2 | Parametrik yeniden kurma: fotoğraftan taslak, kullanıcı ölçüleri, render–fotoğraf maske karşılaştırması | developer | Orta | Basit–orta parçalarda örtüşme eşiği tutar |
| 4.3 | `ImageTo3DProvider` ve yerel taslak arka ucu (Faz 0.7 sonucuna göre) | developer | Orta | Mac'te çevrimdışı çalışır |
| 4.4 | Uzak işçi: aynı iş protokolüyle NVIDIA'lı makinede açık model | developer + devops | Orta | Kullanıcı kararına bağlı (PRD 13) |
| 4.5 | Çok fotoğraftan fotogrametri arka ucu | developer | Orta | Referans ölçüyle ölçeklenir |
| 4.6 | Mesh hazırlık hattı: kademeli onarım, ölçek, taban düzleme; `mesh_prepare` | developer | Orta | Gerçek AI mesh'lerinde hacim sapması sınırda |
| 4.7 | 10–20 görsellik ölçüm seti ve sonuç raporu | qa-tester | Orta | Her yol için ölçülmüş başarı ve süre |
| 4.8 | Skill: `cadai-image-to-3d`; analiz kurallarının `cadai-spec-intake`'e eklenmesi | product-manager | Orta | Ölçümle doğrulandı |

Çıkış: fotoğraftan başlayan iş, ölçü onayıyla basılabilir STL'e ulaşır.

## Faz 5 — Üç platform ve cilalama

| # | Görev | Agent | Model | Geçme ölçütü |
|---|---|---|---|---|
| 5.1 | Windows x64 ve Linux x64 paketleri; GitHub Actions derleme matrisi | devops | Orta | Üç platformda kurulum ve kıyaslama aynı sonuç |
| 5.2 | Linux'ta slicer'ın ekransız çalışması; platform farkları | developer | Orta | Duman testi üç platformda geçer |
| 5.3 | Uygulama güncelleyici (imzasız, kişisel kullanım) | developer | Orta | Güncelleme başarısızsa eski sürüm kalır |
| 5.4 | Claude Code plugin'i: MCP + skill'ler tek paket; skill değerlendirmeleri | developer + qa-tester | Orta | Değerlendirmeler geçer |
| 5.5 | Uçtan uca senaryo testleri (PRD Bölüm 3'teki 6 senaryo) | qa-tester | Orta | Hepsi geçer |
| 5.6 | Erişilebilirlik ve arayüz incelemesi | designer | Orta | Engelleyici bulgu yok |
| 5.7 | Son inceleme | code-reviewer | Büyük | Engelleyici bulgu yok |

## Sonraya bırakılanlar

Çok renkli baskı, parça bölme ve birleştirme, reçine/SLS kuralları, yazıcıya gönderme, OrcaSlicer resmi MCP'sinin üçüncü arka uç olarak değerlendirilmesi, uygulama içi yapay zekâ sohbeti.

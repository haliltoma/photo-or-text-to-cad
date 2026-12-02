# cadai-maker — Ürün Gereksinim Dokümanı (PRD)

**Sürüm:** 0.3 · **Tarih:** 2026-12-02

Bu doküman sekiz araştırma raporuna dayanır (`docs/research/01` – `08`). Her kararın yanında dayandığı rapor yazılıdır. Raporlarda "doğrulanamadı" diye işaretlenen noktalar Bölüm 13'te toplanmıştır. Görev dağılımı ve fazlar `docs/roadmap.md` dosyasındadır.

**0.2'den 0.3'e değişenler (Faz 0 ölçümleri):** K5 ve K9 ölçümle kesinleşti; K18–K20 eklendi; canlı durum `docs/board.md`.

**0.1'den 0.2'ye değişenler:** ürün artık üç platformlu bir masaüstü uygulaması; hiçbir yazıcıya özel değil; ücretli görüntüden-3D servisleri yerine açık modeller; slicer uygulama tarafından yönetilir ve güncel tutulur; kişisel kullanım.

---

## 1. Özet

cadai-maker, Windows, macOS ve Linux'ta çalışan kişisel bir masaüstü uygulamasıdır. Metin, fotoğraf, eskiz veya mevcut bir dosyadan yola çıkar; girdiyi analiz eder, ölçülü bir CAD modeli üretir, modeli sayısal ve görsel olarak doğrular, basılabilir hale getirir ve seçilen yazıcı profiliyle dilimler.

Uygulama bir **fabrika hattı** gibi çalışır: aşamalar sırayla ilerler, her aşamanın sonunda bir kalite kapısı vardır. Kapıdan geçemeyen iş orada durur, düzeltilir, sonra devam eder.

Yapay zekâ (Claude) uygulamayı MCP üzerinden sürer; kullanıcı pencerede hattın ilerleyişini, modeli ve raporları izler. Uygulama kapalıyken de çekirdek başsız çalışabilir.

**Ayırt edici özellikler** (rakiplerde boş kalan alanlar, rapor 01):

1. Kalite kapılı hat: sessiz hata yok, her kontrol "geçti / kaldı / kontrol edilmedi".
2. Dilim sonucunu tasarıma geri beslemek (destek, süre, uyarılar → model değişikliği önerisi).
3. Fotoğraf ya da eskizden ölçülü parametrik model.

## 2. Hedefler ve kapsam dışı

**Hedefler**

- Tek bir akışta fikirden üretilebilir STL'e (ve istenirse 3MF, STEP, G-code'a) ulaşmak.
- Her modelin ölçülerle doğrulanması; "çalıştı" demek yetmez, sayı tutmalı.
- Yazıcıdan bağımsızlık: herhangi bir FDM yazıcı profiliyle çalışır; çekirdekte yazıcıya özel kod yoktur.
- Ücretli servis zorunluluğu olmadan fotoğraftan model.
- Üç platformda aynı uygulama.
- Düşük token harcaması: dosyalar bağlama girmez, yanıtlar kısa, görsel isteğe bağlı.
- Yıllarca bakımı yapılabilir yapı: değiştirilebilir arka uçlar, fork yok, sürümler denetimli güncellenir.

**Kapsam dışı (ilk sürümler)**

- Yazıcıya gönderme ve baskı başlatma.
- Reçine ve SLS kuralları (araştırılmadı).
- Kendi görüntüden-3D modelimizi sıfırdan eğitmek (bkz. K8).
- Mesh'ten otomatik parametrik CAD (yalnızca basit parçalarda çalışıyor, rapor 02).
- Uygulama mağazası dağıtımı, imzalama ve çok kullanıcılı özellikler (kişisel kullanım).

## 3. Kullanıcı ve senaryolar

Tek kullanıcı, kişisel kullanım. Geliştirme makinesi: Mac mini M4, 16 GB. İlk test yazıcısı Creality K2 Pro; ürün ona bağlı değildir.

| Senaryo | Girdi | Hat |
|---|---|---|
| İşlevsel parça | "40×60 mm, 4 delikli L braket, M4" | Soru sor → parametrik model → doğrula → dilimle |
| Kırık parçanın yenisi | Fotoğraf + bir iki ölçü | Fotoğraf analiz, ölçüler kullanıcıdan → parametrik model → fotoğrafla karşılaştır |
| Eskizden parça | El çizimi veya teknik resim | Ölçüleri oku, belirsizleri sor → parametrik model |
| Figür, dekoratif obje | Tek veya çok fotoğraf | Açık görüntüden-3D modeli → onarım → ölçek → dilimle |
| Mevcut dosya | STL / 3MF / STEP | Basılabilirlik denetimi → yön ve ayar önerisi → dilimle |
| Düzeltme | "Deliği 1 mm büyüt" | Parametre değişikliği → hat ilgili aşamadan yeniden çalışır |

## 4. Temel kararlar

| # | Karar | Gerekçe | Rapor |
|---|---|---|---|
| K1 | Slicer fork edilmez; dışarıdan, değiştirilebilir arka uç olarak çağrılır | OrcaSlicer yılda yaklaşık 5500 commit alıyor; Snapmaker'ın fork'u 8137 commit geride. | 03 |
| K2 | Varsayılan slicer motoru OrcaSlicer CLI; uygulama onu kendisi indirir ve yönetir. `SlicerBackend` arayüzü başka motorlara açık kalır | En geniş profil ekosistemi; CLI macOS'ta başsız çalışıyor. | 03, 08 |
| K3 | "Her zaman güncel" = duman testinden geçen en yeni sürüm | 2.4.2 CLI'de profil kalıtımını sessizce yanlış çözdü (220 °C yerine 200 °C). Yeni sürüm indirilir, sha256 doğrulanır, duman testinden geçerse etkinleşir, geçemezse önceki sürümde kalınır. | 03, 08 |
| K4 | Yazıcıdan bağımsızlık: yazıcı, filament ve proses bilgisi yalnızca slicer profilinden gelir | Kullanıcı kararı. Basılabilirlik eşikleri de profilden okunur. | 01, 05 |
| K5 | Ana geometri çekirdeği build123d; SolidCraft isteğe bağlı ikinci arka uç | STEP ve gerçek fillet/shell yalnızca B-rep çekirdekte var. Bir kıyaslamada build123d ilk denemede 0,59, CadQuery 0,50. **Faz 0 sonucu:** 18 parçalık sette build123d, OpenSCAD ve SolidCraft'ın üçü de 18/18 geçti (ilk gönderimde 16, 18, 18; token yaklaşık 89, 78, 154 bin). Set ayırt etmedi; karar yeteneğe dayanıyor (STEP, hazır fillet/kabuk, uygulamaya gömülebilirlik). | 04, 01, `bench/results/` |
| K6 | Sayısal doğrulama önce, görsel sonra (en fazla 2 tur) | Aynı sorular koddan 0,838, render'dan 0,587 doğrulukla yanıtlanıyor. Ölçüm araçları skoru %36,1'den %59,6'ya çıkarıyor. | 04 |
| K7 | Modellemeden önce netleştirici sorular | Geçersizlik oranı %14,6'dan %2,3'e indi. | 04 |
| K8 | Görüntüden-3D için model eğitilmez; açık ağırlıklı modeller çalıştırılır | TripoSG yaklaşık 3 hafta 160 A100 ile eğitilmiş; ağırlıklar zaten açık. | 07 |
| K9 | Görüntüden-3D dört kademeli, tek arayüz arkasında: (a) yerel taslak (MLX, dokusuz geometri), (b) uzak işçi: kullanıcının NVIDIA'lı bilgisayarı veya saatlik kiralık GPU'da TRELLIS.2 / Hunyuan3D 2.1, (c) çok fotoğraftan fotogrametri, (d) mekanik parçada fotoğraftan parametrik yeniden kurma | 16 GB M4 yüksek kalite modelleri için yetersiz; benzer makinede (16 GB M2 Pro) taslak 21 dakika ölçülmüş. Kiralık 48 GB kart yaklaşık 0,69 USD/saat. | 07 |
| K10 | Mekanik parçada fotoğraf analiz edilir, ölçü kullanıcıdan gelir, render fotoğrafla (maske örtüşmesi) karşılaştırılır | Hiçbir yöntem gerçek ölçüyü fotoğraftan bilemiyor; fotoğraftan CAD'e olgun açık sistem yok. | 02, 07 |
| K11 | Onarım kademeli ve her adımda doğrulamalı | Tek adımlık araçlar denemede hacmi %22–32 bozdu. | 05 |
| K12 | Ayar önerisi sınırlı eylem kümesinden seçilir | İki 2026 çalışması: serbest ayar üretimi daha çok hata veriyor. | 05 |
| K13 | Masaüstü çatısı Electron (Vite, React, TypeScript) | Üç platformda aynı Chromium; Tauri Linux'ta WebGL için yedek öneriyor. Benzer uygulamalar (Zoo Design Studio) Electron kullanıyor. Python çekirdeği zaten yaklaşık 370 MB, Electron'un payı belirleyici değil. | 08 |
| K14 | Çekirdek Python; PyInstaller ile paketlenir, tek başsız daemon olarak çalışır | macOS'ta denendi: 373 MB klasör, ısınmış başlatma 1,34 sn. Arayüz HTTP + SSE ile, Claude Code HTTP ile, Claude Desktop stdio köprüsüyle aynı daemon'a bağlanır. | 08 |
| K15 | 3D görüntüleme: tessellation çekirdekte, arayüze GLB gider | Tarayıcıda CAD çekirdeği taşımaya gerek kalmaz; G-code önizlemesi de aynı yoldan. | 08 |
| K16 | Üretilen kod ağsız, durdurulabilir ayrı süreçte çalışır | Süreç içi izin listesi tek başına yetersiz. | 04 |
| K17 | Yapay zekâya açılan yüzey: 10'dan az tool, iş akışı başına | 890 tool'lu rakip ters örnek; tool sayısı en büyük bağlam maliyeti. | 01, 06 |
| K18 | Yerel fotoğraftan 3D yalnızca "yavaş taslak" ve yalnızca organik nesnede; mekanik parça fotoğrafı parametrik yola gider | Ölçüm (16 GB M4, Hunyuan3D-2.1 MLX): görsel başına yaklaşık 9 dk, 10,5 GB tepe bellek. Figür çok iyi; brakette delikler ve düzlemler düzensiz. Su geçirmezlik şansa bağlı. | `spikes/0.7-image-to-3d/REPORT.md` |
| K19 | Çekirdek kalıcı daemon olarak çalışır ve ağır kütüphaneleri önceden yükler | macOS, yeni yoldaki her ikiliyi ilk yüklenişte tarıyor: ilk çalıştırma 26 sn, sonrakiler 1,5 sn; paketleme yöntemi bunu değiştirmiyor. | `spikes/0.4-packaging/REPORT.md` |
| K20 | Bir kapıyı yalnızca insan, yalnızca "kabul edilebilir" kontrollerde, gerekçe yazarak geçebilir; yapay zekânın tool'larında bu işlem yoktur | Yapay zekâ kendi hatasını onaylayamaz; kabul kaydı kanıt olarak saklanır. | `core/src/cadai_core/line/api.py` R11 |

## 5. Mimari

```
   Claude Code / Claude Desktop                Kullanıcı
            │ MCP                                 │
            │                        ┌────────────▼─────────────┐
            │                        │ Electron arayüzü          │
            │                        │ hat paneli · 3D görünüm · │
            │                        │ raporlar · onay kapıları  │
            │                        └────────────┬─────────────┘
            │                                     │ HTTP + SSE (127.0.0.1, token)
   ┌────────▼─────────────────────────────────────▼────────┐
   │ cadai daemon (Python, başsız çalışabilir)             │
   │ hat motoru · proje deposu · kalite kapıları           │
   └───┬──────────────┬───────────────┬──────────────┬─────┘
 ┌─────▼───────┐ ┌────▼──────────┐ ┌──▼───────────┐ ┌▼────────────┐
 │Geometry     │ │ImageTo3D      │ │Doğrulama ve  │ │Slicer       │
 │Backend      │ │Provider       │ │basılabilirlik│ │Backend      │
 │ build123d   │ │ yerel taslak  │ │ trimesh      │ │ OrcaSlicer  │
 │ SolidCraft* │ │ uzak işçi     │ │ manifold3d   │ │ (yönetimli) │
 │             │ │ fotogrametri  │ │              │ │ diğerleri*  │
 └─────────────┘ └───────────────┘ └──────────────┘ └─────────────┘
                                             * isteğe bağlı
```

- **Durum yönetimi:** Tüm durum `project_id`, `run_id`, `model_id` ile taşınır; dosyalar proje klasöründe durur. Arayüz ve yapay zekâ aynı durumu görür.
- **Güvenlik:** Daemon yalnızca 127.0.0.1'i dinler, token ve Origin denetimi yapar.
- **Değiştirilebilir arayüzler:** `GeometryBackend` (rapor 04), `ImageTo3DProvider` (rapor 07, bölüm 7.1), `SlicerBackend` (rapor 03).

## 6. Fabrika hattı

Her aşama bir **istasyondur**: girdi alır, iş yapar, kalite kapısında denetlenir, kanıtıyla birlikte kaydedilir.

| # | İstasyon | İş | Kalite kapısı |
|---|---|---|---|
| 1 | Kabul | Girdileri al (metin, fotoğraf, eskiz, dosya), türünü belirle | Girdiler okunabilir |
| 2 | Analiz | Yapılandırılmış tasarım özeti çıkar; eksik ve belirsizleri sor | Kritik ölçüler ve işlev belli; kullanıcı özeti onayladı |
| 3 | Yol seçimi | Parametrik / görüntüden-3D / fotogrametri / mevcut dosya | Yol ve gerekçe kayıtlı |
| 4 | Üretim | Sayıları önceden hesapla, modeli kur | Kod hatasız çalıştı, katı cisim geçerli |
| 5 | Sayısal doğrulama | Hacim, sınır kutusu, delik konumları, özet ölçüler | Tüm kontroller "geçti" |
| 6 | Görsel doğrulama | Çok görünümlü render; fotoğraf varsa maske karşılaştırması | Görünüm tarife uyuyor (en fazla 2 tur) |
| 7 | Mesh hazırlığı | (Mesh yolunda) temizlik, kademeli onarım, ölçek, taban düzleme | Su geçirmez; hacim sapması sınırda |
| 8 | Basılabilirlik | Profil eşiklerine göre denetim, yön önerisi | Engelleyici ihlal yok ya da kullanıcı kabul etti |
| 9 | Dilimleme | Seçili profille dilimle; G-code'daki gerçek ayarları doğrula | Ayarlar profille tutarlı, rapor üretildi |
| 10 | Geri besleme | Destek, süre, uyarılardan tasarım ya da ayar önerisi | Kullanıcı kabul etti veya yineleme istedi |
| 11 | Teslim | STL / 3MF / STEP / G-code ve özet rapor | — |

**Hat kuralları**

- İstasyon durumu: bekliyor / çalışıyor / geçti / kaldı / kullanıcı bekleniyor / atlandı.
- Kapıdan kalan iş ilerlemez. Hata, nedeni ve önerilen düzeltmeyle gösterilir.
- Otomatik düzeltme denemesi sınırlıdır (varsayılan 2); sonra kullanıcıya sorulur.
- Düzeltme yalnızca etkilenen istasyondan itibaren yeniden çalıştırır; öncekilerin kanıtı korunur.
- Her kontrol üç durumdan biridir: **geçti / kaldı / kontrol edilmedi**. "Kontrol edilmedi" asla "geçti" gibi sunulmaz.
- Mesh yolunda kullanıcıdan en az bir boyut alınmadan teslim yapılmaz.

## 7. Arayüz

| Bölge | İçerik |
|---|---|
| Hat paneli | 11 istasyon, durumları, süreleri; kalan istasyonda neden ve düzeltme düğmesi |
| 3D görünüm | Model, kesit düzlemi, ölçü etiketleri, sarkma haritası, katman önizlemesi |
| Girdi paneli | Metin, fotoğraf ve dosya bırakma; tasarım özeti ve sorular |
| Rapor paneli | Doğrulama, basılabilirlik ve dilim raporları; kanıt görselleri |
| Ayarlar | Yazıcı/filament/proses profili, slicer sürümü, görüntüden-3D arka ucu |

Arayüz tasarımı `frontend-design` ve `ui-ux-pro-max` skill'leriyle yapılır; 3D görünüm için `threejs-*` skill'leri kullanılır.

## 8. Yapay zekâ yüzeyi

### MCP tool listesi (taslak, 10'dan az)

| Tool | İş | Varsayılan yanıt |
|---|---|---|
| `project` | Proje ve çalıştırma oluştur, aç, tasarım özetini oku/yaz | Kimlik + tek paragraf durum |
| `line` | Hattın durumu; istasyon çalıştır, yeniden dene, kapı sonucunu oku | İstasyon tablosu, yalnızca kalanların ayrıntısı |
| `cad_run` | Parametrik kodu korumalı süreçte çalıştır; ölçüm ve kontroller aynı çağrıda | Hacim, sınır kutusu, kontrol sonuçları |
| `inspect` | Ölçüm, topoloji, kesit, çok görünümlü render, fotoğraf karşılaştırması | İstenen tek şey |
| `mesh_generate` | Görüntüden-3D (başlat, durum, sonuç) | Görev kimliği, arka uç, bekleme süresi |
| `mesh_prepare` | Onarım, ölçek, taban düzleme; her adım doğrulamalı | Önce/sonra hacim ve parça sayısı |
| `printability` | Profil eşiklerine göre denetim, yön önerisi | Hüküm + yalnızca ihlaller (yaklaşık 200 token) |
| `profiles` | Yazıcı, filament, proses profillerini ara ve oku | Eşleşen adlar |
| `slice` | Dilimle, gerçek ayarları doğrula, raporla | Süre, filament, destek, uyarılar |

Tool listesi oturum boyunca sabittir. Dosyalar yol ve kimlikle taşınır.

### Skill seti

| Skill | Ne zaman |
|---|---|
| `cadai-pipeline` | Hattı uçtan uca yürütme, kapı kuralları |
| `cadai-spec-intake` | Girdi analizi, tasarım özeti, soru sırası, ölçü uydurmama |
| `cadai-model-part` | Parametrik modelleme kuralları ve bilinen tuzaklar |
| `cadai-render-verify` | Sayısal ve görsel doğrulama, fotoğraf karşılaştırması |
| `cadai-image-to-3d` | Arka uç seçimi, mesh hazırlık hattı |
| `cadai-printability` | Denetim listesi, malzeme farkları, yön |
| `cadai-slice-handoff` | Profil seçimi, sınırlı ayar kümesi, geri besleme |

Her skill kıyaslama setinde skill'li ve skill'siz ölçülür; skoru düşüren içerik çıkarılır (bir rakipte skill skoru %64'ten %60'a düşürmüş, rapor 01).

## 9. Token bütçesi ilkeleri

1. İkili dosya bağlama girmez; yol, boyut ve hash döner.
2. Varsayılan yanıt kısa; ayrıntı parametreyle istenir.
3. Analiz çekirdekte yapılır, modele yalnızca sonuç döner.
4. Görsel isteğe bağlıdır; çok görünüm tek görselde verilir (dört ayrı görsel en fazla 6.272 token, tek sayfa 1.568 token; ölçülecek).
5. Görsel doğrulama en fazla 2 tur.
6. Hat durumu yalnızca değişen ve kalan istasyonları döner.
7. Uzun işler başlat → durum → sonuç deseniyle.
8. Tool listesi sabit kalır ki önbellek bozulmasın.
9. Kullanıcı ilerlemeyi arayüzden izler; yapay zekânın durumu uzun uzun anlatması gerekmez.
10. Her istasyonun token harcaması Faz 0'da ölçülür ve bütçe sayıya bağlanır.

## 10. Basılabilirlik kuralları (ilk küme)

Kaynaklı eşikler (rapor 05); nozül ve hat genişliğine bağlı olanlar seçili profilden okunur.

| Kural | Eşik |
|---|---|
| Sarkma | Dikeyden 45° üstü destek ister |
| Duvar | En az 0,8 mm ve hat genişliğinin katı |
| Delik ve detay | En az 2 mm |
| Boşluk | 0,3 mm (hareketli) – 0,5 mm (geçmeli) |
| Katman yüksekliği | Nozül çapının %80'inden küçük |
| Basılı diş | M5'ten küçük olmasın |
| Insert çevresi | En az 2 mm duvar |
| Tabla | Profildeki baskı hacmine sığmalı |

Köprü, devrilme ve çarpılma için evrensel eşik yok (köprüde kaynaklar 5–20 mm). Bu değerler yazıcı ve malzeme başına kalibrasyon baskısıyla belirlenir ve kullanıcı profiline kaydedilir.

**Araç yığını:** trimesh + manifold3d (ölçüm), PyMeshLab (onarım, ayrı süreçte). Kesin süre, filament ve destek slicer'dan alınır.

## 11. Yol haritası

Ayrıntılı görevler, sorumlu agent'lar ve model kademeleri: `docs/roadmap.md`.

| Faz | Sonuç |
|---|---|
| 0 — Kanıt denemeleri | Çekirdek seçimi sayıyla kesin; paketleme, slicer ve Mac'te görüntüden-3D denendi |
| 1 — Hat iskeleti | Daemon, hat motoru ve arayüz kabuğu; bir küp 11 istasyondan geçiyor |
| 2 — Metinden doğrulanmış modele | Parametrik üretim, sayısal ve görsel doğrulama |
| 3 — Basılabilirlik ve dilimleme | Yönetimli slicer, profil bağımsız denetim, geri besleme |
| 4 — Fotoğraf ve referanslar | Analiz, parametrik yeniden kurma, görüntüden-3D kademeleri, mesh hattı |
| 5 — Üç platform ve cilalama | Windows ve Linux paketleri, skill ölçümleri, güncelleme |

## 12. Başarı ölçütleri

Hedefler öneridir; Faz 0 ölçümlerinden sonra sayıya bağlanır.

| Ölçüt | Hedef |
|---|---|
| Kıyaslama setinde ölçüleri tutan model oranı | Faz 0 taban çizgisinden sonra konur |
| Sessiz hata (yanlış model "geçti" raporlandı) | 0 |
| Dilimlenen G-code'da profil dışı ayar | 0 |
| Farklı üreticiden en az 3 yazıcı profiliyle uçtan uca çalışma | Geçer |
| Üç platformda aynı kıyaslama setinin sonucu | Aynı |
| Basit parçada fikirden dilimlenmiş dosyaya token | Faz 0'da ölçülür, sonra bütçe konur |
| Yeni slicer sürümü | Duman testini geçmeden etkinleşmez |

## 13. Riskler ve açık sorular

| Risk / belirsizlik | Önlem |
|---|---|
| build123d, OpenSCAD ve CadQuery'yi aynı koşulda kıyaslayan hakemli çalışma yok; bazı ölçümlerde OpenSCAD daha az hata veriyor | Faz 0 kıyaslaması; arka uç arayüzü değişimi ucuz tutar |
| build123d hâlâ 0.x | Sürüm sabitleme, her modelin STEP arşivi |
| Yerel fotoğraftan 3D yavaş (yaklaşık 9 dk) ve tek tohumla ölçüldü; çıktılar dilimlenip basılmadı | Faz 4 ölçüm seti; yüksek kalite için uzak işçi |
| Açık modeller ile Meshy/Tripo arasında bağımsız kalite kıyası yok | Kendi 10–20 görsellik ölçüm setimiz |
| Fotoğraftan CAD'e olgun açık sistem yok | Ölçü kullanıcıdan; maske karşılaştırmalı doğrulama; beklenti basit–orta parçalar |
| PyInstaller yalnızca macOS'ta denendi; ilk açılış 26 sn (macOS taraması; kurulum ve güncelleme başına bir kez) | Kalıcı daemon ve ön yükleme; Faz 5'te Windows ve Linux |
| OCP tekerlekleri Windows arm64 için yok | Windows'ta yalnızca x64 hedeflenir |
| OrcaSlicer CLI'nin macOS eksikleri (`result.json` yalnızca Linux'ta; tabla tipi verilmezse "Cool Plate") | Raporu G-code'dan çıkarırız; tabla tipi her zaman açık verilir |
| OrcaSlicer'ın Linux'ta ekransız çalışması doğrulanmadı | Faz 5 denemesi |
| macOS'ta imzasız otomatik güncelleme çalışmıyor | Kişisel kullanımda özel, basit güncelleyici |
| Onarım kıyası tek yapay örneğe dayanıyor | Faz 4 ölçüm seti |
| Köprü, devrilme, çarpılma için evrensel eşik yok | Kalibrasyon baskıları |
| Hunyuan3D lisansı AB, Birleşik Krallık ve Güney Kore'yi dışlıyor | Varsayılan TRELLIS.2 (MIT) |
| Skill'ler başarıyı düşürebilir | Skill'li ve skill'siz ölçüm zorunlu |

**Kullanıcıdan beklenen kararlar**

1. NVIDIA sunucusunun bağlantı bilgisi ve kartın belleği (Faz 4.4'te gerekecek).
2. Faz kapanışlarında commit atılıp atılmayacağı.

## 14. Kaynaklar

| Rapor | Konu |
|---|---|
| `docs/research/01-rakipler-github.md` | 21 rakip deponun kaynak kodu incelemesi |
| `docs/research/02-fotograftan-3d.md` | Ticari görüntüden-3D sağlayıcıları |
| `docs/research/03-slicer-karari.md` | Fork ile dış katman kıyası, OrcaSlicer CLI denemeleri |
| `docs/research/04-kod-cad-llm.md` | Kod-CAD çekirdekleri ve LLM ile üretim |
| `docs/research/05-basilabilirlik.md` | FDM kuralları, analiz ve onarım araçları |
| `docs/research/06-mcp-skill-tasarimi.md` | Token verimli MCP ve skill tasarımı |
| `docs/research/07-yerel-fotograftan-3d.md` | Açık modellerle, ücretli servis olmadan fotoğraftan 3D |
| `docs/research/08-masaustu-ve-slicer.md` | Masaüstü çatısı, paketleme, yönetimli slicer |

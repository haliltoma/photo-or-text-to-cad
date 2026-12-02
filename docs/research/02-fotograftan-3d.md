# 02 — Fotoğraftan / metinden 3D mesh üretimi (PRD araştırması)

Araştırma tarihi: 2026-12-01. Fiyat, sürüm ve parametre bilgileri bu tarihte açılan sayfalardan alınmıştır; hızlı değişir.

İşaretler: **[Doğrulandı]** = resmi doküman/depo sayfası bu araştırmada açılıp okundu. **[İkincil]** = yalnızca üçüncü taraf kaynak. **[Doğrulanamadı]** = kaynak bulunamadı ya da sayfa açılamadı. **[Çıkarım]** = kaynaklardan benim türettiğim sonuç.

---

## 1. Kısa cevap

- Organik/dekoratif nesneler için image-to-3D bugün API üzerinden pratik: Meshy ve Tripo ikisi de "görev oluştur → sorgula → indir" akışı, STL/3MF çıktısı, resmi MCP sunucusu ve baskıya dönük yardımcılar sunuyor. Baskı odaklı uç noktaları (ücretsiz basılabilirlik analizi, onarım, yeniden boyutlandırma, çok renkli 3MF) en eksiksiz belgelenen sağlayıcı Meshy.
- Hiçbir sağlayıcı fotoğraftan gerçek ölçüyü ölçmez; `auto_size` yalnızca tahmindir. Ölçek, kullanıcıdan alınan en az bir boyutla yerelde uygulanmalıdır.
- Mekanik/işlevsel parçalar için image-to-3D uygun değildir (boyutsal doğruluk yok). Bu girdilerde fotoğraf yalnızca referans olmalı, parça kullanıcı ölçüleriyle parametrik kod-CAD olarak yeniden modellenmelidir. Mesh'ten otomatik parametrik CAD (STEP) henüz yalnızca basit parçalarda işe yarıyor.
- Sağlayıcıdan bağımsız, yerelde çalışan zorunlu bir "onarım → ölçek → taban → doğrulama" hattı şart; sağlayıcının onarımına güvenmek adapter tasarımını kilitler.

---

## 2. Ticari API'ler

### 2.1 Meshy

| Konu | Bulgu | Kaynak |
|---|---|---|
| Akış | `POST /openapi/v1/image-to-3d` → `{ "result": "<task id>" }`; `GET /openapi/v1/image-to-3d/:id` ile sorgu; SSE akışı `/stream`; webhook sayfası da var. Durumlar: `PENDING`, `IN_PROGRESS`, `SUCCEEDED`, `FAILED`, `CANCELED`. Taban URL `https://api.meshy.ai`, Bearer anahtar. [Doğrulandı] | https://docs.meshy.ai/en/api/image-to-3d |
| Girdi | Tek foto: `image_url` (açık URL veya base64 data URI; JPG/PNG/WebP, en çok 20 MB). Çok açılı: `POST /openapi/v1/multi-image-to-3d`, 1–4 görsel, ilk görsel ön görünüm. Metin: `POST /openapi/v2/text-to-3d`, iki aşama (`preview` → `refine`), prompt en çok 800 karakter. [Doğrulandı] | https://docs.meshy.ai/en/api/multi-image-to-3d , https://docs.meshy.ai/api/text-to-3d.md |
| Modeller | `ai_model`: `latest` (= Meshy 7.1), `meshy-7.1`, `meshy-6`, `meshy-6-lite`; `meshy-7` kullanımdan kalkıyor ("retires on December 31, 2026"). `model_type: smart-topology` için `meshy-t2`, `meshy-t2.5`. `geometry_resolution`: `standard`/`2k`/`4k`. [Doğrulandı] | https://docs.meshy.ai/en/api/image-to-3d |
| Çıktı | `target_formats`: `glb`, `obj`, `fbx`, `stl`, `usdz`, `3mf`. Belirtilmezse 3MF hariç hepsi üretilir; 3MF açıkça istenmeli. [Doğrulandı] | aynı |
| Geometri-yalnız | `should_texture: false` ile yalnızca mesh (20 kredi; dokulu 30). Baskı için doku gereksiz. [Doğrulandı] | https://docs.meshy.ai/en/api/pricing |
| Kredi | Image-to-3D mesh: 20 (7.1/6), 5 (6-lite, t2, t2.5); 2K dokulu 30/15; 2k–4k geometri ek +5. Remesh 5, Convert 1, Resize 1. Baskı: Analyze Printability ücretsiz, Repair 10, Multi-Color Print 10, Auto Split 10, Relief 20. Başarısız görevde kredi iade edilir. [Doğrulandı] | https://docs.meshy.ai/en/api/pricing |
| Kredi birim fiyatı (USD) | Doküman sayfasında yok. [Doğrulanamadı] | — |
| Plan | API ve MCP Pro plan ve üstünde. Fiyat sayfası bu araştırmada TRY ve "Black Friday" indirimiyle göründü (Pro: yıllık faturalamada ₺440/ay, 1.000 kredi/ay); kalıcı liste fiyatı olarak alınmamalı. [Doğrulandı, ama geçici] | https://www.meshy.ai/pricing |
| Lisans | Ücretsiz plan: çıktının sahibi Meshy, CC BY 4.0 ile sunuluyor (atıf şartı). Ücretli plan: müşteri çıktının sahibi ("to the extent possible under applicable law") ve gizli tutabilir. Kurumsal olmayan müşterilerin girdi/çıktıları eğitimde kullanılabilir; support@meshy.ai üzerinden opt-out. [Doğrulandı] | https://www.meshy.ai/terms-of-use |
| Saklama | API çıktıları en çok 3 gün saklanır (Enterprise hariç); imzalı indirme URL'leri `expires_at` anında ölür. Hemen indirip yerelde saklamak gerekir. [Doğrulandı] | https://docs.meshy.ai/api/asset-retention.md |
| Hız sınırı | Pro: 20 istek/sn, 10 eşzamanlı görev. [Doğrulandı — llms.txt özeti] | https://docs.meshy.ai/llms.txt |
| Üretim süresi | Resmi dokümanda süre bulunamadı. [Doğrulanamadı] | — |
| MCP / SDK | Resmi MCP: `@meshy-ai/meshy-mcp-server` (npm, MIT, depo README'sinde v0.6.10'a kadar değişiklik, 29 araç); barındırılan sunucu `https://mcp.meshy.ai/mcp`. Ayrıca Meshy CLI ve `meshy-3d-agent` skill paketi. [Doğrulandı] | https://docs.meshy.ai/en/api/ai , https://github.com/meshy-dev/meshy-mcp-server |

**Baskıya dönük uç noktalar (Meshy)** [Doğrulandı]

- `POST /openapi/v1/print/analyze` — ücretsiz. Meshy dışı dosyaları da kabul eder (`model_url`: GLB/glTF/OBJ/FBX/STL, 400 MB'a kadar). Metrikler: `is_watertight`, `volume` (m³), `non_manifold_edges`, `degenerate_faces`, `holes`. İsteğe bağlı duvar kalınlığı denetimi: `printer_type` `fdm` (en az 1,0 mm), `sla` (0,8 mm), `full_color` (2,0 mm) ve `intended_print_height_mm` / `intended_print_longest_side_mm` (1–1000). Yüzeyin %5'inden fazlası inceyse `error`. Kaynak: https://docs.meshy.ai/api/analyze-printability.md
- `POST /openapi/v1/print/repair` — 10 kredi. Non-manifold kenar, dejenere yüz, delik onarır; ince duvarları yalnızca yüzeyin %5'inden fazlası inceyse kalınlaştırır. **Dokular silinir.** Ölçek korunur. Kaynak: https://docs.meshy.ai/api/repair-printability.md
- `POST /openapi/v1/resize` — 1 kredi. `resize_height` veya `resize_longest_side` (birim **metre**; 100 mm = `0.1`) ya da `auto_size` (yapay zekâ ile tahmini gerçek yükseklik). `origin_at: bottom|center`. Hangi eksenin "yükseklik" sayıldığı belgelenmemiş. Kaynak: https://docs.meshy.ai/api/resize.md
- Üretim isteğinde `auto_size` (varsayılan `false`) ve `origin_at` var; baskıya özel başka parametre yok. Kaynak: https://docs.meshy.ai/en/api/image-to-3d
- Dokümanda "taban düzleme" veya "içi oyma (hollow)" parametresi görmedim. [Doğrulanamadı — yok sayın]

Not: Bir arama özeti `meshy_analyze_printability` aracının yalnızca elle kontrol listesi döndürdüğünü söylüyordu; güncel resmi sayfa otomatik metrik döndürdüğünü yazıyor. Güncel resmi sayfayı esas aldım; eski bilgi büyük olasılıkla tarihi geçmiş.

### 2.2 Tripo

Tripo'nun iki ayrı geliştirici portalı var: uluslararası `developers.tripo3d.ai` (USD, `openapi.tripo3d.ai`) ve Çin `developers.tripo3d.com` (CNY, `openapi.tripo3d.com`). CLI'da `--region ov|cn`. Eski `platform.tripo3d.ai/docs/*` adresleri yeni portala yönleniyor; eski v2 uç noktalarının durumu [Doğrulanamadı].

| Konu | Bulgu | Kaynak |
|---|---|---|
| Akış | `POST https://openapi.tripo3d.ai/v3/generation/image-to-model` → `data.task_id`; `GET /v3/tasks/{task_id}`; durumlar `queued`, `running`, `success`, `failed`, `cancelled` (eski yanıtlarda `banned`/`expired`). Webhook da var. [Doğrulandı] | https://developers.tripo3d.ai/en/docs/task-query |
| Girdi | Tek foto (`file_token` yükleme, açık URL ya da önceki görev kimliği; PNG/JPEG/WebP, 20 MB; base64'ten söz edilmiyor), çok açılı (`/v3/generation/multiview-to-model`), metin (`/v3/generation/text-to-model`). [Doğrulandı — .com portalından okundu] | https://developers.tripo3d.com/en/docs/generation-image-to-model/standard |
| Modeller | H3.1 = `v3.1-20260211` (varsayılan); `v3.0-20250812` hâlâ var; `v2.5-20250123` emekli. P2 = `P2-20260801` (yerel quad, oyun odaklı, 48–50.000 yüz). [Doğrulandı] | https://developers.tripo3d.com/en/models/v3-1 , https://developers.tripo3d.com/en/models/p2 |
| Parametreler | `face_limit` (1,5M'ye kadar; `geometry_quality=detailed` ile 2M), `texture`, `pbr`, `quad`, `smart_low_poly`, `generate_parts`, `model_seed`, `auto_size` ("gerçek dünya ölçüsüne, metre"), `export_orientation`. [Doğrulandı] | aynı |
| Çıktı | Üretim çıktısı GLB (`output.model_url`). STL/3MF için ayrı dönüştürme görevi: `POST /v3/models/convert`, `format`: GLTF, FBX, USDZ, OBJ, STL, 3MF. [Doğrulandı] | https://developers.tripo3d.ai/en/docs/models-convert |
| Baskıya dönük | Convert parametreleri: `scale_factor`, **`flatten_bottom`** + `flatten_bottom_threshold` (0,01), `pivot_to_center_bottom`, `face_limit`. CLI'da `tripo make "..." --for print` ön ayarı: "watertight output, STL, flat bottom". [Doğrulandı] Su geçirmezliğin API tarafında hangi parametreyle garanti edildiği belgelenmemiş. [Doğrulanamadı] | https://developers.tripo3d.ai/en/docs/models-convert , https://developers.tripo3d.ai/en/docs/cli |
| Fiyat (USD, uluslararası) | Image-to-3D: dokusuz $0,20, standart dokulu $0,30; Text-to-3D $0,10/$0,20; HD geometri +$0,20; format dönüştürme $0,05 (temel) / $0,10 (gelişmiş). Ön yükleme $1'dan başlar. [Doğrulandı] Tek baskı modeli (dokusuz + STL dönüştürme) ≈ $0,25–0,30. [Çıkarım] | https://developers.tripo3d.ai/en/pricing |
| Hız | H3.1: dokusuz ~40 sn, dokulu ~120 sn. H serisi 10 paralel görev. [Doğrulandı] | https://developers.tripo3d.com/en/models/v3-1 |
| Saklama | Çıktılar 7 tam gün saklanır (`files_expire_at`). [Doğrulandı] | https://developers.tripo3d.ai/en/docs/task-query |
| Lisans | Ücretli kullanıcı çıktı üzerinde tüm haklara sahip; ticari kullanım serbest; ücretli kullanıcıların girdi/çıktıları eğitimde kullanılmaz (5.2.2). Ücretsiz kullanıcıda haklar Tripo'da (5.2.1). Münhasırlık garantisi yok; çıktılarla rakip model/servis kurmak yasak (3.2). [Doğrulandı] | https://developers.tripo3d.ai/en/terms |
| MCP / SDK | Resmi: `tripo-cli` (npm, Node 20+), yerel MCP `npx -y tripo-cli mcp`, uzak MCP `https://developers.tripo3d.com/mcp`; "26 tools" deniyor ama liste sayfada yok. Depo ve lisans belirtilmemiş. [Doğrulandı / kısmen] | https://developers.tripo3d.com/en/mcp |

### 2.3 Rodin (Hyper3D / Deemos)

- Akış: `POST https://api.hyper3d.com/api/v2/rodin` (multipart) → `uuid` + `jobs.subscription_key`; durum `POST /api/v2/status`; indirme `POST /api/v2/download` (`task_uuid`). [Doğrulandı] https://docs.hyper3d.ai/en/get-started/quick-start
- Girdi: 1–5 görsel ve/veya prompt. Katmanlar: `Gen-2.5-Extreme-Low` … `Gen-2.5-Extreme-High`; `tier` verilmezse Gen-1/1.5 `Regular`'a düşer. [Doğrulandı] https://docs.hyper3d.ai/en/api-specification/rodin-gen2-5
- Kredi: Gen-2.5 katmanları 0,5 kredi; Extreme-High 1,0; `texture_mode=extreme-high` +2,0. Doğrudan kredi $1,5/kredi. Yani en ucuz üretim ≈ $0,75. [Doğrulandı; dolar karşılığı çıkarım] https://hyper3d.ai/pricing?lang=en
- **API erişimi Business plan ($120/ay) ve üstü gerektirir.** [Doğrulandı] aynı sayfa
- `geometry_file_format` değerlerinin tam listesi (STL var mı?), üretim süresi ve resmi MCP: [Doğrulanamadı]. Gen-2 sayfası 404 döndü.
- Değerlendirme [Çıkarım]: hobi/tek kullanıcı için giriş maliyeti yüksek; varsayılan değil, isteğe bağlı adapter.

### 2.4 Hunyuan3D bulut (Tencent HY 3D Global)

- Akış: `SubmitHunyuanTo3DProJob` (alan adı `hunyuan.intl.tencentcloudapi.com`, sürüm 2023-09-01) → `JobId` (24 saat geçerli); sorgu `QueryHunyuanTo3DJob` ailesi, durumlar `WAIT`/`RUN`/`FAIL`/`DONE`, sonuç `ResultFile3Ds`. Tencent Cloud imzalı istek (TC3) gerektirir; diğerlerinden farklı kimlik doğrulama. [Doğrulandı] https://www.tencentcloud.com/document/api/1284/75540 , https://www.tencentcloud.com/document/product/1284/75301
- Girdi: `Prompt` **veya** görsel (`ImageBase64`/`ImageUrl`), `MultiViewImages` (sol, sağ, arka; 3.1'de üst, alt, sol-ön, sağ-ön). `Model`: `3.0` (varsayılan) / `3.1`. `GenerateType`: `Normal`, `LowPoly`, `Geometry` (dokusuz, yalnızca GLB), `Sketch`. `FaceCount` 3.000–1.500.000. [Doğrulandı]
- Çıktı: Pro uç noktasında `ResultFormat` sayfada yok; STL'in Rapid/Express uç noktasında listelendiği yalnızca arama özetinden biliniyor. [Doğrulanamadı] Ayrı "Convert 3D Format" işlemi 5 kredi. [Doğrulandı]
- Fiyat (belge güncellemesi 2026-05-08): ön ödemeli paket 1.000 kredi $15; sonradan ödemeli $0,02/kredi; 200 ücretsiz kredi (1 yıl). Pro: Normal 25, LowPoly 30, Geometry 15, Sketch 25; MultiView +10, PBR +10, FaceCount +10. Express: 15. Varsayılan eşzamanlılık Pro 3, Express 1. Başarısız görev ücretlendirilmez. [Doğrulandı] https://www.tencentcloud.com/document/product/1284/75281
- Lisans/çıktı sahipliği şartları: [Doğrulanamadı]. Resmi MCP: [Doğrulanamadı].

### 2.5 Sloyd

- REST `api.sloyd.ai/api`, başlıklar `x-client-id` / `x-client-secret`; uç noktalar text-to-3D, image-to-3D, multi-image (4 görünüme kadar); `GET /jobs/{jobId}` ile sorgu. Çıktı: GLB, FBX, OBJ, USD*, BLEND, PLY, **STL, 3MF**. 500.000 yüze kadar. [Doğrulandı] https://www.sloyd.ai/api
- Fiyat: $1 = 75 kredi, en az $12 (900 kredi). Image-to-3D geometri 10 kredi (≈ $0,13), doku +10, çoklu görsel +10, multicolor print 5. [Doğrulandı] https://www.sloyd.ai/api/pricing
- Lisans şartları, hız, MCP: [Doğrulanamadı].

### 2.6 CSM (Common Sense Machines) ve Luma

- CSM, Ocak 2026'da Google tarafından satın alındı (hukuk bürosu duyurusu 2026-01-27). Cube API'nin geleceği açıklanmamış; `www.csm.ai` bu araştırmada DNS hatası verdi. **Yeni entegrasyon için önerilmez.** [İkincil + gözlem] https://www.gunder.com/en/news-insights/client-news/gunderson-dettmer-represents-common-sense-machines-in-acquisition-by-google
- Luma Genie (text-to-3D): tek bir üçüncü taraf inceleme 1 Ocak 2026'da kapatıldığını yazıyor; resmi doğrulama bulamadım. [İkincil / Doğrulanamadı] https://fast.io/resources/luma-ai-review-2026/

### 2.7 Aracı platformlar

fal.ai, Replicate vb. açık modelleri (TRELLIS, Hunyuan3D) ve Tripo/Meshy'yi tek API altında sunuyor. Fiyat sayfalarını bu araştırmada açamadım (404). [Doğrulanamadı] Mimari açıdan "açık kaynak modeli Mac'te çalıştırmadan kullanma" yolu olarak ayrı bir adapter adayı. [Çıkarım]

---

## 3. Açık kaynak modeller

| Model | Lisans | Donanım (resmi) | Apple Silicon | Not | Kaynak |
|---|---|---|---|---|---|
| **TRELLIS.2-4B** (Microsoft, 2025-12-16) | MIT (nvdiffrast/nvdiffrec bağımlılıkları ayrı lisanslı) | NVIDIA ≥ 24 GB; yalnızca Linux'ta test edilmiş | Topluluk portu `trellis-mac` (PyTorch MPS): 24 GB+ birleşik bellek önerilir, tepe ~18 GB, M4 Pro'da üretim+bake 3 dk 20 sn (soğuk başlangıç 5 dk 13 sn); **delik doldurma kapalı, "Output meshes may have small holes"**; RMBG-2.0 CC BY-NC (ticari değil), DINOv3 kapılı | 512³–1536³, PBR GLB | https://github.com/microsoft/TRELLIS.2 , https://github.com/shivampkumar/trellis-mac |
| **Hunyuan3D 2.1** (Tencent, 2025-06-13) | Tencent Hunyuan 3D 2.1 Community License: **AB, Birleşik Krallık ve Güney Kore'de geçerli değil**; çıktılar bölge dışında kullanılamaz/dağıtılamaz; çıktılarla başka model eğitilemez; 1M MAU üstü ayrı lisans | Şekil 10 GB, doku 21 GB, toplam 29 GB VRAM; README "Macos, Windows, Linux" diyor | Topluluk portu `hunyuan3d-2.1-mac`: yalnızca M4 Pro 24 GB'de doğrulanmış; şekil 5,7 dk, PBR doku 8,5 dk, ~30 GB disk | En güncel **açık ağırlıklı** Tencent şekil modeli. Bulut 3.0/3.1 için açık ağırlık bulamadım | https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1 , https://raw.githubusercontent.com/Tencent-Hunyuan/Hunyuan3D-2.1/main/LICENSE , https://raw.githubusercontent.com/VladimirTalyzin/hunyuan3d-2.1-mac/main/README.md |
| **TripoSG** (VAST, 2025-03) | MIT | CUDA, ≥ 8 GB VRAM | README'de MPS yok [Doğrulanamadı] | Yalnızca geometri (GLB), doku yok | https://github.com/VAST-AI-Research/TripoSG |
| **SF3D** (Stability) | Stability lisansı (LICENSE.md; gelir eşiği bu araştırmada okunmadı) [Doğrulanamadı] | ~6 GB VRAM | **Resmi, deneysel MPS desteği**: `PYTORCH_ENABLE_MPS_FALLBACK=1`; 32 GB altı bellekte CPU önerilir | Hızlı, düşük detay; `--remesh_option` | https://github.com/Stability-AI/stable-fast-3d |
| **SAM 3D Objects** (Meta, 2025-11-19) | SAM License (özel; ticari kullanım ikincil kaynaklara göre serbest) [İkincil] | README'de belirtilmemiş | Topluluk MLX paketleri var [İkincil] | Örnek kod Gaussian splat (`splat.ply`) kaydediyor; doğal sahne fotoğraflarına dayanıklı; baskı için mesh'e çevirme ek iş | https://github.com/facebookresearch/sam-3d-objects |
| **Pixal3D** (Tencent ARC, 2026-05) | MIT [İkincil] | — | — | Piksel hizalı, TRELLIS.2 tabanlı sürüm | https://app.cinevva.com/guides/ai-3d-model-generation-timeline-2026 |
| **Hi3D v1.0** (2026-10-23) | Hi3D Open License Agreement 1.0 (OSI onaylı değil) [İkincil] | — | Topluluk MLX portu [İkincil] | Görselden üretici değil: referans görsel + kaba mesh → 1536³'e kadar geometri iyileştirme; dokusuz. Satıcının "%90 dilimleme başarısı" iddiası bağımsız doğrulanmamış | aynı zaman çizelgesi; https://technode.global/prnasia/hi3d-v1-0-goes-open-source-the-first-production-validated-open-source-ai-3d-model/ |
| TripoSR, InstantMesh | TripoSR MIT [İkincil]; InstantMesh bu araştırmada açılmadı [Doğrulanamadı] | — | — | 2024 kuşağı; kalite olarak geride [Çıkarım] | — |
| Hunyuan3D-Buffalo 1.0 (2026-08) | Ağırlık yayını doğrulanmamış [İkincil] | — | — | — | zaman çizelgesi |

Sonuç [Çıkarım]: Mac'te yerel çalıştırma 24 GB+ bellekli makinede mümkün ama topluluk portlarına bağlı, dakikalar sürüyor, delikli mesh riski ve yardımcı model lisans tuzakları var. v1'de yerel model "isteğe bağlı/çevrimdışı yedek" olmalı. Hunyuan3D açık ağırlıkları kullanıcının bulunduğu ülkeye göre lisans dışı kalabilir; kullanıcının konumu kontrol edilmeli.

---

## 4. Baskıya uygunluk sorunları

### 4.1 Tipik kusurlar

- Non-manifold kenar, ters normal, mikro delik, yüzen poligon, sıfır kalınlıklı kabuk, basılamayacak kadar ince duvar: 2026 tarihli birkaç uygulayıcı yazısında tutarlı biçimde raporlanıyor (ör. bir Tripo STL'inde 24, başka modelde 86 non-manifold kenar). Kaynakların çoğu blog/satıcı bağlantılı; kontrollü bağımsız test bulamadım. [İkincil] https://askthenozzle.com/blog/3d-printing-ai-assistant-what-each-type-actually-does-and-where-it-fails/ , https://3dbite.com/ai-tools-3d-model-generation-printing-2026/
- Meshy 6 çıktılarının su geçirmez olup olmadığı konusunda kaynaklar çelişiyor (biri "watertight", diğeri "dilimleyiciyi çökerten mikro delikler"). Her çıktı yerelde doğrulanmalı. [İkincil]
- Meshy'nin kendi analiz eşikleri sorunun gerçek olduğunun dolaylı kanıtı: > 8 delik veya > 50 non-manifold kenar "error". [Doğrulandı] https://docs.meshy.ai/api/analyze-printability.md
- Düz taban: Tripo'da `flatten_bottom` var; Meshy'de eşdeğeri belgelenmemiş. Yerelde düzlem kesimi gerekir. [Doğrulandı / Çıkarım]
- İç yüzeyler, içi oyma: sağlayıcı dokümanlarında parametre görmedim; FDM'de dolgu oranı dilimleyicide ayarlandığı için içi dolu (solid) mesh yeterli. [Çıkarım]
- Girdi kaynaklı hata: zemin görünen fotoğraf, nesnenin altında disk üretebilir (Hunyuan3D Mac portu notu). Arka plan temizliği ön işlem olmalı. [Doğrulandı] https://raw.githubusercontent.com/VladimirTalyzin/hunyuan3d-2.1-mac/main/README.md

### 4.2 Ölçek

- Tek fotoğraftan mutlak ölçü bilinemez. Meshy ve Tripo `auto_size` ile "tahmini gerçek dünya boyutu" verir; Meshy bunu açıkça yapay zekâ görüşüyle tahmin olarak tanımlar. [Doğrulandı]
- Birimler tutarsız: Meshy Resize metre, `volume` m³; STL birimsizdir ve Meshy STL'in en uzun kenarını mm kabul eder. Adapter birimi açıkça taşımalı. [Doğrulandı]
- Önerilen strateji [Çıkarım]:
  1. Kullanıcıdan zorunlu tek boyut: "en uzun kenar / yükseklik kaç mm?"
  2. İsteğe bağlı referans nesne (cetvel, madeni para, A4) → görselden oran; yalnızca öneri değeri üretir, kullanıcı onaylar.
  3. `auto_size` yalnızca varsayılan öneri olarak.
  4. Ölçek her zaman yerelde, tekdüze (uniform) uygulanır; sonuç K2 Pro tabla hacmine (300 × 300 × 300 mm) karşı denetlenir. https://www.creality.com/products/k2-series

### 4.3 Mekanik parçalar

- Üretici modeller şekli "tahmin eder", ölçmez; sıkı toleranslı parçalar için uygun değildir. Sektör özeti de aynı sonuca varıyor: mühendislik toleransı ve mekanik geçmeler parametrik CAD gerektirir. [İkincil, tutarlı] https://stimalo.com/blog/print-ai-generated-3d-models-meshy-tripo/ , https://www.3daistudio.com/state-of-ai-3d-generation-2026
- Delik çapı, vida dişi, düzlemsellik, diklik gibi özellikler mesh'te garanti edilemez; tekdüze ölçek tek boyutu tutturur, diğerlerini tutturmaz. [Çıkarım]

---

## 5. Mesh → CAD

| Yol | Olgunluk | Kanıt |
|---|---|---|
| Mesh'i doğrudan STEP'e sarmak (her üçgen bir yüz) | Çalışır ama düzenlenemez; parametrik değil | [Çıkarım — genel CAD bilgisi] |
| Öğrenilmiş mesh/nokta bulutu → CAD kodu (CAD-Recode, cadrille, CADReasoner, StepCAD, CADFit) | Araştırma düzeyi. Temiz veri setlerinde geçersiz çıktı < %1; daha zor/gerçek veride %8–21 başarısızlık, alanlar arası IoU ~%60; CAD-Recode yalnızca sketch-extrude destekliyor; tarama kusurlarında belirgin düşüş | [İkincil — arXiv ön baskıları, arama özetinden; sayılar makaleler arası karşılaştırılamaz] https://arxiv.org/pdf/2412.14042 , https://arxiv.org/html/2505.22914v1 , https://arxiv.org/html/2603.29847v2 |
| Ticari mesh → parametrik (Backflip AI: web uygulaması + Fusion eklentisi, STEP dışa aktarım) | Erken ticari. Orta karmaşıklıkta 3 eksen frezelenmiş/tornalanmış parçalarda iyi; Engineering.com testinde küçük bir çentiği kaçırdı; tarama kalitesine duyarlı | [İkincil] https://www.engineering.com/backflips-back-is-the-mesh-to-cad-ai-real-this-time/ , https://www.autodesk.com/products/fusion-360/blog/backflip-add-in-autodesk-fusion/ |
| Görseli referans alıp LLM ile kod-CAD yeniden modelleme (CadQuery/OpenSCAD) | cadai-maker için en uygulanabilir. Ancak LLM'ler boyut uydurabiliyor; görsel geri bildirim milimetre hatasını yakalamıyor. Ölçüler kullanıcıdan gelmeli | [İkincil — arXiv] https://arxiv.org/html/2603.26512 , https://arxiv.org/html/2606.11152v2 |

Sonuç [Çıkarım]: v1'de "AI mesh → otomatik parametrik CAD" vaat edilmemeli. Mekanik akış: fotoğraf(lar) + kullanıcı ölçüleri → LLM parametrik model yazar → render ile fotoğraf karşılaştırması → kullanıcı onayı. AI mesh en fazla görsel referans/kaplama olarak kullanılabilir.

---

## 6. Karar çerçevesi

| Girdi | Yol | Gerekçe |
|---|---|---|
| Organik figür, heykel, oyuncak, dekor (foto) | Image-to-3D (geometri-yalnız) → zorunlu hat | Boyutsal doğruluk gerekmez; tek kullanıcı boyutu yeter |
| Aynı nesnenin 2–4 açısı var | Multi-image (Meshy 1–4, Tripo multiview, Sloyd 4) | Arka yüz uydurulmaz |
| Metinle tarif edilen dekoratif nesne | Text-to-3D (Meshy preview → gerekirse refine) | — |
| Mekanik parça fotoğrafı (braket, kapak, adaptör, dişli) | Parametrik kod-CAD; foto referans, ölçüler kullanıcıdan | Bölüm 4.3 ve 5 |
| Eskiz / teknik çizim, ölçülü | Parametrik kod-CAD | Ölçüler zaten var |
| Eskiz, serbest/organik | Önce görsele çevir, sonra image-to-3D (Hunyuan `Sketch` modu veya image-to-image) | [Çıkarım] |
| Karma (organik gövde + işlevsel arayüz, ör. figürlü telefon standı) | Image-to-3D mesh + CAD'de modellenen arayüz, mesh boolean ile birleştirme | [Çıkarım]; boolean için manifold mesh şart |
| Alçak kabartma, tablo, madalyon | Meshy Relief (20 kredi) | https://docs.meshy.ai/en/api/pricing |

Yönlendirme kuralı [Çıkarım]: sınıflandırmayı LLM yapar ama belirsizse kullanıcıya tek soru sorar: "Bu parça bir yere takılacak/oturacak mı?" Evet ise CAD yolu.

---

## 7. Sağlayıcı karşılaştırma tablosu (2026-12-01)

| | Meshy | Tripo | Rodin | Hunyuan3D bulut | Sloyd |
|---|---|---|---|---|---|
| Tek foto / çoklu / metin | Evet / 1–4 / Evet | Evet / Evet / Evet | 1–5 görsel / Evet | Evet / Evet / Evet | Evet / 4 / Evet |
| Yerel STL / 3MF | Evet / Evet (istenirse) | Ayrı convert görevi: Evet / Evet | Doğrulanamadı | Doğrulanamadı (convert var) | Evet / Evet |
| Geometri-yalnız birim maliyet | 20 kredi (USD karşılığı doğrulanamadı) | $0,20 (+$0,05–0,10 convert) | ≈ $0,75 + $120/ay plan | 15 kredi ≈ $0,23–0,30 | 10 kredi ≈ $0,13 |
| Hız (resmi) | Belirtilmemiş | ~40 sn dokusuz | Belirtilmemiş | Belirtilmemiş | Belirtilmemiş |
| Basılabilirlik analizi | Evet, ücretsiz, harici dosya da | Belgelenmemiş | — | — | — |
| Onarım | Evet (10 kredi) | CLI "print" ön ayarı; API ayrıntısı belirsiz | — | — | — |
| Taban düzleme | Belgelenmemiş | `flatten_bottom` | — | — | — |
| Ölçek | Resize (metre), `auto_size` | `scale_factor`, `auto_size` | — | — | — |
| Çok renkli 3MF | Evet (10 kredi) | 3MF "tek renk" | — | — | 5 kredi |
| Saklama | 3 gün | 7 gün | Politika sayfası var, okunmadı | JobId 24 saat | Doğrulanamadı |
| Ücretli çıktı sahipliği | Müşteri | Müşteri | "any use" (plan sayfası) | Doğrulanamadı | Doğrulanamadı |
| Eğitimde kullanım | Varsayılan evet, opt-out | Ücretlide hayır | Doğrulanamadı | Doğrulanamadı | Doğrulanamadı |
| Resmi MCP | Evet (npm + barındırılan) | Evet (CLI + uzak) | Doğrulanamadı | Doğrulanamadı | Sayfada yok |
| API giriş koşulu | Pro plan + kredi | $1'dan ön yükleme | Business plan | Tencent Cloud hesabı, TC3 imza | $12 ön ödeme |

---

## 8. Öneriler

**Varsayılan: Meshy** (`ai_model: "latest"`, `should_texture: false`, `target_formats: ["glb","stl"]`, çok renkli istenirse 3MF). Gerekçe: en eksiksiz belgelenmiş API, yerel STL/3MF, ücretsiz ve harici dosya kabul eden basılabilirlik analizi (yerel doğrulamaya ikinci görüş), çok renkli 3MF (K2 Pro + CFS için değerli), kullanıcı zaten tercih ediyor. Dikkat: `meshy-7` 2026-12-31'de emekli oluyor; model kimliği yapılandırmadan gelmeli, sabit yazılmamalı. Gizlilik için eğitim opt-out talebi düşünülmeli.

**Yedek: Tripo** (`v3.1-20260211`, `texture: false` + `convert` STL, `flatten_bottom: true`). Gerekçe: abonelik gerektirmeyen kullandıkça öde, belgelenmiş hız, taban düzleme, ücretlide eğitimde kullanmama taahhüdü.

**İsteğe bağlı adapter'lar**: Sloyd (en ucuz), Hunyuan3D bulut (çok açılı 3.1), Rodin (kalite, pahalı), yerel TRELLIS.2 / Hunyuan3D 2.1 (çevrimdışı, 24 GB+ Mac). CSM ve Luma Genie için adapter yazılmamalı.

**Mimari not**: Meshy ve Tripo'nun resmi MCP sunucuları var, ama cadai-maker bunlara bağımlı olmamalı; REST'i kendi adapter'ı üzerinden çağırıp tek bir MCP yüzeyi sunmalı. Aksi halde araç adları sağlayıcıya özgü kalır ve değiştirilebilirlik bozulur. Meshy dokümanı da "Tool names and behavior can change" diye uyarıyor. [Çıkarım]

---

## 9. `ImageTo3DProvider` arayüzü — taşıması gereken alanlar

**Yetenek bildirimi (`capabilities`)**
- `id`, `displayName`, `apiVersion`
- `inputs`: `text`, `singleImage`, `multiImage` (+ `maxImages`, görünüm etiketleri destekleniyor mu), `sketch`
- `imageTransport`: `url` | `base64` | `uploadToken` (Meshy base64 kabul ediyor; Tripo yükleme belirteci/URL; Hunyuan base64/URL)
- `nativeFormats` ve `convertFormats` (Tripo'da STL/3MF ayrı görev)
- `geometryOnly`, `maxFaces`, `supportsSeed`
- `printFeatures`: `analyze`, `repair`, `flattenBottom`, `resize`, `autoSizeEstimate`, `multicolor3mf`
- `async`: `polling` | `sse` | `webhook`; `maxConcurrent`, `rateLimit`
- `retentionHours` (Meshy 72, Tripo ≥ 168, Hunyuan JobId 24)
- `license`: `outputOwnership`, `commercialUse`, `attributionRequired`, `trainsOnData`, `territoryRestrictions`, `termsUrl`, `checkedAt`
- `modelVersions[]` + `deprecatesAt` (ör. `meshy-7` → 2026-12-31)

**İstek (`GenerateRequest`)**
- `mode`: `text` | `image` | `multiImage`
- `prompt`, `images[]` (`{data|url, view?: front|back|left|right|top|bottom}`)
- `modelVersion` (sağlayıcıya özgü, opak dize), `quality` (normalize: `draft|standard|high`), `targetFaces`
- `texture: boolean` (baskıda varsayılan `false`), `pbr`
- `outputFormats[]`, `seed`
- `providerOptions` (ham geçiş; ortak alanlara sığmayan her şey)
- `idempotencyKey`, `budgetLimit`

**Görev (`Task`)**
- `taskId`, `provider`, `status` (normalize: `queued|running|succeeded|failed|canceled|expired`), `rawStatus`, `progress`
- `createdAt`, `finishedAt`, `expiresAt`
- `cost` (`{amount, unit: credits|USD|CNY}`), `error` (`{code, message, retryable}`)

**Sonuç (`Result`)**
- `assets[]`: `{format, localPath, sha256, sourceUrl, urlExpiresAt}` — indirme adapter içinde hemen yapılır
- `units`: `m|mm|unknown`, `upAxis`, `scaleIsEstimated: boolean`, `bboxNative`
- `thumbnails[]`, `faceCount`, `providerMeta`, `licenseSnapshot`

**Yöntemler**: `capabilities()`, `estimateCost(req)`, `create(req)`, `get(taskId)`, `wait(taskId, {timeout})`, `download(taskId, dir)`, `cancel(taskId)`; isteğe bağlı `convert()`, `analyze()`, `repair()`.

Tasarım kuralları [Çıkarım]: (1) ölçek, taban ve doğrulama arayüzün dışında, yerel hatta; (2) sağlayıcının `auto_size` çıktısı her zaman `scaleIsEstimated: true`; (3) model kimlikleri ve fiyatlar kodda değil yapılandırmada.

---

## 10. Üretim sonrası zorunlu işlem hattı

Tümü yerelde, sağlayıcıdan bağımsız. Her adım rapora ölçüm yazar; hiçbir adım sessizce atlanmaz.

1. **İçe alma ve normalize**: GLB/OBJ/STL oku, birim ve yukarı ekseni belirle, sahneyi tek mesh'e indir, doku/malzemeyi at (çok renkli akış hariç), SHA-256 ile özgün dosyayı sakla.
2. **Temizlik**: yinelenen köşeleri birleştir, dejenere yüzleri sil, normalleri tutarlı yap, küçük bağlantısız bileşenleri (yüzen parçalar) hacim eşiğiyle ayıkla ve kaç tane silindiğini bildir.
3. **Onarım**: delik doldur, non-manifold kenar/köşe düzelt, iç yüzeyleri ve kendi kendini kesen bölgeleri birleştir. Başarısızsa voxel/SDF yeniden mesh'leme (detay kaybını bildirerek). Son çare: Meshy Repair (10 kredi).
4. **Ölçek**: kullanıcının verdiği boyuta tekdüze ölçekle (mm). Kullanıcı boyutu yoksa dur ve sor; `auto_size` yalnızca öneri.
5. **Yönlendirme ve taban**: baskı yönünü seç, Z-min'den düzlem kesimiyle düz taban oluştur (kesim derinliği parametre; kesilen hacim yüzdesini bildir), modeli Z=0'a ve tabla ortasına oturt.
6. **Doğrulama (geçmezse dışa aktarma yok)**: su geçirmez, manifold, pozitif hacim, tek bileşen (ya da onaylı çok parça), kendi kendini kesme yok, sınır kutusu ≤ 300 × 300 × 300 mm (K2 Pro), en ince duvar ≥ eşik (FDM için başlangıç değeri 1,0 mm — Meshy'nin eşiği; nozüle göre ayarlanabilir), taban temas alanı, sarkma (overhang) özeti.
7. **Dışa aktarma**: STL (birimsiz, mm varsayımı) ve tercihen 3MF (birim taşır); yanına ölçümleri, uygulanan işlemleri, sağlayıcı/model sürümünü ve lisans anlık görüntüsünü içeren JSON raporu.
8. **Dilimleyici kanıtı**: dilimleyicide açıp dilimlemeyi nihai doğrulama say; hata/uyarıları rapora ekle.
9. **Kullanıcı onayı**: özgün fotoğraf ile son mesh render'ını yan yana göster; baskı öncesi onay al.

Araç seçimi (trimesh, manifold3d, PyMeshLab, MeshLib, Open3D vb.) bu araştırmanın kapsamı dışında kaldı; kütüphane lisansları (özellikle GPL) ayrıca incelenmeli. [Doğrulanamadı]

---

## 11. Belirsizlikler ve boşluklar

- Meshy API kredisinin USD birim fiyatı ve kalıcı plan fiyatları (sayfa TRY + kampanya gösterdi).
- Meshy ve diğerlerinin üretim süreleri (yalnızca Tripo resmi rakam veriyor).
- Tripo API'sinde su geçirmezliği garanti eden parametre; eski v2 uç noktalarının durumu; `tripo-cli` deposu ve lisansı; 26 aracın listesi.
- Rodin `geometry_file_format` listesi, saklama politikası, MCP; Gen-2 sayfası 404.
- Hunyuan3D bulut: Pro uç noktasında STL, çıktı lisansı, sorgu API'sinin tam adı (SSS `QueryHunyuanTo3DJob` diyor), desteklenen bölgeler.
- Sloyd çıktı lisansı ve hız.
- CSM API'sinin akıbeti; Luma Genie'nin kapanışı (tek ikincil kaynak).
- SF3D ve SAM lisans metinleri doğrudan okunmadı; InstantMesh, TripoSR, Pixal3D, Hi3D depoları doğrudan açılmadı.
- Baskı kusurları için kontrollü, bağımsız, sayısal bir karşılaştırma bulunamadı; kanıt blog düzeyinde. Öneri: PRD'ye 10–20 görsellik kendi ölçüm seti (sağlayıcı başına manifold oranı, onarım sonrası başarı, boyut sapması) eklenmeli.
- Mesh→CAD sayıları arXiv ön baskılarının arama özetlerinden; makaleler tam okunmadı.

---

## 12. Kaynaklar

Meshy
- https://docs.meshy.ai/en/api/image-to-3d
- https://docs.meshy.ai/en/api/multi-image-to-3d
- https://docs.meshy.ai/api/text-to-3d.md
- https://docs.meshy.ai/en/api/pricing
- https://docs.meshy.ai/api/analyze-printability.md
- https://docs.meshy.ai/api/repair-printability.md
- https://docs.meshy.ai/api/resize.md
- https://docs.meshy.ai/api/asset-retention.md
- https://docs.meshy.ai/en/api/ai
- https://docs.meshy.ai/llms.txt
- https://github.com/meshy-dev/meshy-mcp-server
- https://www.meshy.ai/pricing
- https://www.meshy.ai/terms-of-use

Tripo
- https://developers.tripo3d.ai/
- https://developers.tripo3d.ai/en/pricing
- https://developers.tripo3d.ai/en/terms
- https://developers.tripo3d.ai/en/docs/task-query
- https://developers.tripo3d.ai/en/docs/models-convert
- https://developers.tripo3d.ai/en/docs/cli
- https://developers.tripo3d.com/en/models/v3-1
- https://developers.tripo3d.com/en/models/p2
- https://developers.tripo3d.com/en/docs/generation-image-to-model/standard
- https://developers.tripo3d.com/en/mcp

Rodin
- https://docs.hyper3d.ai/
- https://docs.hyper3d.ai/en/get-started/quick-start
- https://docs.hyper3d.ai/en/get-started/features
- https://docs.hyper3d.ai/en/api-specification/rodin-gen2-5
- https://hyper3d.ai/pricing?lang=en

Hunyuan3D bulut
- https://www.tencentcloud.com/document/product/1284/75281
- https://www.tencentcloud.com/document/product/1284/75301
- https://www.tencentcloud.com/document/api/1284/75540

Sloyd, CSM, Luma
- https://www.sloyd.ai/api
- https://www.sloyd.ai/api/pricing
- https://www.gunder.com/en/news-insights/client-news/gunderson-dettmer-represents-common-sense-machines-in-acquisition-by-google
- https://fast.io/resources/luma-ai-review-2026/

Açık kaynak
- https://github.com/microsoft/TRELLIS.2
- https://github.com/shivampkumar/trellis-mac
- https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1
- https://raw.githubusercontent.com/Tencent-Hunyuan/Hunyuan3D-2.1/main/LICENSE
- https://raw.githubusercontent.com/VladimirTalyzin/hunyuan3d-2.1-mac/main/README.md
- https://github.com/VAST-AI-Research/TripoSG
- https://github.com/Stability-AI/stable-fast-3d
- https://github.com/facebookresearch/sam-3d-objects
- https://app.cinevva.com/guides/ai-3d-model-generation-timeline-2026
- https://www.3daistudio.com/state-of-ai-3d-generation-2026
- https://technode.global/prnasia/hi3d-v1-0-goes-open-source-the-first-production-validated-open-source-ai-3d-model/

Baskı ve CAD
- https://askthenozzle.com/blog/3d-printing-ai-assistant-what-each-type-actually-does-and-where-it-fails/
- https://3dbite.com/ai-tools-3d-model-generation-printing-2026/
- https://stimalo.com/blog/print-ai-generated-3d-models-meshy-tripo/
- https://www.engineering.com/backflips-back-is-the-mesh-to-cad-ai-real-this-time/
- https://www.autodesk.com/products/fusion-360/blog/backflip-add-in-autodesk-fusion/
- https://arxiv.org/pdf/2412.14042
- https://arxiv.org/html/2505.22914v1
- https://arxiv.org/html/2603.29847v2
- https://arxiv.org/html/2603.26512
- https://arxiv.org/html/2606.11152v2
- https://www.creality.com/products/k2-series

# 07 — Yerel (açık ağırlıklı) fotoğraftan 3B: Meshy/Tripo'nun içi, 16 GB M4'te gerçekçilik, alternatifler

Araştırma tarihi: 2026-12-01. Önceki rapor `02-fotograftan-3d.md` tekrarlanmadı; oradaki TRELLIS.2 / Hunyuan3D 2.1 / SF3D / SAM 3D satırlarına yalnızca yeni kanıt eklendi.

İşaretler: **[Doğrulandı]** = depo/makale/doküman sayfası bu araştırmada açılıp okundu. **[Kendi bildirimi]** = depo sahibinin README'sindeki ölçüm; bağımsız doğrulanmadı. **[İkincil]** = blog/forum/arama özeti. **[Çıkarım]** = benim türettiğim sonuç. **[Doğrulanamadı]** = kaynak bulunamadı veya açılamadı.

Önemli uyarı: bu araştırmada hiçbir model indirilmedi, hiçbir şey çalıştırılmadı. Aşağıdaki bellek ve süre sayıları yalnızca başkalarının yayımladığı ölçümlerdir. **Kullanıcının makinesinde (M4, 16 GB) ölçülmüş tek bir sonuç bulamadım.**

---

## 1. Kısa cevap

- **Meshy/Tripo/Rodin'in içi büyük oranda kapalı.** Açıkça bilinen: hepsi 3B-yerli (native) latent difüzyon/flow yaklaşımına geçti (vektör-set veya seyrek voksel latent + flow-matching transformer, SDF/izosurface ile mesh çıkarma, ayrı doku aşaması). Eğitim verisi ve hesaplama ölçeği ticari servisler için açıklanmıyor. Açık muadillerin açıkladığı ölçek: yüz binlerce ile birkaç milyon varlık, 8 ile 160 A100 GPU, günler ile haftalar.
- **Tek kişinin sıfırdan eğitmesi gerçekçi değil ve gereksiz.** En ucuz belgelenmiş tarif (Direct3D-S2) yaklaşık 3.000 A100-saat (yaklaşık 4–6 bin USD kiralık GPU, tek başarılı koşu için); TripoSG ölçeği yaklaşık 90.000 A100-saat (yüz binlerce USD mertebesi). Üstelik ağırlıklar zaten açık. Gerçekçi olan: açık ağırlığı çalıştırmak, gerekirse alan-özel ince ayar.
- **16 GB M4'te bugün çalışan en iyi seçenek: yalnızca geometri (dokusuz) üreten MLX portları**, özellikle TRELLIS.2 için `trellis2mlx` (16 GB M2 Pro'da 21 dk ölçüm var) ve Hunyuan3D 2.1 şekil modeli için MLX portu (ölçülmüş tepe ~7,85 GB, ama M3 Ultra'da). Süreler dakikalarla yirmi dakika arası, kalite Meshy/Tripo'nun altında, ve base M4 (10 çekirdek GPU, 120 GB/s) Pro/Max'ten yavaş.
- **Kaliteli sonuç için en dürüst yol: aynı açık modeli (TRELLIS.2 / Hunyuan3D) kullanıcının başka bir NVIDIA makinesinde ya da saatlik kiralık GPU'da çalışan bir "işçi" olarak çalıştırmak.** Mac'te yerel MLX yolu "çevrimdışı/taslak" olarak kalmalı.
- **"Cismi anlama" (VLM → parametrik CAD → render karşılaştırma) yolu araştırma düzeyinde.** Açık, çalışan ve gerçek fotoğrafla doğrulanmış uçtan uca sistem bulamadım. Mekanik/prizmatik parçada, ölçüler kullanıcıdan geldiğinde mesh üreticilerden üstün olması beklenir **[Çıkarım]**; organik şekilde değil.

---

## 2. Soru 1: Meshy / Tripo / Rodin içeride nasıl çalışıyor?

### 2.1 Açıklanan mimariler

| Sistem | Ne biliniyor | Kaynak |
|---|---|---|
| **Meshy** | Meshy 6 için mimari, parametre sayısı, veri, hesaplama **açıklanmamış** (Meshy 6 Preview 2025-10-16, genel kullanım 2026-01-18; ikincil kaynak). Tek birincil kaynak: **Meshy T2** makalesi (arXiv 2607.28675, Ağu 2026): mesh VAE (köşe başına bir sürekli latent token, 204.800 yüzey örneği, 1024 genişlik) + iki aşamalı kademeli flow-matching (önce 64³ doluluk → 16³ latent "iskele", sonra köşe-token mesh flow'u, DINOv3 görüntü koşulu). Amaç: sanatçı topolojili (düşük poli) mesh, medyan 6 sn. Makale, kıyas "gerçeği" olarak **Meshy 6'nın yüksek çözünürlüklü mesh'ini 100 bin üçgene indirgenmiş halde** kullanıyor; yani Meshy 6 yüksek çözünürlüklü bir mesh üretip T2 gibi bir model yeniden topolojilendiriyor olabilir **[Çıkarım]**. Veri boyutu ve GPU sayısı/süresi makalede **yok**. Ağırlıklar "hazırlanıyor" (depoda 2026-08-03 notu, lisans yok, ağırlık yok). | [Meshy T2 özet](https://arxiv.org/abs/2607.28675), [HF sayfası](https://huggingface.co/papers/2607.28675.md), [meshy-t2 deposu](https://github.com/meshy-dev/meshy-t2), [Meshy 6 (ikincil)](https://www.aiwiki.ai/wiki/meshy_6) |
| **Tripo** | Tripo 3.0, "TripoSF'nin geliştirilmiş sürümü" üzerine kurulu (ikincil). TripoSF/SparseFlex: FlexiCubes doğruluğu + seyrek voksel yapı, açık yüzeyleri ve iç yapıyı işler, yalnızca **render kayıplarıyla** eğitilir, 1024³'e kadar; Chamfer'de yaklaşık %82 düşüş iddiası. Açık TripoSG: 1,5B rectified-flow transformer, SDF+normal+eikonal kayıplı VAE, ~2 milyon örnek. Ticari Tripo'nun gerçek boyutu/verisi açıklanmamış. | [TripoSF makalesi](https://arxiv.org/abs/2503.21732), [TripoSG](https://arxiv.org/abs/2502.06608), [Tripo 3.0 (ikincil)](https://gamesbeat.com/tripo-3-0-makes-it-easy-to-generate-ai-3d-content/) |
| **Rodin (Deemos)** | CLAY (2024): çok çözünürlüklü VAE + latent DiT, 1,5B parametre, nöral alan geometrisi + çok görünümlü malzeme difüzyonu (PBR, 2K); veri "ultra büyük" ama sayı yok. Gen-2 için pazarlama: 10B parametre, BANG mimarisi (parça parça "patlatılmış" üretim). 10B ve BANG ayrıntıları yalnızca ikincil/pazarlama. | [CLAY](https://arxiv.org/abs/2406.13897), [Gen-2 (ikincil)](https://runware.ai/docs/models/hyper3d-rodin-gen-2.md) |
| **Hunyuan3D (Tencent)** | Açık 2.0/2.1: ShapeVAE (vektör-set, yüzey noktası+normal → SDF → marching cubes; kenar/köşe önemli örnekleme; en çok 3072 token) + flow-matching DiT (FLUX'tan esinli çift/tek akışlı bloklar, DINOv2-Giant 518², Euler çözücü). Doku: SD2.1 tabanlı çok görünümlü "paint" modeli, geometri koşulu olarak normal ve koordinat haritaları, 44 sabit kamera, sonra pişirme + süper çözünürlük + UV doldurma. Bulut 3.0/3.1 için "1536³, 3,6B voksel" pazarlama iddiası var, birincil rapor bulunamadı. | [Hunyuan3D 2.0](https://arxiv.org/html/2501.12202v3), [2.1 raporu](https://arxiv.org/html/2506.15442), [3.0 haberleri (ikincil)](https://www.gizmochina.com/2025/09/17/tencent-hunyuan-3d-3-0-launched/) |
| **TRELLIS / TRELLIS.2 (Microsoft)** | TRELLIS: SLAT (seyrek 3B ızgara + DINO çok görünümlü özellikler), rectified-flow transformer, ~500K varlık, 2B'ye kadar parametre. TRELLIS.2: O-Voxel (açık/non-manifold/kapalı yüzey + PBR özniteliği), "Sparse Compression VAE", 4B parametre, "çeşitli açık 3B veri kümeleri". Eğitim hesaplaması her ikisinde **belirtilmemiş**. | [TRELLIS](https://arxiv.org/abs/2412.01506), [TRELLIS.2](https://arxiv.org/abs/2512.14692) |

Ortak şablon (hepsi için geçerli, **[Çıkarım]** ama yukarıdaki kaynaklarla tutarlı): (1) arka plan temizleme → (2) görüntü kodlayıcı (DINOv2/DINOv3) → (3) latent flow/difüzyon ile 3B şekil → (4) SDF/voksel/izosurface'ten mesh (marching cubes, FlexiCubes, SparseFlex) → (5) yüz sayısı indirgeme/yeniden topoloji → (6) çok görünümlü doku üretimi ve UV pişirme. Baskı için yalnızca 1–4 önemli.

### 2.2 Veri ve hesaplama ölçeği (açık muadillerden belgelenmiş)

| Model | Veri | Hesaplama | Kaynak |
|---|---|---|---|
| TripoSG (1,5B → 4B MoE) | Objaverse(-XL) ~10M nesneden süzülmüş ~2M; 10K örnek 10 modelci tarafından puanlanıp puanlayıcı eğitilmiş | Ana flow modeli **~3 hafta, 160 A100**; VAE ~12 gün, 32 A100 | [TripoSG HTML](https://arxiv.org/html/2502.06608) |
| Direct3D-S2 | ~452K varlık (1024³ eğitim için 68K yüksek kaliteli alt küme) | VAE ~2 gün + DiT 7 gün + token-indeks DiT 7 gün, hepsi **8 A100**; "rakipler genelde ≥32 GPU" | [Direct3D-S2](https://arxiv.org/html/2505.17412) |
| Step1X-3D | 5M+ varlıktan süzülmüş 2M | Açıklanmamış (sayfada yok) | [Step1X-3D](https://arxiv.org/abs/2505.07747) |
| Hunyuan3D 2.1 doku modeli | Şekil: 100K+; doku: 70K+ elle süzülmüş Objaverse(-XL) | Doku **~180 GPU-günü**; şekil modeli için sayı yok | [2.1 raporu](https://arxiv.org/html/2506.15442) |
| Meshy T2, TRELLIS(.2), CLAY, Rodin, Tripo ticari | Açıklanmamış | Açıklanmamış | yukarıdaki satırlar |

### 2.3 Tek kişi sıfırdan eğitebilir mi? (hesap benim, girdiler kaynaklı)

- TripoSG ana flow: 160 × 21 gün × 24 sa = **80.640 A100-saat**; VAE 32 × 12 × 24 = 9.216; toplam **~90.000 A100-saat**. RunPod A100 80GB kiralık fiyatı 1,19–2,09 USD/sa ([RunPod fiyat sayfası](https://www.runpod.io/pricing)) → **yaklaşık 107–188 bin USD** yalnızca tek başarılı koşu için. **[Çıkarım]**
- Direct3D-S2 tarifi: 8 × (1+1+7+7=16 gün) × 24 = **3.072 A100-saat** → aynı fiyatlarla **~3,7–6,4 bin USD** tek koşu. Başarısız denemeler, veri hazırlama (45 görünüm × 452K varlık render), değerlendirme hariç. Sonuç, açık modellerin zaten ulaştığı düzey olurdu. **[Çıkarım]**
- Asıl engel hesaplama değil veri: TripoSG'nin 2M'lik süzülmüş seti 10M'den ayıklanmış ve elle puanlama gerektirmiş; ticari servislerin verisi kapalı. Objaverse lisanslarının nesne bazında değiştiği bu araştırmada doğrulanmadı.
- Gerçekçi kademe: **ince ayar**. Eğitim kodu yayımlanmış: Hunyuan3D 2.1 ([depo](https://github.com/Tencent-Hunyuan/Hunyuan3D-2)), Step1X-3D, Pixal3D ([depo](https://github.com/TencentARC/Pixal3D)); TRELLIS.2'de eğitim kodu yol haritasında ([depo](https://github.com/microsoft/TRELLIS.2)). fal.ai TRELLIS.2 için LoRA eğitimi satıyor ([fal](https://fal.ai/models/fal-ai/trellis-2-lora/llms.txt) arama özeti) ki bu, LoRA yaklaşımının pratikte işlediğini gösterir; ancak "3B baskı nesneleri için ince ayar kaliteyi artırır" iddiasını destekleyen bir kaynak bulamadım. Önerilmez; v1 kapsamı dışı.

---

## 3. Soru 2: Açık ağırlıklı modeller, lisans, bellek, Apple Silicon

Not: "resmi" = model sahibinin README'si; "port" = üçüncü kişi.

| Model | Lisans (kişisel kullanım) | Resmi bellek | Geometri notu | Apple Silicon kanıtı | Kaynak |
|---|---|---|---|---|---|
| **TRELLIS.2-4B** (2025-12) | MIT; nvdiffrast/nvdiffrec ayrı NVIDIA lisansı. Port bağımlılıkları: RMBG-2.0 CC BY-NC (kişisel kullanımda sorun yok), DINOv3 kapılı (onay gerekir) | **≥24 GB NVIDIA**, yalnız Linux test edilmiş; H100: 512³ ~3 sn, 1024³ ~17 sn, 1536³ ~60 sn | 512³–1536³, açık yüzey ve ince yapı | Aşağıdaki 3.1 | [depo](https://github.com/microsoft/TRELLIS.2) |
| **Hunyuan3D 2.0 / 2mini / 2mv (Turbo, Fast)** | Tencent Hunyuan Community (2mini sayfasında "tencent-hunyuan-community") | README: **şekil ~6 GB, şekil+doku ~16 GB**; `--low_vram_mode`; 2mini 0,6B, 2mv 1,1B; Turbo/FlashVDM adım damıtma | Şekil ana modeli 1,1–1,3B | ComfyUI-Hunyuan3DWrapper ile **M2 Pro Mac mini ve M2 MacBook Air'de 4 görünümlü `v2-mv-turbo` çalışmış**, ama RAM ve süre yazılmamış, MPS yaması gerekmiş **[İkincil]** | [Hunyuan3D-2](https://github.com/Tencent-Hunyuan/Hunyuan3D-2), [2mini kartı](https://huggingface.co/tencent/Hunyuan3D-2mini), [Zenn yazısı](https://zenn.dev/renue/articles/144cd47fbe9d7a) |
| **Hunyuan3D 2.1** (2025-06) | Community Lisansı: **AB, Birleşik Krallık, Güney Kore'de geçerli değil**; çıktıyla başka model eğitilemez; 1M MAU üstü ayrı lisans | Şekil 10 GB, doku 21 GB, toplam 29 GB | Şekil 3B + doku 1,3B | Aşağıdaki 3.1 | [depo](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1), lisans metni için 02 numaralı rapora bakın |
| **TripoSG** (2025-03) | MIT | ≥8 GB CUDA | 1,5B, yalnız geometri | Resmi yok. **PR #44 (MPS) açık, birleştirilmemiş**; `diso` olmadan son aşama CPU'da; test donanımı/bellek/süre yok | [depo](https://github.com/VAST-AI-Research/TripoSG), [PR #44](https://github.com/VAST-AI-Research/TripoSG/pull/44) |
| **Step1X-3D** (2025-05) | Apache-2.0 | Geometri+doku 27 GB (152 sn, 50 adım); düşük VRAM modu yok | 1,3B geometri + 3,5B doku | Yok; CUDA 12.4, Kaolin, PyTorch3D, özel rasterizer | [depo](https://github.com/stepfun-ai/Step1X-3D) |
| **Direct3D-S2** (2025-05) | MIT | **512: ≥10 GB, 1024: ~24 GB**; Ubuntu 22.04/CUDA 12.1/TorchSparse | Seyrek SDF, 1024³ | Yok | [depo](https://github.com/DreamTechAI/Direct3D-S2) |
| **SF3D** | Stability Community: yıllık gelir < 1M USD ücretsiz, hobi/kişisel kullanım serbest; ticari kullanımda kayıt + "Powered by Stability AI" | ~6 GB | Hızlı ama düşük detay | **Resmi, deneysel MPS** (M1 Max 64 GB'de test); "32 GB altı birleşik bellekte **CPU öneriyoruz**" | [depo](https://github.com/Stability-AI/stable-fast-3d), [lisans](https://raw.githubusercontent.com/Stability-AI/stable-fast-3d/main/LICENSE.md) |
| **TripoSR** | MIT | ~6 GB | 2024 nesli, tek ileri geçiş (<0,5 sn A100) | README'de MPS yok; `torchmcubes` CUDA'sız derlenebilir | [depo](https://github.com/VAST-AI-Research/TripoSR) |
| **InstantMesh** | Apache-2.0 | VRAM belirtilmemiş; CUDA 12.1, xformers 0.0.22 | 2024 nesli, çok görünümlü + LRM | README'de Mac yok | [depo](https://github.com/TencentARC/InstantMesh) |
| **Pixal3D** (SIGGRAPH 2026; 2026-05, çok görünümlü 2026-09) | MIT | Düşük VRAM modu (1024 çözünürlük) var, rakam yok; TRELLIS.2 tabanlı, natten CUDA derlemesi | Piksel hizalı geri izdüşüm; "yeniden kurmaya yakın doğruluk" iddiası (kıyas yok) | MLX portu aşağıda | [depo](https://github.com/TencentARC/Pixal3D) |
| **Hi3D v1.0** (2026-10) | Hi3D Open License (OSI değil) | — | Görselden üretici değil; kaba mesh'i iyileştirir, dokusuz | MLX portu, M5/32 GB'de ölçülmüş (512³ FP16 ~95–128 sn); 8/16 GB "tam doğrulanmadı" | [HF](https://huggingface.co/devin-lai/Hi3Dv1.0-mlx) |
| **UltraShape 1.0** (Hunyuan3D-2.1 üstüne) | Hunyuan Community | — | Kaba mesh + görselden ince mesh | MPS portu: M1 16 GB "30+ dk (azaltılmış ayar)", M3 Max 64 GB 10–15 dk (tablo; nasıl ölçüldüğü yazılmamış) | [ultrashape-mac](https://github.com/199-biotechnologies/ultrashape-mac) |
| **Meshy T2** (2026-08) | Makale CC BY-NC-SA; **ağırlık yok** | — | Düşük poli mesh | — | [depo](https://github.com/meshy-dev/meshy-t2) |
| Hunyuan3D 3.x / Buffalo | **Açık ağırlık doğrulanamadı** (bulut/API) | — | — | — | [zaman çizelgesi, ikincil](https://app.cinevva.com/guides/ai-3d-model-generation-timeline-2026) |

"2026'da çıkan yeniler" için net sonuç: **Pixal3D (MIT, açık, eğitim kodlu)** ve **Hi3D (yalnız iyileştirici)** açık ağırlıklı yeniler. Meshy T2 ve Hunyuan 3.x açık değil (henüz). Bunlardan daha iyi bir açık görselden-3B modeli bu araştırmada bulamadım; ancak aramam kapsamlı bir tarama değil, **[Doğrulanamadı]** niteliğinde.

### 3.1 Apple Silicon portları: somut kanıtlar

| Port | Ne ölçüldü | Bellek | Süre | Sınırlama | Kaynak |
|---|---|---|---|---|---|
| **trellis-mac** (PyTorch MPS, TRELLIS.2) | M4 Pro 24 GB, 512 hattı | "24 GB+ öneri", tepe ~18 GB, disk ~15 GB. Yazar HN'de "15 GB tepe" diyor | Soğuk başlangıç toplam 5 dk 13 sn; üretim+pişirme 3 dk 20 sn; termal kısılma 6–10× yavaşlatabilir | **Delik doldurma kapalı: "küçük delikler olabilir"** (cumesh Metal portu segfault) | [README](https://github.com/shivampkumar/trellis-mac), [HN](https://hn.svelte.dev/item/47828896) |
| aynı, **16 GB M1 iMac** | Geometri üretimi **tamamlandı** (issue #5) | RAM ~16 GB + ~21 GB takas | Dokusuz çalışır; KDTree doku yolu 512 px'te ~2 saat, bozuk doku; M1'de Metal çekirdek float-atomic hatası (Apple7) | Doku pratikte kullanılamaz | [issue #5](https://github.com/shivampkumar/trellis-mac/issues/5) |
| aynı, **M1 Max 64 GB** (bağımsız) | 512 hattı, `--no-texture` | **Tepe RSS 17,8–18,5 GB** | Dokusuz **5–5,4 dk** (yüz kırpması 11 dk); dokulu 75–229 dk; 1024 hattı mesh çözmede çöktü | Doku pişirme %95–99 süre; "16 GB'ta çalışmaz" yazarın çıkarımı, ölçüm değil | [lilting.ch](https://lilting.ch/en/articles/trellis2-m1-max-hands-on) |
| **trellis2mlx** (MLX-yerli) | **M2 Pro 16 GB**: dokulu ayakkabı, kademeli | **6,75 GB tepe RSS** | **21 dk 05 sn**; M4 Max'te aynı vaka ~8 dk 36 sn; 512 mekanik nesne 8 adım ~3 dk 07 sn | `--quantize 4` deneysel (ağırlık belleği ~6,4× küçülür, hız artmaz); delik doldurma varsayılan açık (yüz sayısını şişirir); 768'lik savaşçı vakasında **63,8 GiB** süreç ayak izi; Metal komut-tamponu hataları; DINOv3 kapılı; 17 yıldız, tek geliştirici | [README](https://github.com/lyonsno/trellis2mlx) |
| **trellis2-mlx (gtrg55)** | M4 Max 128 GB | Düşük bellekte "çalışabilir ama doğrulanmadı" | 1024³ "birkaç dakika" | Onarım su geçirmezlik garantilemez | [README](https://github.com/gtrg55/trellis2-mlx) |
| **hy3dmlx shape 2.1** (Hunyuan 2.1 şekil, MLX) | **M3 Ultra**, FP16, octree 384, 50 adım | **Ölçülmüş MLX tepe 7,85 GB**; octree 256 önerisi küçük Mac'ler için | **1112 sn (~18,5 dk)** (384), ~5 dk (256) | Nicemleme yok (Q8/Q4 "gelecek iş"); 16 GB hakkında hiçbir şey yazmıyor | [HF](https://huggingface.co/AgenticVibes/hy3dmlx-shape-v2.1) |
| **Hunyuan3D-2.1-mlx (dgrauet)** | Şekil + PBR doku | Tablo: FP16 DiT 5,7 GB (tepe ~10 GB, 32 GB+ öner), **INT8 ~6 GB tepe (16 GB+), INT4 ~4 GB tepe (16 GB)** | Doku aşaması M2 Pro'da 6 görünüm 512 px ≈ 9 dk | Tepe değerleri README tablosu; nicemleme kalitesi için metrik yok; 1 açık issue | [README](https://github.com/dgrauet/Hunyuan3D-2.1-mlx), [HF](https://huggingface.co/dgrauet/hunyuan3d-2.1-mlx) |
| **hunyuan3d-2.1-mac** (PyTorch MPS) | M4 Pro 24 GB | Doku varsayılanı ~21 GB ister; "Safe" ön ayar (6 görünüm, 256 px); MPS'te flash-attention yok; 24 GB'ta ~8 GB takas | Şekil (30 adım, octree 192) **5,7 dk**; doku 8,5 dk | 16 GB için ölçüm yok; yerdeki zemin görünürse "disk" üretebilir | [README](https://raw.githubusercontent.com/VladimirTalyzin/hunyuan3d-2.1-mac/main/README.md) |
| **pixal3d-mlx** | M4 Max 128 GB | Tepe GPU ~12 GB (512), ~33 GB (1024); "512 16 GB'a sığar" (**iddia, 16 GB'ta test yok**); 1024 için 64 GB | 512 FP16 **~10 dk**, INT4 ~12 dk; 1024 ~21 dk | Tek geliştirici portu | [README](https://github.com/lyonsno/pixal3d-mlx) |
| **SF3D MPS** | M1 Max 64 GB (resmi) | "MPS CUDA'dan çok bellek tüketir; <32 GB'ta CPU" | süre yok | Düşük detay | [depo](https://github.com/Stability-AI/stable-fast-3d) |
| **Modly** (masaüstü uygulama, MIT) | Win/Linux/Apple Silicon | Manifest'te `vram_gb` alanı var; asgari bellek yazmıyor | — | Resmi eklentiler: Hunyuan3D 2 Mini (+Turbo, Fast), TripoSG, Trellis2 GGUF. **macOS'ta 2mini eklentisi için çalıştığına dair kanıt bulamadım**; eklenti sayfasında yalnız Linux ARM64 ve Windows bölümleri var | [Modly](https://github.com/lightningpixel/modly), [2mini eklentisi](https://github.com/lightningpixel/modly-hunyuan3d-mini-extension) |
| **TRELLIS.2 GGUF** | ComfyUI düğümleri ve HF GGUF dosyaları var | Düşük VRAM kıyas sayısı **bulunamadı** (8/12 GB için ölçüm yok); bir kullanıcı ~206 GB ayırma çökmesi bildirmiş | — | Mac'te çalıştığına dair kanıt yok | [Aero-Ex tartışması](https://huggingface.co/Aero-Ex/Trellis2-GGUF/discussions/1), [ComfyUI-Trellis2-GGUF](https://github.com/JanskNeh/ComfyUI-Trellis2-GGUF) |

Önemli ölçüm uyarıları **[Çıkarım]**:
1. "Tepe RSS" ile "süreç ayak izi" Metal/birleşik bellekte aynı şey değil: trellis2mlx aynı README'de 6,75 GB RSS ve 63,8 GiB ayak izi veriyor. 6,75 GB'ı "16 GB yeter" kanıtı saymayın.
2. Kullanıcının çipi **base M4** (10 çekirdek GPU, 120 GB/s; Apple Mac mini teknik özellikleri: [Apple](https://www.apple.com/au/mac-mini/specs)). Yukarıdaki süreler M4 Pro/Max, M2 Pro, M3 Ultra; base M4'te daha yavaş olması beklenir (bellek bant genişliği M4 Pro'nun 273 GB/s'sine karşı 120 GB/s).
3. İkincil kaynak [eliteaiadvantage](https://eliteaiadvantage.com/blog/run-ai-3d-model-generation-locally-mac) "16 GB yeter, M2 Pro/Max 2,5–3,5 dk" diyor; sayfa açılamadı (404), bu yüzden **kullanılmadı**.

---

## 4. Soru 3: 16 GB M4'te bugün ne çalışır, kalite nerede kalır?

### 4.1 Sıralama (kanıt gücüne göre)

1. **TRELLIS.2 + `trellis2mlx`, 512 tek geçiş veya kademeli, geometri odaklı.** Kanıt: 16 GB M2 Pro'da tam üretim ölçülmüş (21 dk); M1 16 GB'ta PyTorch portuyla geometri tamamlanmış (takasla). Risk: tek geliştirici, 17 yıldız, Metal komut-tamponu hataları, DINOv3 kapılı. Doku denemeyin; baskıya gerek yok.
2. **Hunyuan3D 2.1 şekil modeli, MLX (hy3dmlx / dgrauet INT8)**. Kanıt: tepe bellek ölçülmüş (7,85 GB) ama M3 Ultra'da ve 16 GB'ta değil; INT8/INT4 rakamları README tablosu. Süre octree 256'da ~5 dk (yine M3 Ultra). Lisans: AB/UK/G. Kore dışı olmak şart. Çıktıyla başka model eğitilemez.
3. **Hunyuan3D 2mini / 2mv-turbo (0,6B / 1,1B), ComfyUI veya Modly.** Kanıt: M2 Pro/Air'da mv-turbo çalışmış (RAM/süre yok). 16 GB'ta 2mini "olası" ama **doğrulanamadı**.
4. **Pixal3D-MLX 512.** İddia: 16 GB'a sığar. Test: yalnız M4 Max, ~10 dk. **16 GB için kanıt yok.**
5. **SF3D** (CPU/MPS): hızlı ama düşük detay; kıyas dışı.
6. **TripoSG**: açık MPS PR'ı; dokümante edilmiş sonuç yok.
7. **Çalışmaz/denenmemiş**: TRELLIS.2 resmi, Hunyuan 2.1 resmi, Step1X-3D, Direct3D-S2 (CUDA).

### 4.2 Kalite: Meshy/Tripo'ya göre

- **Bağımsız, sayısal Meshy/Tripo ↔ açık model kıyası bulamadım.** Leaderboard (3D Arena) sayfası içerik vermedi; yalnızca yöntem makalesi var ([3D Arena](https://arxiv.org/html/2506.18787)). Mevcut kıyaslar üreticilerin kendi makaleleri: Hunyuan 2.0 makalesi kendi metriklerinde TRELLIS'ten iyi çıkıyor ve 50 kişilik/300 vakalık kullanıcı çalışması yapıyor ([makale](https://arxiv.org/html/2501.12202v3)); Meshy T2 makalesi Tripo P1'e karşı (düşük poli retopoloji ayarı) kıyas yapıyor, Meshy kendi modelini önde gösteriyor ([makale](https://huggingface.co/papers/2607.28675.md)). Bunlar çıkar çatışmalı.
- Anekdot: HN'de bir kullanıcı TRELLIS'i "çok iyi değil" bulup Meshy'yi en iyi sayıyor; trellis-mac yazarı açık modelin geometride "idare eder", dokuda zayıf olduğunu söylüyor ([HN](https://hn.svelte.dev/item/47828896)). Bağımsız M1 Max testi: dokulu çıktı "gürültülü", dokusuz mesh en iyisi, piksel-sanat girdide mesh bozuk, yüz kırpmasında 6,7× yüz sayısı detayı artırmadı ([lilting.ch](https://lilting.ch/en/articles/trellis2-m1-max-hands-on)).
- **[Çıkarım]**: Baskı için dokusuz geometri açısından açık modeller (TRELLIS.2 1024³, Hunyuan 2.1) ticari servislerle aynı lig sayılabilir ama "aynı" demek için kanıt yok. Fark büyük olasılıkla (a) ince detay ve çözünürlükte, (b) görünmeyen arka yüzün tutarlılığında, (c) yerel delik/non-manifold oranında. Bunu ölçmek için 02 numaralı rapordaki 10–20 görsellik kendi ölçüm setini kullanın.
- Mac'teki yerel çalıştırmada ek kayıplar: trellis-mac'te delik doldurma kapalı; 1024 hattı 64 GB'lık makinede bile çökebiliyor; MLX portunda delik doldurma açıksa yüz sayısı şişiyor ve yine su geçirmezlik garantisi yok. Dolayısıyla 02'deki "onarım → doğrulama" hattı bu yolda **zorunlu**.

### 4.3 16 GB'ta çalışmayanlar için alternatifler

**(a) Kullanıcının başka GPU'lu bilgisayarı.** Aynı "işçi" süreci. Gereken: ≥24 GB VRAM'li NVIDIA kart TRELLIS.2 için (resmi); Hunyuan 2.1 şekil ~10 GB; TripoSG ≥8 GB; Direct3D-S2 512 için ≥10 GB, 1024 için ~24 GB. Tüketici kartlarında ölçülmüş süre bulamadım **[Doğrulanamadı]**; yalnızca H100 rakamı var.

**(b) Saatlik kiralık GPU.** Fiyatlar (RunPod, Secure Cloud; 2026-12-01'de okundu): RTX A6000 48 GB 0,69 USD/sa; RTX 4090 24 GB 0,89; L40S 48 GB 1,09; RTX 5090 32 GB 1,39; A100 80 GB 2,09; H100 PCIe 2,89 ([RunPod](https://www.runpod.io/pricing)). Community Cloud daha ucuz (A6000 0,33; 4090 0,34; A100 PCIe 1,19). Modal saniyelik: A100-80GB ~2,69 USD/sa, L40S ~1,99, 30 USD/ay ücretsiz kredi (Starter) ([Modal](https://modal.com/pricing)).
 - TRELLIS.2 (24 GB istiyor): 4090/24 GB sınırda; A6000/L40S 48 GB güvenli **[Çıkarım]**. H100'de 1024³ ~17 sn (resmi), dolayısıyla bir model için saf hesaplama maliyeti kuruşlar düzeyinde; asıl maliyet soğuk başlangıç (15 GB ağırlık yükleme; süresi **ölçülmedi**) ve açık tutulan pod. Bir saatlik oturum (A6000) ≈ 0,69 USD, içinde onlarca üretim. **[Çıkarım]**
 - Karşılaştırma: fal.ai barındırmalı TRELLIS.2 üretim başına 0,25 (512) / 0,30 (1024) / 0,35 USD (1536) ([fal](https://fal.ai/models/fal-ai/trellis-2)); Tripo ~0,25–0,30 (02 raporu). Yani **seyrek kullanımda kendi pod'unu yönetmek ucuzlatmaz**; bunun faydası gizlilik, kota yokluğu, kontrol.
 - Hunyuan 2.1 lisansı bulut işçisinde de geçerli (bölge kısıtı).

**(c) Ücretsiz barındırılan demolar.** Resmi `microsoft/TRELLIS.2` ve `tencent/Hunyuan3D-2.1` Space'leri bugün "Running on Zero" (ZeroGPU) görünüyor ([TRELLIS.2](https://huggingface.co/spaces/microsoft/TRELLIS.2), [Hunyuan3D-2.1](https://huggingface.co/spaces/tencent/Hunyuan3D-2.1)). ZeroGPU kotası: girişsiz 2 dk/gün, ücretsiz hesap 5 dk/gün, PRO 40 dk/gün (aşımda 10 dk = 1 USD kredi); donanım yarım RTX Pro 6000 Blackwell (48 GB) ([HF doküman](https://huggingface.co/docs/hub/spaces-zerogpu)). Programatik kullanım: `gradio_client`; Gradio dokümanı "çok istek atarsanız HF hız sınırlayabilir" diyor, kendi kopyanızı (`Client.duplicate`) çözüm olarak sunuyor, GPU'lu kopya faturalanır ([Gradio](https://www.gradio.app/guides/getting-started-with-the-python-client)). HF kullanım şartlarında Space'lerin otomasyonla arka uç olarak kullanımını yasaklayan veya serbest bırakan açık bir madde **bulamadım**; HF hizmeti istediği zaman değiştirebilir/askıya alabilir ([HF şartlar](https://huggingface.co/terms-of-service)). Fotoğraf üçüncü tarafa yüklenir (gizlilik). Bu nedenle: yalnızca "en iyi çaba" yedek, birincil değil. Aynı model lisansı çıktılara da uygulanır (Hunyuan bölge kısıtı).

### 4.4 Üç platform için arka uç stratejisi (öneri)

Tek uygulama, tek "işçi protokolü", çoklu arka uç; seçim başlangıçta donanım yoklamasıyla yapılır.

| Ortam | Birincil | İkincil | Not |
|---|---|---|---|
| **Windows/Linux, NVIDIA ≥24 GB** | Yerel TRELLIS.2 (1024³) veya Hunyuan 2.1 şekil | Direct3D-S2, Step1X-3D, TripoSG | Resmi kod yalnız Linux test edilmiş; Windows için topluluk ComfyUI tekerlekleri var ([ComfyUI-Trellis2](https://github.com/visualbruno/ComfyUI-Trellis2)) |
| **NVIDIA 8–16 GB** | Hunyuan 2.0/2mini/2mv-turbo şekil (README: şekil ~6 GB), TripoSG (≥8 GB) | Uzak işçi | GGUF TRELLIS.2 için ölçüm yok, birincil yapmayın |
| **macOS, ≥24 GB** | MLX: trellis2mlx 512/kademeli, Hunyuan 2.1 şekil MLX | Uzak işçi | — |
| **macOS, 16 GB (bu makine)** | **Uzak işçi** (kendi GPU'lu PC veya kiralık) + HF Space (en iyi çaba) | Yerel MLX taslak (dakikalar–onlarca dakika, dokusuz) | Çoklu fotoğraf varsa Apple Object Capture (bkz. 6) |
| **Tüm ortamlar** | Ticari API (Meshy/Tripo/fal TRELLIS.2) yalnızca kullanıcı açarsa | — | Kullanıcı satın almak istemiyor; varsayılan kapalı |

Mimari ilkeler **[Çıkarım]**:
- İşçi = ayrı süreç/konteyner; uygulama ile **yerel HTTP/JSON iş kuyruğu** (`POST /jobs`, `GET /jobs/{id}`, indirme) konuşur. Yerel, uzak ve kiralık işçi aynı protokolü kullanır; yalnızca taban URL ve belirteç değişir.
- Model manifest'i (Modly'nin yaklaşımı: `vram_gb`, `size_gb`, ağırlık varyantları): her model için lisans (bölge kısıtı, ticari/NC), asgari bellek, desteklenen aygıt (cuda/mlx/mps/cpu), ağırlık kaynağı ve kapılı mı bilgisi. Uygulama başlangıçta donanımı yoklar, uygun olmayan modelleri gizler. Modly deposu MIT; fork kredisi şartı var ([Modly](https://github.com/lightningpixel/modly)). Modly'yi doğrudan alt süreç olarak kullanmak veya onun manifest biçimini taklit etmek değerlendirilebilir; kararı PRD'ye bırakıyorum.
- Lisans kapısı: kullanıcı konumu AB/UK/G. Kore ise Hunyuan'ı otomatik devre dışı bırak (02 raporundaki not).
- Zorunlu yerel hat (02, bölüm 10) her arka uçtan sonra çalışır; MLX/MPS çıktılarında delik riski nedeniyle özellikle.

---

## 5. Soru 4: "Cismi mantıksal anlama" — VLM → parametrik CAD → render karşılaştırma

### 5.1 Ne var (2024–2026)

| Çalışma | Girdi → çıktı | Ölçülmüş sonuç | Açık kod/ağırlık | Gerçek fotoğraf? | Kaynak |
|---|---|---|---|---|---|
| **cadrille** (ICLR 2026 Oral) | Nokta bulutu / **çok görünümlü görüntü** / metin → CadQuery; Qwen2-VL-2B; SFT + RL (GRPO/Dr.CPPO) | Çok görünümlü görüntü, RL: DeepCAD IoU **92,2**, Fusion360 **84,6**, CC3D (gerçek tarama) **65,0**; geçersiz oran ~0. SFT'de CC3D 56,1 / %7,7 geçersiz | **Evet**: Apache-2.0, SFT ve RL ağırlıkları HF'de; RL kodu yok | **Hayır**: girdi, 3B verinin 4 sabit kameradan render'ı (2×2, 268×268 px) | [makale](https://arxiv.org/html/2505.22914v3), [depo](https://github.com/col14m/cadrille) |
| **CAD-Recode** (ICCV 2025) | Nokta bulutu → CadQuery; Qwen2-1.5B + doğrusal izdüşüm; 1M yapay program | DeepCAD/Fusion360/CC3D'de önceki yöntemlerin üstünde (sayı özette yok) | Ağırlıklar ve ZeroGPU Space var; lisans metni okunmadı | Hayır (nokta bulutu) | [makale](https://arxiv.org/abs/2412.14042), [depo](https://github.com/filaPro/cad-recode) |
| **CADReasoner** (CVPR 2026 Findings) | Çok görünümlü render + nokta bulutu → CadQuery, **tahmin render'ı ile girdi arasındaki farkla yinelemeli düzenleme** (sizin önerdiğiniz döngüye en yakın) | SOTA iddiası, sayı özette yok | Kod bağlantısı **bulunamadı** | Tarama simülasyonu var, fotoğraf yok | [makale](https://arxiv.org/abs/2603.29847) |
| **CADForge** | **Tek görüntü** → CadQuery, eğitimsiz çok ajanlı (parça parça gözlem, kod, inceleme ajanı) | 170 örnek: silüet IoU **0,753** (sıradaki 0,733), program geçerliliği %93,8; ortalama ~81,6K token | Kod durumu belirtilmemiş; **GPT-5.5 gibi kapalı API gerekiyor** | Çoğu **render**; yalnız 30 web görseli, algısal değerlendirme | [makale](https://arxiv.org/html/2610.04262) |
| **GACO-CAD**, **GIFT** | Tek görüntü → CAD programı (derinlik+normal önsel / geometrik geri besleme) | GIFT: ortalama IoU +%12, çıkarım maliyeti −%80 (özet); GACO: sayı yok | Kod **bulunamadı** | Hayır | [GACO](https://arxiv.org/abs/2510.17157), [GIFT](https://arxiv.org/abs/2603.27448) |
| **CADCodeVerify** (ICLR 2025) | **Metin** → CadQuery; VLM render'a evet/hayır sorular sorar, geri bildirim | GPT-4 derleme %92→94; nokta bulutu mesafesi −%7,3; "gürültülü metrikler", 200 nesne | Kod var (arama özeti: Kamel773/CAD_Code_Generation) | Görüntü girdisi yok | [makale](https://arxiv.org/html/2410.05340v2) |
| **CADSmith** | **Metin** → CadQuery; OpenCASCADE ölçümü (bbox, hacim, geçerlilik) + VLM yargıcı iç içe döngü | 100 özel istem: medyan IoU **0,81 → 0,96**, yürütme %95 → %100 | Kod bağlantısı yok | Hayır (metin) | [makale](https://arxiv.org/abs/2603.26512) |
| **P3D-Bench** | Metin/görüntü/montaj → parametrik kod, MLLM'ler | Bulgu: modeller **genel şekli yakalıyor, kesin parametrik boyutları kaçırıyor**; çok parçalı çok daha zor | Veri/kod belirsiz | — | [makale](https://arxiv.org/abs/2606.11152) |
| **PrimitiveAnything** (SIGGRAPH 2025) | **3B mesh/nokta bulutu** → ilkel (kutu, silindir, elipsoit) montajı, oto-regresif | — | **GPL-3.0**, CUDA 11.8; görüntü girdisi **yok** | Hayır | [depo](https://github.com/primitiveanything/primitiveanything) |
| Farklılaşabilir render ile silüet optimizasyonu | **Fotoğraftan parametrik CAD'e silüet kaybıyla** çalışan bir makale bulamadım. En yakınlar: DiffCSG (2024, CSG'nin rasterizasyonla türevlenmesi), SIGGRAPH 2025 silüet örnekleme | — | — | — | [DiffCSG](https://arxiv.org/pdf/2409.01421), [arama özeti] |

Not: Önceki rapordaki "CAD-Recode türevleri" bu tabloya girdi; CADReasoner, 02'de yoktu.

### 5.2 Dürüst değerlendirme

- **Uçtan uca çalışan açık "fotoğraf → CAD" sistemi yok.** Sayılar sentetik render ve temiz veri kümeleri (DeepCAD/Fusion360) üzerinde; gerçeğe yakın (CC3D) veride IoU ~65'e düşüyor, yani yaklaşık üçte biri hacimce uyumsuz. Kapalı modelle çalışan CADForge, gerçek fotoğraf için yalnızca algısal küçük bir test yapıyor.
- **Boyut sorunu kalıcı**: P3D-Bench ve 02 raporundaki bulgular tutarlı: VLM'ler biçimi tanır, ölçüyü uydurur. Ölçü kullanıcıdan gelmeli.
- **Silüet IoU tek başına zayıf bir hedef** **[Çıkarım]**: tek görünümde derinlik belirsiz, kamera pozu bilinmeli (kullanıcıdan ortogonal fotoğraf istemek veya kamera tahmini gerekir; pixal3d-mlx'in MoGe-2 kamera tahmini kullandığı not edildi), CADCodeVerify de nokta bulutu/Hausdorff'un yapısal hataları (masa ayağı ile tabla arasında boşluk) kaçırdığını kabul ediyor.
- **Uygulanabilir tarif (kodu bizim yazacağımız)** **[Çıkarım]**: SAM/BiRefNet maskesi (bölüm 6) + kullanıcı ölçüleri + VLM'den CadQuery/SolidCraft taslağı → render → maske IoU ve kenar uyumu → VLM ve sayısal geri bildirimle en çok N yineleme → kullanıcı onayı. CADSmith'in OpenCASCADE ölçümlü iç döngüsü (hacim, bbox, geçerlilik) bu yapı için en yakın doğrulanmış kanıt (metinden, görüntüden değil).

### 5.3 Hangi nesnelerde mesh üreticilerden iyi? **[Çıkarım, kanıt dolaylı]**

- **İyi**: prizmatik/mekanik parçalar (braket, kapak, adaptör, plaka+delik, kutu), ölçüsü bilinen ve ayrı özelliklerden oluşan nesneler; düz taban, tam delik çapı, su geçirmezlik "yapısı gereği" gelir; düzenlenebilirlik.
- **Kötü**: organik/heykel, ince oyma, serbest yüzey; parametrik temsil yok, mesh üreticiler açık ara iyi.
- **Karma**: mesh gövde + CAD arayüzü (02, bölüm 6).
- Bu ayrım için bu araştırmada başa baş (aynı nesne, iki yol) ölçüm **bulamadım**.

---

## 6. Soru 5: Yardımcı açık modeller (tümü yerel)

| Bileşen | Lisans | Mac / bellek durumu | Kaynak |
|---|---|---|---|
| **Arka plan kaldırma: rembg** (BiRefNet, U2-Net, ISNet, SAM) | Kod MIT; model ağırlıkları kendi lisansları. **Varsayılan `bria-rmbg` ticari kullanımda ücretli anlaşma ister** | Mac/CoreML'den söz yok (CPU/CUDA/ROCm) | [rembg](https://github.com/danielgatis/rembg) |
| **SAM 3** (848M) | SAM License | **CUDA ≥12.6 zorunlu görünüyor, MPS'ten söz yok**; Mac'te çalıştığı doğrulanamadı | [depo](https://github.com/facebookresearch/sam3) |
| **SAM 3D Objects** | SAM License | Maske ister; çıktı Gaussian splat (`.ply`); bellek ve Mac belirtilmemiş; MLX paketleri [ikincil]; mlx-spatial "stable" listeliyor, bellek/test donanımı yazmıyor | [depo](https://github.com/facebookresearch/sam-3d-objects), [mlx-spatial](https://github.com/appautomaton/mlx-spatial) |
| **Depth Anything 3** | **Giant/Large: CC BY-NC 4.0; Base/Small/Metric/Mono-Large: Apache-2.0** | Mac'ten söz yok, örnekler `cuda`; normal çıktısı listelenmemiş | [depo](https://github.com/ByteDance-Seed/Depth-Anything-3) |
| **Marigold** (derinlik, **normal**, IID) | Kod Apache-2.0; model RAIL++-M | Betikte **`--apple_silicon` (MPS) bayrağı var**; bellek/süre yok | [depo](https://github.com/prs-eth/Marigold) |
| **VGGT** | Ticari kullanım için ayrı "Commercial" ağırlık (form gerekir); orijinal NC | MPS'ten söz yok; örnek kod `torch.cuda.get_device_capability()` çağırıyor | [depo](https://github.com/facebookresearch/vggt) |
| **MASt3R / DUSt3R** | **CC BY-NC-SA 4.0**; eğitim verisi lisansları kısıtlı | CUDA varsayılan; CPU Docker seçeneği; Mac yok | [depo](https://github.com/naver/mast3r) |
| **COLMAP** | (lisans sayfada yok, BSD olduğu bilgisi doğrulanmadı) | `brew install colmap` ile macOS; Apple Silicon ve yoğun yeniden kurma (patch-match stereo) için CUDA gereği bu sayfadan **doğrulanamadı** | [kurulum](https://colmap.github.io/install.html) |
| **Meshroom/AliceVision** | MPL-2.0 | **Resmî macOS sürümü yok; derinlik haritası CUDA'dır**, NVIDIA'sız yalnızca "Draft Meshing"; Metal derinlik haritası olan **MTL-AliceVision** "proof-of-concept" | [Meshroom](https://github.com/alicevision/Meshroom), [MTL-AliceVision](https://github.com/philippremy/MTL-AliceVision), [kılavuz](https://meshroom-manual.readthedocs.io/en/latest/faq/needs-cuda/needs-cuda.html) |
| **Apple Object Capture** (`PhotogrammetrySession`, RealityKit) | Apple API, ücretsiz | macOS 12+; Mac'te **≥4 GB GPU belleği ve ışın izleme desteği** gerekir (Apple Silicon Mac'ler bu şartı sağlıyor **[Çıkarım]**); çıktı USDZ, ayrıntı seviyeleri; Apple dokümanı ölçek/metrik büyüklük hakkında bir şey söylemiyor | [Apple](https://developer.apple.com/documentation/realitykit/creating-3d-objects-from-photographs.md) |
| **OpenSplat** (Gaussian splatting) | **AGPL-3.0** | **macOS'ta varsayılan Metal**; ~2 GB / milyon Gaussian; girdi: COLMAP/OpenSfM vb. (seyrek nokta şart) | [depo](https://github.com/pierotofy/OpenSplat) |
| **Idol** (görselden splat, MLX) | — | "Tepe ~8,6 GB, 16 GB'a sığar" yalnızca bir X gönderisi | [gönderi](https://x.com/Stefan_3D_AI/status/2117523359588376881) (arama özeti, doğrulanmadı) |

Kişisel kullanımda NC lisanslar (DA3-Giant, MASt3R, RMBG) engel değil; uygulama bir gün dağıtılırsa sorun olur. Manifest'te lisans alanı tutulmalı.

### 6.1 Çoklu fotoğraf tek fotoğrafa göre ne kazandırır?

- **Kanıtlı**: Fotogrametri nesnenin her tarafını ölçer; üretici modeller görünmeyen yüzü uydurur (Hunyuan Mac portunda "altı hiçbir kamerada görünmeyen koltuk" örneği gibi, tek görünümde hata kaynağı). **Metrik ölçek ise fotogrametride de kendiliğinden gelmez**: ölçek çubuğu, bilinen mesafe veya ek sensör gerekir. Kontrollü deneylerde Metashape + ölçek çubuklarıyla ~0,1 mm RMSE raporlanmış (yapı laboratuvarı testi, baskılı parça değil) ([ISPRS](https://isprs-archives.copernicus.org/articles/XLVIII-2-W7-2024/121/2024/isprs-archives-XLVIII-2-W7-2024-121-2024.pdf), arama özeti). Başka bir çalışmada COLMAP mezo ölçekte yükseklikleri sistematik küçük buldu ve yaklaşık 2,65 katsayısıyla yeniden ölçeklenmesi gerekti ([arXiv 2012.06044](https://arxiv.org/pdf/2012.06044)); bu çok özel (µm düzeyi) bir deney, genelleştirmeyin.
- **[Çıkarım]**: Çoklu fotoğraf + bilinen bir ölçek referansı (cetvel/madeni para/ArUco) → tek fotoğraftan üretimdeki "ölçü uydurma" sorununu büyük ölçüde çözer; ama doku zayıf/parlak/saydam nesnelerde fotogrametri genellikle zorlanır (bu sayfalarda ölçülmedi, genel bilgi).
- **Mac 16 GB'ta en pratik**: Apple Object Capture (yerel, ücretsiz, CUDA'sız) → mesh → ölçek referansıyla tekdüze ölçekleme → 02'deki doğrulama hattı. Küçük bir Swift CLI gerekir. Alternatif: COLMAP + OpenSplat (Metal) → splat'tan mesh çıkarma ek iş (bu araştırmada doğrulanmadı). NVIDIA işçide: COLMAP/Meshroom tam hat.
- Çoklu fotoğrafı üretici modellere de verebilirsiniz (Hunyuan 2mv: 4 görünüm; Pixal3D çok görünümlü çıkarım kodu 2026-09): arka yüz uydurma azalır, ama ölçü yine tahmindir.

---

## 7. Soru 6: Kademeli öneri

### Kademe A — "Bugün bu makinede" (Mac mini M4, 16 GB)

- **Birincil kalite yolu**: uzak işçi (kendi NVIDIA PC'si ya da kiralık A6000/L40S 48 GB; TRELLIS.2 1024³, ikincil Hunyuan 2.1 şekil). Beklenen: üretim başına saniyeler–bir iki dakika (H100'de 17 sn; tüketici/A6000 süresi ölçülmedi), kalite "açık modellerin en iyisi", Meshy/Tripo'dan bir miktar geride **[Çıkarım]**. Risk: işçi kurulumu/CUDA bağımlılıkları, DINOv3 erişim onayı, kiralık GPU soğuk başlangıcı.
- **Yerel taslak**: MLX geometri (trellis2mlx 512 veya Hunyuan 2.1 şekil MLX, octree 256). Beklenen: **dakikalar ile ~20+ dk** (ölçülmüş en yakın: M2 Pro 16 GB'ta 21 dk; base M4 bunun üstünde olabilir), dokusuz, delik riski, çökme riski. Risk: tek-kişilik portlar; 1024 hattı 16 GB'ta büyük olasılıkla yetmez.
- **Çoklu fotoğraf varsa**: Apple Object Capture + ölçek referansı. Süre ve kalite bu araştırmada ölçülmedi.
- **Mekanik parça**: CAD yolu (kod-CAD + VLM + maske IoU döngüsü); gerçek kazanç ölçüleri kullanıcıdan almakla gelir.
- Ücretsiz Space'ler yalnız yedek (günde 2–5 dk GPU kotası).

### Kademe B — "Daha güçlü donanımla"

- **NVIDIA ≥24 GB (Win/Linux)**: yerel TRELLIS.2 1024³ (+ gerekirse 1536³), Hunyuan 2.1, Direct3D-S2 1024; fotogrametri için COLMAP/Meshroom tam hat.
- **Mac ≥64 GB**: trellis2mlx 1024 kademeli, Pixal3D-MLX 1024 (21 dk, M4 Max); hâlâ NVIDIA'dan yavaş.
- Beklenen kalite: açık modellerin tavanı; süre: saniyeler (NVIDIA) – dakikalar (Mac).

### Kademe C — "İleride"

- İzlenecekler: Meshy T2 ağırlıkları (şu an yok), Hunyuan 3.x açık ağırlık (doğrulanamadı), TRELLIS.2 eğitim kodu, Pixal3D çok görünümlü, GGUF/nicemleme ölçümleri, Mac portlarının birleşmesi (Metal çekirdekler), cadrille/CADReasoner tipi modellerin gerçek fotoğrafla doğrulanması.
- Belki: alan-özel LoRA (kanıt yok), CAD yolunu gerçek fotoğraf veri setiyle ölçmek.

### 7.1 Ortak sağlayıcı arayüzü

02 raporundaki `ImageTo3DProvider` arayüzü yeterli iskelet; yerel/uzak işçi için şu alanlar **eklenmeli** **[Çıkarım]**:
- `runtime`: `cuda | mlx | mps | cpu | remote | api`
- `hardwareRequirements`: `minVramGb`, `minUnifiedMemGb`, `diskGb`, `measuredOn[]` (çip, bellek, kaynak URL, tarih)
- `deviceProbe()` ve `isAvailable(reason)` (neden devre dışı: bellek, lisans bölgesi, kapılı ağırlık)
- `weights`: kaynak, sürüm/commit, kapılı mı, indirildi mi, SHA-256
- `license`: bölge kısıtı, NC, çıktıyla eğitim yasağı, atıf
- `qualityKnobs`: `resolution (512/1024/1536)`, `steps`, `octreeRes`, `faceTarget`, `holeFill` (normalize + `providerOptions`)
- `outputs`: `geometryOnly: true` varsayılan; doku isteğe bağlı
- `estimateTime(req, hw)`: ölçülmüş tablolardan, bilinmiyorsa `unknown` (uydurma yok)
- `jobTransport`: `inproc | localhttp | remotehttp` ve `resume/checkpoint`
- Hata sınıfları: `OOM`, `MetalCommandBufferError`, `GatedWeightsMissing`, `LicenseRegionBlocked`, `QuotaExceeded`
- Her sonuçta `scaleIsEstimated: true`, `source: single|multi|photogrammetry|cad`, 02'deki doğrulama hattı çıktısı.
- Sağlayıcı sınıfları: `LocalMlxProvider`, `LocalCudaProvider`, `RemoteWorkerProvider`, `HfSpaceProvider`, `CommercialApiProvider` (Meshy/Tripo/fal), `PhotogrammetryProvider` (Object Capture/COLMAP), `CadCodeProvider` (VLM → kod-CAD, farklı girdi/çıktı sözleşmesi: parametre listesi + doğrulama raporu).

---

## 8. Belirsizlikler ve boşluklar

1. **Base M4 16 GB üzerinde ölçülmüş hiçbir sonuç yok** (süre veya bellek). En yakınlar M2 Pro 16 GB (trellis2mlx), M1 16 GB (geometri, takasla), M4 Pro 24 GB, M3 Ultra, M4 Max.
2. Hunyuan3D-2 / 2mini'nin 16 GB Mac'te MPS ile çalıştığına dair doğrudan kanıt **bulunamadı**; yalnızca M2 Pro/Air'da mv-turbo çalıştı (RAM bilinmiyor).
3. Hunyuan 2.1 MLX INT8/INT4 "16 GB" satırı README tablosu; nicemleme kalite ölçümü yok.
4. Pixal3D-MLX 512'nin 16 GB'a sığması bir iddia.
5. Meshy/Tripo/Rodin eğitim verisi, hesaplama, tam mimari: kapalı. Tripo resmi 3.0 blogu 403 verdi; Tripo 3.0 = TripoSF tabanlı bilgisi ikincil kaynak. Rodin Gen-2 "10B/BANG" pazarlama düzeyi.
6. Bağımsız, sayısal kalite kıyası (açık ↔ ticari) yok; 3D Arena sıralaması okunamadı.
7. Hunyuan 3.x'in açık ağırlığı: doğrulanamadı; "3.6" gibi yeni sürümler bu araştırmada birincil kaynakla görülmedi.
8. Fotoğraf → CAD için gerçek fotoğrafla ölçülmüş açık sistem yok; farklılaşabilir silüet optimizasyonlu fotoğraf→parametrik CAD makalesi bulunamadı (arama kapsamlı değil).
9. CAD-Recode ve birçok CAD makalesinin sayıları özet düzeyinde; CADReasoner/GACO/GIFT için kod bulunamadı.
10. Object Capture'ın metrik ölçeği, COLMAP yoğun yeniden kurma gereksinimleri ve Apple Silicon üzerindeki gerçek süre/bellek: doğrulanamadı. SAM 3/VGGT/DA3 MPS desteği: doğrulanamadı (README'lerde yok).
11. TRELLIS.2 GGUF'lar için düşük VRAM sayıları bulunamadı; Mac'te çalıştığına dair kanıt yok.
12. COLMAP/OpenSplat gibi araçların lisans uyumu (AGPL-3.0) uygulama dağıtımı için ayrıca incelenmeli.
13. Tüm GitHub yıldız/yorum/issue bilgileri 2026-12-01 anlık görüntüsü; bu portlar günlük değişebilir.
14. RunPod/Modal fiyatları 2026-12-01'de okundu ve değişkendir; fal fiyatı sayfadan okundu, kalıcılığı belirsiz.

---

## 9. Kaynaklar

Mimari ve ölçek
- https://arxiv.org/abs/2607.28675 ; https://huggingface.co/papers/2607.28675.md ; https://github.com/meshy-dev/meshy-t2
- https://arxiv.org/abs/2503.21732 (TripoSF) ; https://arxiv.org/abs/2502.06608 ; https://arxiv.org/html/2502.06608 (TripoSG)
- https://arxiv.org/abs/2406.13897 (CLAY) ; https://runware.ai/docs/models/hyper3d-rodin-gen-2.md
- https://arxiv.org/html/2501.12202v3 ; https://arxiv.org/html/2506.15442 (Hunyuan3D 2.0/2.1)
- https://arxiv.org/abs/2412.01506 ; https://arxiv.org/abs/2512.14692 (TRELLIS, TRELLIS.2)
- https://arxiv.org/abs/2505.07747 (Step1X-3D) ; https://arxiv.org/html/2505.17412 (Direct3D-S2)
- https://www.aiwiki.ai/wiki/meshy_6 ; https://gamesbeat.com/tripo-3-0-makes-it-easy-to-generate-ai-3d-content/ ; https://www.gizmochina.com/2025/09/17/tencent-hunyuan-3d-3-0-launched/ ; https://app.cinevva.com/guides/ai-3d-model-generation-timeline-2026

Açık modeller ve portlar
- https://github.com/microsoft/TRELLIS.2 ; https://github.com/shivampkumar/trellis-mac ; https://github.com/shivampkumar/trellis-mac/issues/5 ; https://hn.svelte.dev/item/47828896 ; https://lilting.ch/en/articles/trellis2-m1-max-hands-on
- https://github.com/lyonsno/trellis2mlx ; https://github.com/gtrg55/trellis2-mlx ; https://github.com/lyonsno/pixal3d-mlx ; https://github.com/appautomaton/mlx-spatial
- https://github.com/Tencent-Hunyuan/Hunyuan3D-2 ; https://huggingface.co/tencent/Hunyuan3D-2mini ; https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1 ; https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1/pull/105
- https://huggingface.co/AgenticVibes/hy3dmlx-shape-v2.1 ; https://github.com/dgrauet/Hunyuan3D-2.1-mlx ; https://huggingface.co/dgrauet/hunyuan3d-2.1-mlx ; https://raw.githubusercontent.com/VladimirTalyzin/hunyuan3d-2.1-mac/main/README.md ; https://zenn.dev/renue/articles/144cd47fbe9d7a
- https://github.com/VAST-AI-Research/TripoSG ; https://github.com/VAST-AI-Research/TripoSG/pull/44 ; https://github.com/stepfun-ai/Step1X-3D ; https://github.com/DreamTechAI/Direct3D-S2 ; https://github.com/Stability-AI/stable-fast-3d ; https://raw.githubusercontent.com/Stability-AI/stable-fast-3d/main/LICENSE.md ; https://github.com/VAST-AI-Research/TripoSR ; https://github.com/TencentARC/InstantMesh ; https://github.com/TencentARC/Pixal3D
- https://huggingface.co/devin-lai/Hi3Dv1.0-mlx ; https://github.com/199-biotechnologies/ultrashape-mac
- https://github.com/lightningpixel/modly ; https://github.com/lightningpixel/modly-hunyuan3d-mini-extension ; https://huggingface.co/Aero-Ex/Trellis2-GGUF/discussions/1 ; https://github.com/JanskNeh/ComfyUI-Trellis2-GGUF ; https://github.com/visualbruno/ComfyUI-Trellis2
- https://www.apple.com/au/mac-mini/specs

Barındırma, maliyet
- https://huggingface.co/docs/hub/spaces-zerogpu ; https://huggingface.co/spaces/microsoft/TRELLIS.2 ; https://huggingface.co/spaces/tencent/Hunyuan3D-2.1 ; https://www.gradio.app/guides/getting-started-with-the-python-client ; https://huggingface.co/terms-of-service
- https://www.runpod.io/pricing ; https://modal.com/pricing ; https://fal.ai/models/fal-ai/trellis-2

CAD ve "anlama"
- https://arxiv.org/html/2505.22914v3 ; https://github.com/col14m/cadrille ; https://arxiv.org/abs/2412.14042 ; https://github.com/filaPro/cad-recode ; https://arxiv.org/abs/2603.29847 ; https://arxiv.org/html/2610.04262 ; https://arxiv.org/abs/2510.17157 ; https://arxiv.org/abs/2603.27448 ; https://arxiv.org/html/2410.05340v2 ; https://arxiv.org/abs/2603.26512 ; https://arxiv.org/abs/2606.11152 ; https://github.com/primitiveanything/primitiveanything ; https://arxiv.org/pdf/2409.01421
- https://arxiv.org/html/2506.18787 (3D Arena)

Yardımcı modeller ve fotogrametri
- https://github.com/danielgatis/rembg ; https://github.com/facebookresearch/sam3 ; https://github.com/facebookresearch/sam-3d-objects ; https://github.com/ByteDance-Seed/Depth-Anything-3 ; https://github.com/prs-eth/Marigold ; https://github.com/facebookresearch/vggt ; https://github.com/naver/mast3r
- https://colmap.github.io/install.html ; https://github.com/alicevision/Meshroom ; https://github.com/philippremy/MTL-AliceVision ; https://meshroom-manual.readthedocs.io/en/latest/faq/needs-cuda/needs-cuda.html ; https://github.com/pierotofy/OpenSplat
- https://developer.apple.com/documentation/realitykit/creating-3d-objects-from-photographs.md
- https://isprs-archives.copernicus.org/articles/XLVIII-2-W7-2024/121/2024/isprs-archives-XLVIII-2-W7-2024-121-2024.pdf ; https://arxiv.org/pdf/2012.06044

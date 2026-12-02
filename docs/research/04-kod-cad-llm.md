# 04 — Kod-CAD çekirdeği ve LLM ile CAD üretimi: derin araştırma

Tarih: 2026-12-01. Kapsam: cadai-maker geometri üretim katmanının hangi çekirdek üstüne kurulacağı.

Okuma notu: Her iddianın yanında kaynak var. "Doğrulanamadı" yazan yerlerde birincil kaynağı açıp teyit edemedim. "Çıkarım" yazan yerler kaynaklardan benim vardığım sonuçtur, ölçülmüş bulgu değildir. Sürüm ve yıldız sayıları 2026-12-01 tarihinde GitHub ve PyPI API'lerinden alındı.

---

## 1. Kısa cevap

Birincil çekirdek olarak **build123d** (OCCT tabanlı B-rep, Apache-2.0, `pip` ile kurulur) öneriyorum. Araç yüzeyi tek bir "kod çalıştır" aracı ile az sayıda ölçüm, doğrulama ve render aracından oluşmalı. Mevcut MCP ile sürülen GUI CAD uygulaması ikinci bir arka uç olarak kalmalı: kullanıcının izlediği, feature timeline'ı olan, elle düzenlenebilir model orada tutulur.

Bu seçimin kanıtı güçlü ama tek yönlü değil. Açık CAD kıyaslaması CADGenBench'in üst sıralarında aracını açıklayan girişlerin hepsi build123d kullanıyor ve ölçüm araçları eklemek aynı modelde skoru belirgin yükseltiyor. Buna karşılık OpenSCAD, birkaç ölçümde daha az "çalışmayan kod" üretiyor; ancak STEP veremiyor, fillet/shell'i yok ve hataları sessiz. En büyük kazanç dil seçiminden değil, sayısal doğrulama döngüsünden geliyor.

---

## 2. Kod-CAD çekirdekleri kıyası

### 2.1 Özet tablo

| Çekirdek | Temsil | STEP / 3MF / STL | Fillet, chamfer, shell | Kurulum (macOS) | Lisans | Canlılık (2026-12-01) |
|---|---|---|---|---|---|---|
| build123d | B-rep (OCCT, OCP üzerinden) | Var / var (Mesher) / var | Var; OCCT çekirdeği zor kenarlarda reddedebilir | `pip install build123d`, Python 3.11–3.14 | Apache-2.0 | v0.13.0 (2026-09-21), 3.9k yıldız, son push 2026-11-30 |
| CadQuery | B-rep (OCCT, OCP) | Var / var / var | Var; aynı çekirdek, aynı sınırlar | `pip install cadquery`; README conda'yı "daha iyi desteklenen" yol sayıyor | Apache-2.0 | v2.8.0 (2026-06-20), 6.2k yıldız, son push 2026-11-30 |
| OpenSCAD | Mesh CSG (Manifold arka ucu seçilebilir) | STEP yok / 3MF var (doğrulama kısmi) / var | Yerleşik fillet ve shell yok (çıkarım; kitaplıklarla taklit edilir) | DMG; kararlı sürüm hâlâ 2021.01 | GPL (doğrulanamadı: sayfa adını vermiyor) | 2026.11-RC0 ön sürüm (2026-11-07), 10.8k yıldız |
| manifold3d | Mesh (garantili manifold boolean) | STEP yok / 3MF önerilen / STL önerilmiyor | Fillet yok (çıkarım) | `pip install manifold3d`, arm64 wheel var | Apache-2.0 | v3.5.5 (2026-11-13), 2.5k yıldız |
| FreeCAD Python | B-rep (OCCT) + feature ağacı | Var / var / var | Var | Uygulama kurulumu; `pip` yolu doğrulanamadı | LGPL (doğrulanamadı) | 1.1 (2026-03-24), 1.1.1 bakım sürümü |
| Replicad | B-rep (OpenCascade, JS/WASM) | STEP ve STL var; 3MF doğrulanamadı | Var (doğrulanamadı) | npm | MIT | 727 yıldız, 507 commit; sürüm tarihi doğrulanamadı |
| JSCAD | Mesh CSG (JS) | STEP yok / 3MF var / var | Sınırlı (doğrulanamadı) | npm | MIT | 3.3k yıldız; gönüllü bakım |
| Zoo KCL | B-rep, bulut motoru | Doğrulanamadı | Doğrulanamadı | Uygulama + internet zorunlu | Uygulama MIT, motor kapalı | 1.4k yıldız |
| Fornjot | B-rep (deneysel, Rust) | — | Yok | — | 0BSD | Kapatıldı, depo arşivlendi |

Kaynaklar: [build123d GitHub](https://github.com/gumyr/build123d), [build123d PyPI](https://pypi.org/project/build123d/), [build123d içe/dışa aktarma](https://build123d.readthedocs.io/en/stable/import_export.html), [CadQuery GitHub](https://github.com/CadQuery/cadquery), [OpenSCAD GitHub](https://github.com/openscad/openscad), [OpenSCAD sürümleri](https://github.com/openscad/openscad/releases), [Manifold GitHub](https://github.com/elalish/manifold), [manifold3d PyPI](https://pypi.org/project/manifold3d/), [FreeCAD 1.1 duyurusu](https://blog.freecad.org/2026/03/25/freecad-version-1-1-released/), [Replicad](https://github.com/sgenoud/replicad), [JSCAD](https://github.com/jscad/OpenJSCAD.org), [Zoo modeling-app](https://github.com/KittyCAD/modeling-app), [Zoo SSS](https://zoo.dev/docs/faq), [Fornjot](https://github.com/hannobraun/fornjot).

### 2.2 Çekirdek bazında notlar

**build123d**
- Dışa aktarma: STEP, BREP, STL, 3MF (`Mesher`), glTF, OBJ, DXF, SVG. `Mesher` 3MF'e etiket, renk ve meta veri yazıyor; üreten betiği dosyaya gömebiliyor. Kaynak: [içe/dışa aktarma dokümanı](https://build123d.readthedocs.io/en/stable/import_export.html).
- Kurulum: macOS arm64 için `cadquery-ocp` 8.0.1.1.0 wheel'leri PyPI'da mevcut (cp311 ve üstü). Kaynak: [cadquery-ocp PyPI](https://pypi.org/project/cadquery-ocp/). Sürüm numarasından OCCT 8.0.x kullandığı sonucunu çıkarıyorum (çıkarım).
- Risk: hâlâ 0.x sürümünde, API değişebilir; 204 açık konu var. LLM'lerin en sık hatası var olmayan ad ve parametre uydurmak (bkz. 3.2).

**CadQuery**
- En büyük akademik veri tabanı burada: Text2CAD-Bench, BenchCAD, CADBench, CAD-Recode, CAD-Coder, CADPrompt hepsi CadQuery üretiyor (bkz. 3. bölüm).
- Kurulumda çelişki var: README pip için "Python 3.9–3.12" diyor, PyPI meta verisi `>=3.11` diyor. Kaynaklar: [README](https://github.com/CadQuery/cadquery), [PyPI](https://pypi.org/project/cadquery/). PyPI meta verisi 2.8.0 sürümüne ait olduğu için onu güncel kabul ediyorum.
- Akıcı zincirdeki gizli yığın (workplane stack) hata kaynağı olarak anılıyor. Kaynak: [Forgent3D karşılaştırması](https://www.forgent3d.com/en/blog/ai-cad-languages) (satıcı blogu, build123d tabanlı ürün sahibi).

**OpenSCAD**
- Kararlı sürüm 2021.01; GitHub'da "Latest" rozeti hâlâ onda. 2026.11-RC0 ön sürüm olarak çıktı ama sürüm notu yok; Manifold'un varsayılan olup olmadığını doğrulayamadım. Kaynak: [sürümler sayfası](https://github.com/openscad/openscad/releases).
- Hata davranışı: bir saha denemesinde Manifold arka ucu, 4 manifold olmayan kenar ve 60 sıfır alanlı üçgen içeren bir STL için "Status: NoError" verdi. Kaynak: [ModelRift](https://modelrift.com/blog/cadquery-vs-openscad/) (satıcı blogu, tek ajan/hücre).
- Kod içinde ölçüm yapılamıyor, STEP yok. Kaynak: [Forgent3D](https://www.forgent3d.com/en/blog/ai-cad-languages).

**manifold3d**
- Hedefi "uyarısız, kenar durumu olmadan garantili manifold çıktı". Blender, Godot, OpenSCAD, trimesh kullanıyor. Kaynak: [Manifold GitHub](https://github.com/elalish/manifold).
- cadai-maker için rolü birincil çekirdek değil, baskı öncesi mesh doğrulama ve onarım katmanı (çıkarım).

**FreeCAD Python**
- Parametric CAD Bench v3 ajanları sabitlenmiş FreeCAD 1.1.0 ortamında çalıştırıyor ve yerel `.FCStd` dosyası istiyor; en iyi sistem genel %61.03. Kaynak: [arXiv 2611.02659](https://arxiv.org/abs/2611.02659).
- Query2CAD de FreeCAD makrosu üretiyor. Kaynak: [arXiv 2406.00144](https://arxiv.org/html/2406.00144v1).
- Ağır kurulum ve uzun API nedeniyle birincil çekirdek olarak önermiyorum (çıkarım).

**Zoo KCL**
- Geometri motoru açık kaynak değil ve bulutta çalışıyor; modelleme için internet zorunlu. Kaynak: [Zoo SSS](https://zoo.dev/docs/faq), [modeling-app README](https://github.com/KittyCAD/modeling-app). "Yıllarca dayansın, yerelde çalışsın" hedefiyle çelişiyor.

**Fornjot**
- README: "This project has been shut down. Its goals were never reached." Kaynak: [Fornjot](https://github.com/hannobraun/fornjot). Aday değil.

### 2.3 Fillet, chamfer, shell sağlamlığı

Sistematik, hakemli bir sağlamlık kıyaslaması bulamadım. Elimdeki kanıt:

- GrandpaCAD denemesinde (19 senaryo, senaryo başına tek deneme) build123d hatalarının yaklaşık üçte biri çekirdeğin geometriyi reddetmesiydi (`StdFail_NotDone`, `ValueError`); CadQuery'de 27 hatanın 7'si fillet kaynaklıydı. Kaynak: [GrandpaCAD](https://grandpacad.com/en/blog/openscad-vs-cadquery-vs-build123d).
- ModelRift'te CadQuery `.fillet(3.0)` çağrısı "BRep_API: command not done" verdi ve ajanın ikiye bölerek teşhis etmesi gerekti. Kaynak: [ModelRift](https://modelrift.com/blog/cadquery-vs-openscad/).
- BenchCAD'de GPT-5.3 fillet işlemini hiç geri çağıramadı (recall 0.0; thinking ile 12.0), chamfer 8.6. Bu çekirdek değil model zayıflığı. Kaynak: [arXiv 2605.10865](https://arxiv.org/html/2605.10865).
- Text2CAD-Bench'te çalıştırma hataları sweep, loft, shell gibi ileri işlemlerde yoğunlaşıyor. Kaynak: [arXiv 2605.18430](https://arxiv.org/html/2605.18430v1).

Sonuç (çıkarım): build123d ve CadQuery aynı OCCT çekirdeğini paylaştığı için fillet sağlamlığı aynı. Fark hata mesajında değil, hatanın yakalanmasında: B-rep çekirdek "yüksek sesle ve erken" başarısız oluyor, mesh çekirdek "sessiz ve geç".

---

## 3. LLM ile CAD üretimi literatürü

### 3.1 Görsel geri bildirim ne kadar kazandırıyor?

| Çalışma | Düzen | Ölçülen etki |
|---|---|---|
| CADCodeVerify (ICLR 2025), CADPrompt, 200 nesne, CadQuery | GPT-4 few-shot; 4 görünüm (0/90/180/270°); 2 tur | Nokta bulutu mesafesi 0.155 → 0.127; derleme oranı %96.0 → %96.5 |
| Aynı çalışma, ablasyon (100 örnek) | Görselsiz düzeltme ile kıyas | Üretilen 0.156; görselsiz 0.153; CADCodeVerify 0.126 |
| Aynı çalışma, geometrik çözücü (gerçek modele erişimli) | Üst sınır | 0.103 |
| Query2CAD, FreeCAD, 57 sorgu | GPT-4 Turbo, 3 tur | Başarı %53.6 → %73.2 → %76.7 → %76.7 |
| 3D-PreMise, Blender, 57 örnek | GPT-4 | En iyi Pass@1 %17.5; görsel düzeltme yalnızca nitel |
| CADDesigner, 200 model | Claude-4-Sonnet + Gemini-2.5-Flash; 6 görünüm | Görsel araçsız IoU 0.2522 → tam 0.3041; CD ise 0.1192 → 0.1236 (kötüleşti) |
| EvoCAD, CADPrompt | GPT-4o, evrimsel arama | Topoloji doğruluğu %80.5 (CADCodeVerify) → %87.2 |
| CRAFT, OpenSCAD/NopSCADlib | 6 ortografik görünüm, 512×512 | Çok görünümü çıkarınca F1 0.2530 → 0.1907; "Direct + VLM", "Direct + repair"den kötü |

Kaynaklar: [CADCodeVerify](https://arxiv.org/html/2410.05340v2), [Query2CAD](https://arxiv.org/html/2406.00144v1), [3D-PreMise](https://ar5iv.labs.arxiv.org/html/2401.06437), [CADDesigner](https://arxiv.org/html/2508.01031), [EvoCAD](https://arxiv.org/html/2510.11631), [CRAFT](https://arxiv.org/html/2611.00076).

Yorum:
- Görsel geri bildirim ölçülebilir ama mütevazı bir kazanç sağlıyor. CADCodeVerify'da GPT-4 few-shot için mesafe azalması yaklaşık %18 (0.155 → 0.127, benim hesabım); makalenin özetindeki %7.30 rakamı farklı bir ortalamaya ait.
- Sayısal geri bildirim görselden güçlü: gerçek modele erişen geometrik çözücü 0.103'e iniyor, görsel yöntem 0.127'de kalıyor. Kullanıcı senaryosunda gerçek model yok, ama "belirtilen ölçülerle karşılaştır" aynı sınıftan bir sinyal (çıkarım).
- Kazanç ilk turda toplanıyor. Query2CAD'de üçüncü tur hiçbir şey eklemedi; CADCodeVerify ikinci turdan sonra iyileşme görmedi.
- 3D-PreMise uyarıları: GPT-4 görselden anlaşılan sağduyu hatalarına duyarsız ve görsel geri bildirime yanıt verirken çelişkili ifadeler uydurabiliyor.
- CRAFT'ta eşit hesaplama bütçesinde görsel düzeltme, hata mesajıyla onarımdan kötü çıktı. Görseli sayısal kontrolün yerine değil, yanına koymak gerekiyor.

### 3.2 Hangi dilde modeller daha başarılı?

Üç dili aynı koşulda karşılaştıran hakemli bir çalışma bulamadım. Parçalı kanıt:

**Akademik**
- CADDesigner (200 model, Claude-4-Sonnet): build123d Pass@1 0.59, başarı %96.0, gecikme 363 sn; CadQuery Pass@1 0.50, başarı %87.5, 541 sn. Geometrik doğrulukta CadQuery IoU'da biraz önde (0.2827'ye karşı 0.2617), CD'de build123d önde (0.1570'e karşı 0.1818). Kaynak: [arXiv 2508.01031](https://arxiv.org/html/2508.01031).
- P3D-Bench (görselden 3B, geçerlilik / geometri puanı): Claude Opus 4.6 için CadQuery 0.926 / 0.497, OpenSCAD 1.000 / 0.536. GPT-5.5 için 0.937 / 0.524 ve 1.000 / 0.567. Makale "OpenSCAD is the strongest format" diyor. build123d test edilmemiş. Kaynak: [arXiv 2606.11152](https://arxiv.org/html/2606.11152v2).
- Text2CAD-Bench: CadQuery kodu komut dizilerinden belirgin iyi; DeepSeek-V3.2'nin geçersizlik oranı komut dizisiyle %13.3'ten %67.3'e çıkıyor. Kaynak: [arXiv 2605.18430](https://arxiv.org/html/2605.18430v1).
- CADIR makalesinde build123d 0.985, CadQuery 0.915 çalıştırma başarısı bildirildiği arama özetinde geçiyor; özet sayfasında bu rakamlar yok, **doğrulanamadı**. Kaynak: [arXiv 2608.00891](https://arxiv.org/abs/2608.00891).

**Saha denemeleri (küçük örneklem, satıcı blogları)**
- GrandpaCAD, başarısız derleme sayısı (19 senaryo, tek deneme): Gemini 3.5 Flash'ta OpenSCAD 7, CadQuery 21 ve 27, build123d 28 ve 30. Claude Opus 5.5'te OpenSCAD 7, build123d 6. GPT-6.1 Sol'da OpenSCAD 0, build123d 2; isteğe uyum puanı OpenSCAD 0.66, build123d 0.72; build123d %40 daha pahalı ve %26 daha yavaş. Yazar 0.72'ye karşı 0.66'yı "ipucu, sonuç değil" diye niteliyor. Kaynak: [GrandpaCAD](https://grandpacad.com/en/blog/openscad-vs-cadquery-vs-build123d).
- ModelRift (Claude Opus 5, 3 görev): aracın verdiği hata OpenSCAD 2, CadQuery 5; sessiz yanlış geometri OpenSCAD 5, CadQuery 4. Yeniden hesaplama OpenSCAD 12–43 ms, CadQuery 1.56–1.95 sn. Kaynak: [ModelRift](https://modelrift.com/blog/cadquery-vs-openscad/).
- makerbench (tek kolay görev, 3 tohum): OpenSCAD 1.000, CadQuery 0.778, build123d 0.556; yazar "CAD sistemleri hakkında hüküm değil" diyor. Kaynak: [makerbench PR 864](https://github.com/tonykoop/makerbench-hwe/pull/864).

**CADGenBench (teknik resimden parça üretme ve STEP düzenleme)**
- Araçtan bağımsız; `output.step` isteyen her şeyi kabul ediyor. Referans üretici varsayılan olarak build123d yazıyor. Geçerlilik başarısız olursa diğer puanlar sıfırlanıyor. Kaynak: [huggingface/cadgenbench](https://github.com/huggingface/cadgenbench).
- Üçüncü taraf ayna (2026-11-27 görüntüsü): build123d-mcp 0.3.85 + Claude Opus 5.5 %86.9; aynı ailede araçsız temel düzenek Claude Opus 5 max %36.1, build123d-mcp ile %59.6. Kaynak: [BenchLM aynası](https://benchlm.ai/md/benchmarks/cadgenbenchgeneration.md). Resmi liderlik tablosuna karşı **doğrulanamadı**; farklı toplayıcılar farklı ölçek gösteriyor.
- build123d-mcp'nin kendi beyanı (Haziran 2026): aynı modelle skor 0.360 → 0.457, geçerlilik %88 → %100. Kaynak: [build123d-mcp PyPI](https://pypi.org/project/build123d-mcp/).
- Uyarı: görevler herkese açık ve birkaç satır aynı yazarın kendi aracını yinelemesinden geliyor; tekrar çalıştırmalarda 16 puanlık oynama bildirilmiş. Kaynak: [Forgent3D](https://www.forgent3d.com/en/blog/ai-cad-languages).

**Yorum (çıkarım)**
- Ucuz modellerde OpenSCAD açık farkla daha az kırılıyor. Güçlü modellerde fark kapanıyor.
- "Çalışan kod" ile "doğru parça" farklı şeyler. BenchCAD'de Claude Opus 4.7 kodu %94.0 çalıştırıyor ama IoU 0.274. Kaynak: [arXiv 2605.10865](https://arxiv.org/html/2605.10865).
- build123d'nin hatalarının üçte biri uydurma ad/parametre; bu güncel API özeti vererek azalıyor (GrandpaCAD'de 28–30'dan 22'ye, düzenek düzeltmeleriyle 12–15'e).

### 3.3 İnce ayarlı modeller (bağlam için)

- CAD-Recode (ICCV 2025, nokta bulutundan CadQuery): DeepCAD'de ortalama CD 0.30, IoU %92.0, geçersizlik %0.4; gerçek taramalarda (CC3D) IoU %74.2. Kaynak: [arXiv 2412.14042](https://arxiv.org/html/2412.14042v2).
- Text-to-CadQuery: yaklaşık 170.000 metin–kod çifti; Qwen2.5-3B'de geçersizlik %6.5, Gemini değerlendirmesi %69.30. Kaynak: [arXiv 2505.06507](https://arxiv.org/html/2505.06507v1).
- CAD-Coder: ortalama CD 6.54, geçersizlik %1.45. İnce ayarsız genel modeller aynı testte çok kötü: GPT-4o geçersizlik %93.00, Claude-3.7-Sonnet %47.03. Kaynak: [arXiv 2505.19713](https://arxiv.org/html/2505.19713v3). Bu rakamlar 2025 modellerine ait; güncel modeller için 3.2'ye bakın.
- ProCAD (ICML 2026): Claude Sonnet 4.5 tek başına geçersizlik %14.6, ortalama CD 7.80; netleştirici ajanla %2.3 ve 2.69. Kaynak: [arXiv 2602.03045](https://arxiv.org/html/2602.03045v1).

---

## 4. Geri bildirim döngüsü tasarımı

### 4.1 Önerilen sıra

1. **Çalıştır.** Hata olursa başarısız satırı ve istisna metnini döndür.
2. **Geçerlilik.** Tek katı mı, su geçirmez mi, manifold mu.
3. **Sayısal doğrulama.** Hacim, sınır kutusu, delik/silindir eksenleri ve yarıçapları, duvar kalınlığı, kesit alanları.
4. **Görsel.** Yalnızca 2 ve 3 geçtikten sonra veya biçim sorusu varsa.
5. **Düzelt.** En fazla 2 görsel tur; sonrasında kullanıcıya sor.

Dayanaklar: Query2CAD ve CADCodeVerify'da kazanç ilk 1–2 turda bitiyor (3.1). ModelRift'te 16 hatanın 9'unu araç hiç bildirmedi; CadQuery `union()` çekirdek silindiri sessizce düşürdü ve bunu `valid=True` değil hacim kontrolü yakaladı (beklenen 10323 mm³, bulunan 7065 mm³). Kaynak: [ModelRift](https://modelrift.com/blog/cadquery-vs-openscad/).

### 4.2 Görünüm sayısı ve çözünürlük

- Literatürdeki tercihler: CADCodeVerify 4 görünüm; CADDesigner 6 (dört izometrik köşe, üst, sağ); CRAFT 6 ortografik, 512×512. Görünüm sayısını değiştiren bir ablasyonu kod doğrulama bağlamında bulamadım (**doğrulanamadı**).
- En yakın kanıt Blueprint2CAD: görünüm ekledikçe erişim başarısı artıyor, en büyük katkı alt, sol ve üst görünümlerden; beşten altıya geçiş ek kazanç vermiyor. Sıfır atışlı VLM'ler çizim–render eşleştirmede yalnızca 0.52–0.67 doğruluğa ulaşıyor; Claude'da görünüme göre 0.98 (sağ) ile 0.46 (üst) arası değişiyor. Kaynaklar: [arXiv 2611.02433](https://arxiv.org/abs/2611.02433), [depo](https://github.com/alexvalgui/blueprint2cad).
- Claude görsel maliyeti: görüntü 28×28 piksellik parçalara bölünüyor, maliyet `⌈genişlik/28⌉ × ⌈yükseklik/28⌉` jeton. 1000×1000 piksel 1.296 jeton. Claude 4.7 ve sonrası uzun kenarda 2.576 piksele kadar yerel çözünürlük destekliyor (en çok 4.784 jeton); eski modellerde sınır 1.568 piksel. Kaynak: [Claude görsel dokümanı](https://platform.claude.com/docs/en/build-with-claude/vision).

Öneri (çıkarım, literatürdeki düzenlerden türetildi):
- Varsayılan: 2×2 ızgara tek görüntü (izometrik, ön, üst, sağ), yaklaşık 1024×1024, yani yaklaşık 1.370 jeton. Dört ayrı 512×512 görüntü (4 × 361 = 1.444 jeton) ile aynı maliyet, tek blok.
- İçi boş parçalarda bir kesit görünümü zorunlu. Kabuk kalınlığı ve iç özellikler dış görünümlerde görünmez.
- Alt görünüm yalnızca tabanda özellik varsa.
- Kenar çizgileri açık olmalı; ModelRift denemelerinde özellik-kenar çizimi yokken görsel kanal "dengesiz" bulunmuş.

### 4.3 Sayısal doğrulamanın görsele üstün olduğu durumlar

- **Mutlak ölçü.** BenchCAD'de aynı sorular görüntüden 0.587, koddan 0.838 doğrulukla yanıtlanıyor; boş görüntü tabanı 0.375. Yazarlar: açık programlar geometrik ve parametrik bilgiyi render'dan daha kolay çıkarılır kılıyor. Kaynak: [arXiv 2605.10865](https://arxiv.org/html/2605.10865).
- **Sessiz boolean hataları.** Kesmeyen cut, dokunmayan join. Hacim değişmediyse işlem ıskalamıştır.
- **Delik konumu ve çapı.** Silindirik yüzlerin ekseni, merkezi, yarıçapı topolojiden okunur; simetrik parçada kütle merkezi bunu göstermez.
- **Duvar kalınlığı, boşluk, çakışma.** build123d-mcp bunun için `clearance`, `interference`, `cross_sections` sunuyor. Kaynak: [build123d-mcp llms.md](https://raw.githubusercontent.com/pzfreo/build123d-mcp/main/llms.md).
- **Topoloji.** EvoCAD, Euler karakteristiğini (delik sayısı) ayrı bir ölçüt olarak kullanıyor; CADGenBench Betti sayılarını. Kaynaklar: [EvoCAD](https://arxiv.org/html/2510.11631), [cadgenbench](https://github.com/huggingface/cadgenbench).

Görselin üstün olduğu durumlar (çıkarım): yanlış yüze konmuş özellik, ters yön, eksik parça, genel oran ve "isteneni andırıyor mu" sorusu.

### 4.4 Ölçü etiketli render

Ölçü etiketli render'ın kod doğrulamayı iyileştirdiğine dair ölçüm bulamadım (**doğrulanamadı**). Blueprint2CAD'de çizime ölçü eklemek eşleştirme doğruluğunu artırmadı; Claude'da 4.5 puan düşürdü. Kaynak: [blueprint2cad deposu](https://github.com/alexvalgui/blueprint2cad). Öneri: ölçüleri görüntüye basmak yerine metin tablosu olarak döndür; etiketli çizimi kullanıcıya onay için göster.

---

## 5. Fotoğraf ve eskizden ölçü çıkarma

- **Teknik resim.** Parametric CAD Bench v3'te en iyi sistem (Claude Code + Opus 5.5) yalnızca çizimden yeniden üretimde %84.66 ortalama ödül aldı; sistemler arası aralık %8.18–%84.66. Aynı modelin bir önceki sürümü (Opus 5) %62.64. Kaynak: [arXiv 2611.02659](https://arxiv.org/html/2611.02659). Düzgün ölçülendirilmiş çizimden okuma güçlü modellerde artık kullanılabilir, ama model ve düzeneğe çok duyarlı.
- **GD&T ve yoğun semboller.** İnce ayarlı Florence-2, sıfır atışlı GPT-4o ve Claude-3.5-Sonnet'in en iyisine göre F1'de %52.40 artış, halüsinasyonda %43.15 azalma bildirdi (2024 modelleri; mutlak değerler özet sayfasında yok). Kaynak: [arXiv 2411.03707](https://arxiv.org/abs/2411.03707).
- **Render'dan oran ve sayı okuma.** En iyi model 0.587 (bkz. 4.3). Oranlar ±%5 toleransla puanlanıyor; yani modeller bu toleransı yaklaşık yarı yarıya tutturuyor.
- **Fotoğraftan mutlak ölçü.** VLM'lerin fotoğraftan milimetrik ölçü okuma hatasını ölçen bir çalışma bulamadım (**doğrulanamadı**). Tek sayısal dayanak eski bir tek-görüntü metroloji uygulaması: bilinen referans nesneyle yaklaşık ±5 mm. Kaynak: [arXiv 1609.07597](https://arxiv.org/pdf/1609.07597.pdf).
- **Referans nesne.** Kredi kartı standart ölçüsü (yaklaşık 85 × 54 mm) patent literatüründe referans olarak öneriliyor; referans görüntüde küçük kaldığında ve hedef referanstan çok büyük olduğunda hata büyüyor. Kaynak: [US9489743](https://patents.google.com/patent/US9489743). Bu ölçülmüş veri değil, patent beyanı.

**Soru sorma stratejisi**
- ProCAD veri kümesinde test istemlerinin yaklaşık %59.5'i belirsiz (1.065 eksik belirtilmiş, 404 çelişkili; toplam 2.469'un 1.469'u). Netleştirici tüm soruları tek mesajda soruyor ve yalnızca gerektiğinde soruyor. Etki: Claude Sonnet 4.5'te geçersizlik %14.6 → %2.3, ortalama CD 7.80 → 2.69. Kaynak: [arXiv 2602.03045](https://arxiv.org/html/2602.03045v1).
- "From Idea to CAD" çok ajanlı sisteminde gereksinim ajanı biçim, yön ve ölçüler yeterince belirlenene kadar soruyor. Kaynak: [arXiv 2503.04417](https://arxiv.org/pdf/2503.04417).

Öneri (çıkarım):
1. Fotoğraftan mutlak ölçü tahmin etme; oran ve topoloji çıkar, ölçüyü kullanıcıdan veya referans nesneden al.
2. Arayüz ölçülerini (vida, yuva, eşleşen parça) her zaman sor; görünüş ölçülerini varsay ve varsayımı bildir.
3. Soruları tek mesajda, en çok 3–5 adet, varsayılan değerle birlikte sor.
4. Modellemeden önce ölçü tablosunu kullanıcıya onaylat.
5. Referans nesne ölçülecek yüzle aynı düzlemde ve kameraya dik olsun; cetvel veya kumpas ölçüsü her zaman fotoğraftan üstün sayılsın.

---

## 6. Tek "kod çalıştır" aracı mı, çok sayıda ayrıntılı CAD aracı mı?

**Genel kanıt**
- Anthropic (2025-11-04): araç tanımlarını bağlama yüklemek yerine kod çalıştırmak bir iş akışını yaklaşık 150.000 jetondan 2.000'e indirdi (%98.7). Aynı yazı sandbox, kaynak sınırı ve izleme gerektirdiğini, bunun işletim yükü getirdiğini belirtiyor. Kaynak: [Anthropic mühendislik yazısı](https://www.anthropic.com/engineering/code-execution-with-mcp).
- Cloudflare (2025-09-26): modeller gerçek koda araç çağrısından çok daha fazla maruz kalmış; araç çağrısı eğitim verisi çoğunlukla sentetik. Ölçüm rakamı vermiyor. Kaynak: [Cloudflare Code Mode](https://blog.cloudflare.com/code-mode/).
- Bu rakamlar yüzlerce araçlı ve büyük ara verili senaryolardan. Birkaç on araçlı bir CAD sunucusunda tasarruf daha küçük olur (çıkarım); CAD'e özgü bir jeton kıyaslaması bulamadım (**doğrulanamadı**).

**CAD'e özgü kanıt**
- Text2CAD-Bench: kod, komut dizisinden belirgin iyi (geçersizlik %13.3 → %67.3 komut dizisinde). Komut dizisi, ayrıntılı araç çağrılarının yakın bir benzeri. Kaynak: [arXiv 2605.18430](https://arxiv.org/html/2605.18430v1).
- CADDesigner: yapılandırılmış ara dil (ECIP) 0.98 M jeton ve %100 başarı; build123d 1.35 M ve %96.0; CadQuery 1.40 M ve %87.5. Yani iyi tasarlanmış dar bir arayüz ham kütüphaneden hem ucuz hem güvenilir olabiliyor, ama Pass@1'de build123d önde (0.59'a karşı 0.46). Kaynak: [arXiv 2508.01031](https://arxiv.org/html/2508.01031).
- build123d-mcp melez bir örnek: tek `execute` + 25 civarı yardımcı araç (`measure`, `validate`, `render_view`, `clearance`, `cross_sections`, `last_error`, `repair_hints`, anlık görüntü kaydet/geri yükle). Ölçüm yardımcıları `execute` içinden de çağrılabiliyor. Kaynak: [llms.md](https://raw.githubusercontent.com/pzfreo/build123d-mcp/main/llms.md).
- blender-mcp (36.6k yıldız): merkezde `execute_blender_code`, yanında `look` ve `get_scene_info`. Kaynak: [blender-mcp](https://github.com/ahujasid/blender-mcp).
- text-to-cad: build123d üstünde, STEP öncelikli bir "skill" düzeneği; araç yerine talimat ve betik veriyor. CADGenBench aynasında Claude Opus 4.8 + bu skill %28.0, yalın model %27.4, build123d-mcp ile %31.5. Kaynaklar: [text-to-cad README](https://raw.githubusercontent.com/earthtojake/text-to-cad/main/README.md), [BenchLM aynası](https://benchlm.ai/md/benchmarks/cadgenbenchgeneration.md).

**Sonuç (çıkarım)**
- Geometri kurma: tek kod aracı. Döngü, değişken ve parametre ifadeleri kodda bedava; çok araçlı yaklaşımda her adım bir tur ve her sonuç bağlama giriyor.
- Doğrulama ve gözlem: az sayıda ayrı araç. Çıktı biçimi sabit, kısa ve modelin "çağırmayı unutması" zor.
- Mevcut GUI CAD sunucunuz zaten bu kalıba yakın: az sayıda çekirdek araç, `find_commands` ile aşamalı keşif ve hepsi-ya-da-hiç `batch`. Bu, Anthropic yazısındaki "aşamalı ifşa" ile aynı fikir.

---

## 7. Güvenlik: LLM'in ürettiği Python CAD kodunu macOS'ta çalıştırmak

| Seçenek | Yalıtım | Artı | Eksi |
|---|---|---|---|
| Süreç içi AST + içe aktarma izin listesi | Zayıf | Sıfır kurulum, hızlı | Tek başına yetersiz |
| `sandbox-exec` / Seatbelt, Anthropic `srt` ile | Orta–güçlü (çekirdek düzeyi) | Konteyner yok, yerel hız, OCP wheel'leri doğrudan çalışır | "Beta araştırma ön izlemesi"; `sandbox-exec` eski sayılıyor |
| Apple `container` | Güçlü (hafif Linux VM) | OCI uyumlu, Apple silicon'a özel | macOS 26+ ve Apple silicon şart; Linux arm64 wheel gerekir |
| Docker / OrbStack | Güçlü (VM) | Yaygın | Daemon ve VM yükü |

- build123d-mcp'nin güvenlik dokümanı süreç içi savunmayı açıkça yetersiz buluyor: izin listesi (`build123d`, `math`, `numpy`, `typing`, `collections`, `itertools`, `functools`, `copy`), AST denetimi, kısıtlı yerleşikler ve 30 saniyelik zaman aşımı var; bellek sınırı yok, zaman aşımından sonra iş parçacığı çalışmaya devam ediyor, build123d'nin kendi dosya işlevleri izin listesini aşabiliyor. Güvenilmeyen girdi için ağsız konteyner, salt okunur dosya sistemi ve her çağrıyı öldürülebilir alt süreçte çalıştırmayı öneriyor. Kaynak: [security.md](https://raw.githubusercontent.com/pzfreo/build123d-mcp/main/security.md).
- Anthropic `sandbox-runtime` (`srt`): macOS'ta dinamik Seatbelt profili; yazma varsayılan olarak her yerde yasak ve yalnızca izinli yollara açık; ağ varsayılan olarak kapalı, alan adı izin listesiyle açılıyor; MCP sunucu komutunun başına `srt` eklenerek kullanılabiliyor. Apache-2.0. Kaynak: [sandbox-runtime](https://github.com/anthropic-experimental/sandbox-runtime).
- Apple `container`: Linux konteynerlerini hafif VM olarak çalıştırıyor; macOS 26 veya üstü ve Apple silicon gerekli; Apache-2.0. Kaynak: [apple/container](https://github.com/apple/container).
- `sandbox-exec`'in yeni macOS sürümlerinde eski (deprecated) olarak belgelendiği ama çalıştığı üçüncü taraf kod notlarında geçiyor; Apple'ın birincil dokümanından **doğrulanamadı**.

Öneri (çıkarım): her `run` çağrısı ayrı, öldürülebilir bir alt süreçte; `srt` ile sarılı; ağ kapalı; yazma yalnızca iş klasörüne; duvar saati ve bellek sınırı var. Üstüne AST izin listesi ikinci katman olarak kalsın, çünkü asıl değeri güvenlik değil erken ve okunaklı hata mesajı. Tehdit modeli kötü niyetli kullanıcı değil, fotoğraf veya içe aktarılan dosya üzerinden gelen istem enjeksiyonu ve hatalı kodun diske zarar vermesi.

---

## 8. Öneri

### 8.1 Birincil çekirdek: build123d

Gerekçeler:
1. **STEP ve gerçek B-rep.** Fillet, chamfer, shell çekirdekte; çıktı başka CAD'lere düzenlenebilir gider. OpenSCAD ve Manifold bunu veremez.
2. **Kod içinde ölçüm.** Hacim, sınır kutusu, yüz/kenar topolojisi aynı Python sürecinde; doğrulama döngüsünün temeli bu.
3. **Kanıt.** CADGenBench'te aracını açıklayan üst sıra girişleri build123d; CADDesigner'da Pass@1 ve başarı oranı CadQuery'den yüksek.
4. **Kurulum ve lisans.** `pip`, arm64 wheel, Apache-2.0; bulut bağımlılığı yok.
5. **Hata görünürlüğü.** Python istisnası ve satır numarası; "yüksek sesle ve erken" başarısızlık.

Bilinen bedeller: 0.x sürüm ve API oynaklığı; uydurma API adı hatası; OpenSCAD'e göre daha yavaş yeniden hesaplama ve ucuz modellerde daha çok kırılma.

Azaltma:
- Sürümü sabitle (`build123d==0.13.0`), skill içine o sürümün kısa API özetini koy.
- Baskı çıktısından önce mesh'i manifold3d ile doğrula.
- Dayanıklılık için kaynak dosya düz Python + parametre bloğu olsun; STEP her zaman yanında arşivlensin. Kütüphane ölse bile STEP kalır.

CadQuery'yi neden seçmedim: aynı çekirdek, daha çok eğitim verisi, ama ölçülen çalıştırma başarısı daha düşük ve zincirleme yığın modeli hata üretiyor. Arayüz arkasında yedek olarak tutulabilir; ikisi de OCP nesnesi paylaştığı için geçiş ucuz (çıkarım).

### 8.2 GUI CAD uygulaması arka uç olarak: ortak `GeometryBackend`

Fikir: ajan arka uca değil, dar bir arayüze konuşur. Aynı parametre tablosu ve aynı doğrulama sözleşmesi iki arka uçta da geçerlidir.

```
GeometryBackend
  capabilities() -> {brep, timeline, live_view, section_render, ...}
  run(program, params) -> {ok, error{line, message}, bodies[]}
  measure(body?) -> {volume, bbox, area, center_of_mass, solid_count}
  topology(body?) -> {cylinders[{origin, axis, radius}], planes[], edge_count, face_count}
  validate(body?) -> {valid, watertight, manifold, issues[]}
  render(views[], size, section?) -> image
  set_parameters({name: value}) -> rebuild sonucu
  checkpoint() / restore(id)
  export(format: step|3mf|stl, path)
```

| Arayüz | build123d arka ucu | GUI CAD arka ucu (MCP) |
|---|---|---|
| `run` | Python betiğini sandbox'ta çalıştır | Hepsi-ya-da-hiç `batch`; başarısız adımı adıyla döndürür |
| `measure` | Çekirdekten doğrudan | `measure` |
| `topology` | Yüz/kenar sorguları | `body_topology` (silindir merkezi, ekseni, yarıçapı) |
| `set_parameters` | Parametre bloğunu değiştir, yeniden çalıştır | `parameters.change`, `timeline.edit` |
| `checkpoint` | Dosya anlık görüntüsü | `edit.checkpoint`, `edit.restore_checkpoint` |
| `render` | Başsız render | Görünüm penceresi veya başsız oturum |

Rol dağılımı:
- **build123d**: varsayılan üretim yolu. Hızlı, başsız, toplu, test edilebilir, sürüm kontrolüne girer.
- **GUI CAD**: kullanıcı modeli canlı izlemek, elle düzeltmek veya feature timeline istediğinde. Ayrıca çapraz doğrulayıcı: aynı parametrelerle iki arka uçta hacim ve sınır kutusu tutuyorsa güven artar.
- **Köprü**: STEP her iki yönde ortak dil. Ancak STEP feature geçmişini taşımaz; GUI'de düzenlenebilir geçmiş isteniyorsa model orada yeniden kurulmalı. CADIR makalesi tam bu sorunu (yapı grafiği ve geometrik imza eşleştirme ile arka uçlar arası düzenlenebilir geçmiş) hedefliyor. Kaynak: [arXiv 2608.00891](https://arxiv.org/abs/2608.00891).

Açık tasarım kararı: "ortak ara temsil" (parametreler + özellik listesi, iki arka uca derlenir) mi, yoksa "arka uca özgü program + ortak doğrulama sözleşmesi" mi? İkincisini öneriyorum. Ara temsil CADDesigner'da daha ucuz ve güvenilir çıktı, ama iki arka ucun ortak paydasına sıkışır ve bakım yükü getirir (çıkarım).

### 8.3 LLM'e verilecek modelleme kuralları (skill taslağı)

**Başlamadan**
1. Birim milimetre, Z yukarı; her dosyanın başında adlandırılmış parametre bloğu.
2. Eksik veya çelişkili ölçü varsa önce sor: tek mesaj, en çok 3–5 soru, her biri varsayılan değerle. Arayüz ölçülerini asla tahmin etme.
3. Fotoğraftan mutlak ölçü okuma; oran ve yerleşim çıkar, ölçüyü kullanıcıdan veya referans nesneden al.
4. Kod yazmadan önce hesapla: her aşama sonrası beklenen hacim ve sınır kutusu.

**Kurarken**
5. Küçük adımlarla kur; her özellik adlandırılmış olsun.
6. Önce 2B profil, sonra 3B; basit gövdeler için primitive.
7. Sıra: gövde → dış kenar fillet'leri → shell → iç özellikler → delikler ve duvar kesileri.
8. Fillet ve chamfer en sonda ve ayrı adımda; yarıçap en küçük komşu kenardan ve duvar kalınlığından küçük olsun. Başarısız olursa yarıçapı düşür veya kenar kümesini daralt, tüm modeli yeniden yazma.
9. Kenar ve yüz seçimini dizin numarasıyla değil geometrik ölçütle yap (konum, yön, tür).
10. Parametreye bağlı her ölçü ifade olsun; düz sayı parametreyi izlemez.
11. Yalnızca skill'deki API özetinde bulunan adları kullan; emin değilsen belgeye bak, uydurma.

**Doğrularken**
12. Her aşamadan sonra ölç ve beklenenle karşılaştır. "Hata yok" kanıt değildir.
13. Hacmi değiştirmeyen kesme ıskalamıştır; gövde sayısını artıran birleştirme dokunmamıştır.
14. Delik ve çıkıntı konumlarını topolojiden doğrula (silindir merkezi, ekseni, yarıçapı).
15. Dışa aktarmadan önce: tek katı, su geçirmez, manifold.
16. Parametrikliği sına: iki parametreyi değiştir, yeniden kur, ölç, geri al.
17. Görsele yalnızca sayısal kontroller geçtikten sonra bak: 2×2 ızgara, içi boşsa kesit. Görselden ölçü okuma.
18. En çok iki görsel düzeltme turu; sonra kullanıcıya göster ve sor.

**Baskıya özgü**
19. En küçük duvar kalınlığı, delik toleransı, 45° üstü çıkıntı ve tabla oturma yüzeyi parametre olarak tanımlı ve kontrol edilmiş olsun. (AgentsCAD çıkıntı tespitini kural tabanlı yapıp LLM'e yalnızca muhakemeyi bırakıyor. Kaynak: [arXiv 2607.02448](https://arxiv.org/html/2607.02448).)
20. Çıktı: STEP (arşiv) + 3MF (baskı). STL yalnızca istenirse.

**Düzeltirken**
21. Yanlış sayıyı yerinde düzelt; modeli baştan kurma. Kontrol noktasına dön.
22. Hata mesajını ve başarısız satırı aynen oku; aynı çağrıyı değiştirmeden tekrarlama.

---

## 9. Belirsizlikler ve boşluklar

- **Üçlü dil kıyası yok.** build123d, CadQuery ve OpenSCAD'i aynı model, istem ve deneme sayısıyla karşılaştıran hakemli çalışma bulamadım. Mevcut sonuçlar çelişiyor ve saha denemeleri küçük örneklemli satıcı blogları.
- **CADGenBench rakamları** üçüncü taraf aynadan; resmi tabloya karşı doğrulayamadım. Görevler herkese açık, bazı satırlar araç yazarının kendi yinelemeleri.
- **Görünüm sayısı, çözünürlük, kesit ve ölçü etiketi** için kod doğrulama bağlamında ablasyon bulamadım. 4.2'deki öneri literatürdeki düzenlerden çıkarım.
- **Fotoğraftan mutlak ölçü** okuma hatası için güncel VLM ölçümü yok.
- **CAD'e özgü jeton kıyası** (tek kod aracı ile çok araç) yok; genel MCP rakamları büyük araç kataloglarından geliyor.
- **OpenSCAD 2026.11** içeriği, **KCL dışa aktarma biçimleri**, **FreeCAD pip kurulumu ve lisans metni**, **Replicad/JSCAD sürüm tarihleri**, **CADIR'in build123d/CadQuery rakamları** doğrulanamadı.
- **Fillet sağlamlığı** için sistematik ölçüm yok; yalnızca olay düzeyinde örnekler.
- 2024–2025 makalelerindeki genel model rakamları (GPT-4, Claude 3.x) güncel modelleri temsil etmiyor; 2026 kıyaslamalarında çalıştırma oranları çok daha yüksek.

Önerilen ilk iş: kendi 15–20 parçalık küçük kıyaslamanızı kurun (ölçü kontrollü, baskıya yönelik) ve build123d, OpenSCAD ve GUI CAD arka ucunu aynı model ve aynı doğrulama sözleşmesiyle koşturun. Bu rapordaki en zayıf halka tam olarak bu veri.

---

## 10. Kaynaklar

**Çekirdekler**
- https://github.com/gumyr/build123d
- https://pypi.org/project/build123d/
- https://build123d.readthedocs.io/en/stable/import_export.html
- https://pypi.org/project/cadquery-ocp/
- https://github.com/CadQuery/cadquery
- https://pypi.org/project/cadquery/
- https://github.com/openscad/openscad
- https://github.com/openscad/openscad/releases
- https://github.com/elalish/manifold
- https://pypi.org/project/manifold3d/
- https://blog.freecad.org/2026/03/25/freecad-version-1-1-released/
- https://github.com/sgenoud/replicad
- https://github.com/jscad/OpenJSCAD.org
- https://github.com/KittyCAD/modeling-app
- https://zoo.dev/docs/faq
- https://github.com/hannobraun/fornjot

**Makaleler ve kıyaslamalar**
- CADCodeVerify / CADPrompt: https://arxiv.org/html/2410.05340v2
- Query2CAD: https://arxiv.org/html/2406.00144v1
- 3D-PreMise: https://ar5iv.labs.arxiv.org/html/2401.06437
- CAD-Recode: https://arxiv.org/html/2412.14042v2
- Text-to-CadQuery: https://arxiv.org/html/2505.06507v1
- CAD-Coder: https://arxiv.org/html/2505.19713v3
- CADDesigner: https://arxiv.org/html/2508.01031
- EvoCAD: https://arxiv.org/html/2510.11631
- ProCAD (Clarify Before You Draw): https://arxiv.org/html/2602.03045v1
- From Idea to CAD: https://arxiv.org/pdf/2503.04417
- Text2CAD-Bench: https://arxiv.org/html/2605.18430v1
- BenchCAD: https://arxiv.org/html/2605.10865
- CADBench: https://arxiv.org/html/2605.10873
- P3D-Bench: https://arxiv.org/html/2606.11152v2
- AgentsCAD: https://arxiv.org/html/2607.02448
- CADIR: https://arxiv.org/abs/2608.00891
- CRAFT: https://arxiv.org/html/2611.00076
- Blueprint2CAD: https://arxiv.org/abs/2611.02433 ve https://github.com/alexvalgui/blueprint2cad
- Parametric CAD Bench v3: https://arxiv.org/html/2611.02659
- Florence-2 GD&T: https://arxiv.org/abs/2411.03707
- DimensionApp: https://arxiv.org/pdf/1609.07597.pdf
- CADGenBench: https://github.com/huggingface/cadgenbench
- CADGenBench üçüncü taraf ayna: https://benchlm.ai/md/benchmarks/cadgenbenchgeneration.md

**Saha denemeleri (satıcı blogları, küçük örneklem)**
- https://grandpacad.com/en/blog/openscad-vs-cadquery-vs-build123d
- https://modelrift.com/blog/cadquery-vs-openscad/
- https://www.forgent3d.com/en/blog/ai-cad-languages
- https://github.com/tonykoop/makerbench-hwe/pull/864

**Araç tasarımı ve örnek projeler**
- https://www.anthropic.com/engineering/code-execution-with-mcp
- https://blog.cloudflare.com/code-mode/
- https://pypi.org/project/build123d-mcp/
- https://raw.githubusercontent.com/pzfreo/build123d-mcp/main/llms.md
- https://raw.githubusercontent.com/pzfreo/build123d-mcp/main/security.md
- https://github.com/ahujasid/blender-mcp
- https://raw.githubusercontent.com/earthtojake/text-to-cad/main/README.md
- https://platform.claude.com/docs/en/build-with-claude/vision

**Güvenlik**
- https://github.com/anthropic-experimental/sandbox-runtime
- https://github.com/apple/container
- https://patents.google.com/patent/US9489743

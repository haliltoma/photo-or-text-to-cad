# 05 — Basılabilirlik: tasarım kuralları, otomatik analiz, onarım, yönlendirme, bölme, ayar önerisi

Araştırma tarihi: 2026-12-01. Kapsam: cadai-maker için dilimleme öncesi otomatik denetim (ağırlık FDM; reçine/SLS sonradan).

**Okuma kılavuzu**

- "(K: …)" bir kaynağa işaret eder; kaynak sayfası bu çalışmada açılıp okunmuştur.
- **[yerel test]**: bu makinede (macOS arm64, Python 3.12) kütüphane kurulup küçük bir sentetik parçada denenmiştir. Tek parça, tek koşu; kıyaslama (benchmark) değildir.
- **[arama özeti]**: yalnızca arama sonucu özetinde görülmüş, sayfanın kendisi açılamamıştır. Düşük güven.
- **[doğrulanamadı]**: kaynak açılamadı ya da sayı kaynakta yok.
- **[çıkarım]**: kaynaklardan benim türettiğim öneri; yayınlanmış bir eşik değildir, kalibrasyon ister.

---

## 1. Kısa yanıt

FDM için sağlam, kaynaklı eşikler az sayıda ve birbirine yakın: sarkma 45° (dikeyden), duvar en az 0,8 mm ve nozül hat genişliğinin katı, delik/detay en az 2 mm, geçme boşluğu 0,3–0,5 mm, katman yüksekliği nozülün %80'inden az. Köprü uzunluğu, çarpılma ve devrilme için ise yayınlanmış tek bir eşik yok; kaynaklar 5 mm ile 20 mm arasında dağılıyor ve bu kuralların yazıcıya göre kalibre edilmesi gerekiyor.

Ölçümlerin neredeyse tamamı trimesh + manifold3d (MIT / Apache-2.0) ile yapılabiliyor; duvar kalınlığı ve sarkma alanı yerel testte doğru sonuç verdi. AI üretimi bozuk mesh'ler için tek adımda güvenilir bir onarım aracı bulamadım: yerel testte denenen dört yaklaşımın hiçbiri zor bir örneği doğru hacimle kapatamadı. Bu yüzden onarım "kademeli dene, her adımdan sonra doğrula" biçiminde kurulmalı.

Otomatik yönlendirme için açık kaynaktaki fiili standart Tweaker-3'tür ve yalnızca destek/taban oturmasını optimize eder; dayanım ve yüzey kalitesini hesaba katmaz. Bunları kendi skor fonksiyonumuzla eklememiz gerekir.

---

## 2. FDM tasarım kuralları (DfAM)

Gösterim: `d` nozül çapı, `w` hat genişliği, `h` katman yüksekliği. Prusa, 0,4 mm nozül için tek çevre hattını 0,45 mm verir (K: Prusa-Model), yani w ≈ 1,125·d.

### 2.1 Duvar kalınlığı

| Kural | Eşik | Kaynak |
|---|---|---|
| Basılamaz | Tek hat genişliğinden ince duvar (0,4 nozülde < 0,45 mm) | K: Prusa-Model |
| Hat sayısına göre duvar (0,4 nozül) | 1 hat 0,45 / 2 hat 0,9 / 3 hat 1,35 / 4 hat 1,8 mm | K: Prusa-Model |
| Servis büro alt sınırı | 0,8 mm (destekli ve desteksiz duvar) | K: Hubs-FDM-Servis |
| Servis büro standart baskısı | 3 çevre hattı ya da 1,2 mm duvar | K: Hubs-FDM-Servis |
| Katmana bağlı kural (endüstriyel) | En az 4 × katman kalınlığı; 0,254 mm katmanda 1,0 mm, 0,33 mm katmanda 1,32 mm | K: Stratasys-DG |
| Muhafaza duvarı | En az 2 mm | K: Hubs-Muhafaza |
| Kaburga/köşebent | Duvar kalınlığının %75–80'i | K: Hubs-Muhafaza |

Notlar:

- Prusa makalesindeki "bir ile iki hat arası basılamaz" ifadesi klasik çevre üretecine aittir. Arachne üreteci hat genişliğini değiştirerek ara kalınlıkları basar; "minimum feature size" altındaki detayları atar, bu ile "minimum wall width" arasındakileri genişletir (K: Prusa-Arachne, Orca-WallGen). Varsayılan yüzdeler bu sayfalarda yazmıyor [doğrulanamadı].
- Denetim önerisi [çıkarım]: `< w` hata, `< 2w` uyarı (tek hat, kapalı döngü değil, zayıf), işlevsel parçada `< 1,2 mm` uyarı.

### 2.2 Sarkma (overhang)

| Kural | Eşik | Kaynak |
|---|---|---|
| Genel sınır | Dikeyden 45°'ye kadar desteksiz; üstü destek ister. 45°'de yeni katman öncekinin %50'sine oturur | K: Hubs-FDM |
| Yazıcıya bağlı aralık | 45–60° arası temiz basılabilir (nozül ve ayara bağlı) | K: Prusa-Model |
| Güçlü soğutmalı yazıcılar | 75°'ye kadar (Prusa'nın 360° soğutmalı modelleri için beyan) | K: Prusa-Model |
| İnce nozül | 0,25 mm nozülde 45°'nin altına düşebilir | K: Prusa-Model |
| Slicer varsayılanı | Orca ağaç desteği eşik açısı 0 girilirse 30° kullanır (açı burada yataydan ölçülür) | K: Orca-Destek |

Açı tanımı kaynaklar arasında değişiyor (dikeyden / yataydan). Sistem içinde tek tanım kullanılmalı; raporda "dikeyden X°" yazılmalı.

K2 Pro için 60–75° bandında kalan yüzeyler ancak kendi sarkma testimizle sınıflandırılabilir [çıkarım].

### 2.3 Köprü

| Kaynak | Değer |
|---|---|
| Hubs | 5 mm'nin altında iz yok; 5 mm'yi aşınca sarkma ya da destek izi görülebilir (K: Hubs-FDM) |
| Prusa | Sayı vermez; "yalnızca kısa mesafede iyi çalışır". Uzun köprüde ortaya destek adası, köprü akışını ve hızını düşürme (K: Prusa-Köprü) |
| Üniversite laboratuvarı (MakerBot) | 20 mm'ye kadar desteksiz; 2 mm altı boşlukta sarkma görülmez (K: UniMelb) |
| "10 mm" tasarım hedefi | Yaygın tekrarlanıyor (Hubs posteri dahil) ama birincil kaynağını açamadım [doğrulanamadı] |

Sonuç: köprü için tek bir evrensel eşik yok. Öneri [çıkarım]: ≤ 5 mm temiz, 5–20 mm "görsel kusur olabilir" bilgisi, üstü uyarı; eşik yazıcı profilinde tutulup köprü testiyle ayarlanmalı. PETG ve TPU için eşik düşürülmeli (bkz. 2.12).

### 2.4 Delikler ve pimler

| Kural | Eşik | Kaynak |
|---|---|---|
| En küçük delik çapı | 2,0 mm | K: Hubs-FDM-Servis |
| Dikey eksenli delik | Küçük çıkar; miktar yazıcı, slicer, çap ve malzemeye bağlı, sabit sayı yok. Kritikse küçük bas, matkapla aç | K: Hubs-FDM; Stratasys-DG de "biraz küçük" der |
| Vida boşluk deliği | Çapa +0,25 mm; vidanın tutması isteniyorsa −0,25 mm | K: Hubs-Muhafaza |
| Yatay delik | Parçayı 90° çevirmek desteği kaldırır | K: Hubs-FDM |
| Pim | 5 mm'den ince pimler yalnız çevre hattından oluşabilir (zayıf); tabana küçük kavis ekle | K: Hubs-FDM |
| Köşeler | Köşe yarıçapı nozül çapına eşit çıkar; keskin iç köşe beklenmemeli | K: Hubs-FDM |

### 2.5 Geçme boşlukları ve tolerans

| Kural | Eşik | Kaynak |
|---|---|---|
| Boyutsal tolerans (masaüstü FDM) | ±%0,5, alt sınır ±0,5 mm | K: Hubs-FDM-Servis |
| Boyutsal tolerans (endüstriyel FDM) | ±%0,3, alt sınır ±0,3 mm | K: Hubs-FDM-Servis |
| Yazıcı doğruluğu (Prusa beyanı) | En az 0,2 mm | K: Prusa-Model |
| Hareketli parçalar (menteşe vb.) | En az 0,3 mm boşluk | K: Prusa-Model |
| Tırnaklı geçme (snap-fit) | FDM 0,5 mm; SLA/SLS/MJF 0,3 mm | K: Hubs-Snap |
| İç bileşen çevresi | 0,5 mm | K: Hubs-Muhafaza |
| Hizalama pimi | 0,5 mm | K: UniMelb |
| Gömme somun cebi | Toplam 0,2 mm ofset (her yanda 0,1 mm) gevşek geçme | K: Hubs-Vida |
| Tek parça basılan montaj | Boşluk ≈ katman kalınlığı (çözünür destekli endüstriyel makine için) | K: Stratasys-DG |

Stratasys belgesindeki ikinci örnek ("0,013 inç katmanda 0,13 inç boşluk") büyük olasılıkla yazım hatasıdır; kuralın kendisi "boşluk = katman kalınlığı"dır.

Sıkı/kayar/gevşek geçme için 0,05–0,5 mm arası kademeli tablolar yalnızca üçüncü taraf kılavuzlarda var (K: PrintPal); üretici kaynağı bulamadım. Ölçüm aracı olarak manifold3d'nin `min_gap` işlevi mevcut [yerel test: işlev var, denenmedi].

### 2.6 Minimum detay ve yazı

| Kural | Eşik | Kaynak |
|---|---|---|
| En küçük detay | 2,0 mm | K: Hubs-FDM-Servis |
| Katman yüksekliği | Nozül çapının %80'inden az; 0,10 mm altı önerilmez | K: Prusa-Katman |
| Üst katman sayısı | En az 3; 0,1 mm katmanda yaklaşık 9 | K: Prusa-Katman |
| Yazı | Tek aralıklı (Courier New), kalın, 24 punto ve üstü | K: Stratasys-DG |
| Yatay en küçük detay | Yaklaşık nozül çapı kadar (tek yazıcı gözlemi: 0,5 mm) | K: Core-Electronics |

Kabartma/oyma yazı için genişlik-derinlik sayılarının birincil kaynağını açamadım [doğrulanamadı].

### 2.7 Fil ayağı

- İlk katman ısıtılmış tablaya bastırıldığı için geniş çıkar. Slicer telafisi: 0,4 mm nozül için 0,2 mm civarı (K: Prusa-EFC).
- Tasarım tarafı: tablaya değen tüm kenarlara 45° pah ya da kavis (K: Hubs-FDM). Tablaya bakan kenarda kavis yerine pah kullan (K: Prusa-Model); çünkü aşağı bakan kavis sarkma başlatır.
- Pah boyutu için üretici sayısı yok; üçüncü taraf "yaklaşık 0,5 mm" der (K: PrintPal).

### 2.8 Çarpılma ve taban temas alanı

- Hubs FDM kılavuzu çarpılma için sayısal eşik vermez; genel öneri: büyük düz yüzeylerden kaçın, kaburga ekle, keskin iç köşe yerine kavis kullan (K: Hubs-Genel).
- En çok çarpılanlar ABS ve ASA, sonra naylonlar, sonra PC; PLA nadiren (K: Polymaker-Warp). ABS büzülmesi kabaca %1–2 (K: Prusa-ABS). PETG'de çarpılma düşük (K: Prusa-PETG).
- ABS/ASA için kabin sıcaklığı en az 50 °C, ideali 65 °C'ye kadar; tabla 100 °C (80–110) (K: Polymaker-Warp, Prusa-ABS). K2 Pro'nun aktif kabin ısıtması 60 °C'ye kadar [arama özeti; Creality mağaza sayfası].
- Yayınlanmış en somut "brim gerekir mi" kuralı OrcaSlicer'ın otomatik brim formülüdür (bkz. 7.2). Girdileri: parça yüksekliği, ilk katmanın alan atalet momenti, taban köşegeni ("termal uzunluk"), malzeme ve azami hız.
- Devrilme için yayınlanmış eşik bulamadım. Samani ve Atkeson "narin kule kararsızlığı"nı kesin ret ölçütü olarak kullanır; Du ve ark. yön skorunda narinlik terimini 10'a bölerek doygunlaştırır (K: arXiv-2603.22118, arXiv-2608.22128). Öneri [çıkarım]: kütle merkezi izdüşümü taban temas çokgeninin içinde mi (kesin ret), ve yükseklik / en dar taban genişliği oranı (uyarı; eşik kalibre edilecek).

### 2.9 Katman yönüne göre dayanım

- Katmanlar arası bağ en zayıf yöndür; tırnak gibi esneyen özellikler Z yönünde dikey basılmamalı (K: Hubs-Snap).
- Ölçüm örneği (ASTM D638, 0,4 mm nozül): yük katmanlara dik olduğunda PLA'da çekme dayanımı %28, ABS'de %88 düşmüş (38,5 → 27,6 MPa; 26,4 → 3,15 MPa). Durum başına yalnızca 2 numune var ve ABS kabinsiz basılmış; bu yüzden ABS değeri bir üst sınır gibi okunmalı (K: PMC6119930).
- PETG için X 47, Y 50, Z 30 MPa (yaklaşık %40 düşüş) ve Prusament PLA için yatay 51 MPa'ya karşı katmanlar arası 17 MPa değerleri [arama özeti]; belgeleri açamadım.
- Dayanım esas olarak çevre hattı sayısından gelir, dolgudan değil (K: Prusa-Katman, Prusa-Dolgu).
- Kural [çıkarım]: kullanıcı yük yönü belirttiyse, ana çekme/eğilme ekseni katman düzleminde kalmalı; kalmıyorsa uyarı ve yön değişikliği önerisi. Sabit bir "Z = XY'nin %N'i" katsayısı kullanmak yanıltıcıdır; malzeme ve kabin koşuluna çok bağlı.

### 2.10 Dişler ve insert'ler

| Kural | Eşik | Kaynak |
|---|---|---|
| Basılı diş | M5'ten küçüğünü basma; insert, gömme somun ya da saç vidası kullan | K: Hubs-Vida |
| Basılı diş (endüstriyel) | 0,15 inçten (3,8 mm) küçük dişli delik ve 0,08 inçten (2 mm) ince kolondan kaçın; kök yuvarlatılmış ACME profili; yaklaşık 1 mm kılavuz uç | K: Stratasys-DG |
| Diş çevresi duvar | En az bağlantı elemanı çapı kadar (M5 için 5 mm) | K: Hubs-Vida |
| Saç vidası kılavuz deliği | %75–80 diş kavraması | K: Hubs-Vida |
| Isıyla çakma insert, çevre duvar | Insert dış çapının ötesinde en az 0,080 inç (2,0 mm) | K: Stratasys-DG |
| Isıyla çakma insert, delik derinliği | Insert boyundan yaklaşık 1 mm fazla | K: CNCKitchen |
| Isıyla çakma insert, havya sıcaklığı | Baskı sıcaklığının 10–20 °C üstü (PLA ~225, PETG ~245, ABS ~265 °C) | K: CNCKitchen |
| Insert delik çapı | Üreticinin veri sayfasına göre | K: Hubs-Vida |

M3 için sık anılan 4,0 mm delik ve 1,6 mm duvar değerleri CNC Kitchen posterindedir; poster görsel olduğu için okuyamadım, yalnızca ikincil kaynakta gördüm (K: PrintPal) [doğrulanamadı].

### 2.11 Destek gerektirmeyen tasarım teknikleri

- Tablaya bakan kenarda kavis yerine 45° pah (K: Prusa-Model, Hubs-FDM).
- Yatay delikte damla ya da elmas kesit: delik boyutundan bağımsız olarak desteği kaldırır (Stratasys/GrabCAD eğitimi) [arama özeti]. Damla tepe açısı için üretici sayısı bulamadım [doğrulanamadı].
- Yönü değiştirmek: delik eksenini Z'ye almak (K: Hubs-FDM).
- Parçayı bölmek: destek yığınını azaltmak ve kırılgan detayı ayrı basmak için kesme (K: Stratasys-DG).
- Uzun köprünün ortasına destek adası (K: Prusa-Köprü).

### 2.12 Malzemeye göre farklar

| Malzeme | Denetimi etkileyen farklar | Kaynak |
|---|---|---|
| PLA | Referans davranış. Nadiren çarpılır. Isıtmalı kabin zararlı (cam geçişine yakın) | K: Polymaker-Warp |
| PETG | Köprü ve sarkma PLA'dan kötü; iplik yapar; çarpılma düşük, büyük parçaya uygun. Fan yarı güçte. Düz PEI'ye fazla yapışır. Orca otomatik brim yapışma katsayısı 2 | K: Prusa-PETG, Orca-Brim |
| ABS / ASA | En yüksek çarpılma; kabin şart (≥ 50 °C), tabla ~100 °C, büzülme %1–2. Orca termal uzunluk referansı 100 | K: Polymaker-Warp, Prusa-ABS, Orca-Brim |
| TPU | Köprü ve sarkmada çok zayıf; hız 20 mm/s'den başla, en çok 30–40 mm/s; düşük geri çekme; destek Z aralığı ~0,3 mm. Orca yapışma katsayısı 0,5, termal uzunluk 1000 (çarpılma beklenmez) | K: Prusa-Flex, Orca-Brim |
| PA-CF | Naylonlar kristalleşme nedeniyle çarpılır; Orca termal uzunluk referansı ABS ile aynı (100). Sertleştirilmiş nozül zorunlu, 0,2 mm nozül önerilmez, 80 °C'de 8–12 saat kurutma [arama özeti; Bambu wiki ödeme duvarı verdi] | K: Polymaker-Warp, Orca-Brim |

Uygulama [çıkarım]: eşikler tek tabloda değil, `yazıcı profili × malzeme` çarpanlarıyla tutulmalı. Örneğin köprü ve sarkma eşiği PETG'de bir kademe, TPU'da iki kademe sıkılaştırılır; çarpılma kuralı yalnız ABS/ASA/PA/PC'de etkinleşir.

### 2.13 Reçine ve SLS için not

Hubs snap-fit boşluğu SLA/SLS/MJF için 0,3 mm verir (K: Hubs-Snap). PrusaSlicer'ın otomatik yön iyileştirmesi yalnız SLA içindir (bkz. 5.2). Süreç bazlı tam kural tablosu (kaçış delikleri, desteksiz duvar vb.) için açtığım Hubs sayfası sayıları içermiyordu [doğrulanamadı]; reçine/SLS eklenirken ayrı araştırma gerekir. Mimari gereği kural tablosu süreç anahtarıyla tutulmalı.

---

## 3. Otomatik analiz araçları (Python/CLI, macOS)

### 3.1 Sürüm, lisans, bakım

Sürüm ve tarihler PyPI'den 2026-12-01'de alınmıştır; hepsinin macOS arm64 tekerleği var ve Python 3.12'ye kuruldu [yerel test].

| Araç | Sürüm (PyPI tarihi) | Lisans | Durum / not |
|---|---|---|---|
| trimesh | 5.2.2 (2026-11-22) | MIT | Etkin. Saf Python çekirdek |
| manifold3d | 3.5.5 (2026-11-13) | Apache-2.0 | Etkin. OpenSCAD, Blender, Godot, trimesh kullanıyor (K: Manifold) |
| PyMeshLab | 2025.7.post1 (2026-01-30) | GPL-3.0 | Etkin ama seyrek sürüm |
| MeshLib | 3.2.0.75 (2026-11-23) | Kaynak açık ama özgür değil: yalnız ticari olmayan / eğitim / değerlendirme; ticari kullanım ücretli | Çok etkin (K: MeshLib, MeshLib-Lisans) |
| Open3D | 0.20.0 (2026-09-16) | MIT | Etkin. Bu makinede içe aktarma başarısız oldu: Homebrew `libusb` kitaplığı eksik [yerel test] |
| libigl | 2.6.3 (2026-09-01) | PyPI'de boş; MPL-2.0 ve `copyleft` alt modülü GPL olarak bilinir [doğrulanamadı] | Etkin |
| pymeshfix | 0.18.1 (2026-04-23) | GPL-3.0; MeshFix ticari kullanımda ayrı sözleşme ister | Etkin (K: pymeshfix) |
| admesh | 0.98.5 | GPL-2.0 | Bakım modu: "geliştirme yapılmayacak, hatalar mümkünse düzeltilecek" (K: admesh) |
| fast-simplification | 0.2.0 (2026-08-12) | MIT | Hızlı sadeleştirme |
| Tweaker-3 | Sürüm yayını yok, 137 commit | GPL-3.0 | Son commit tarihi alınamadı [doğrulanamadı] (K: Tweaker) |
| pychop3d | — | MIT | Küçük proje; kurulum notları eski (Python 3.7, Blender 2.79b) (K: pychop3d) |

### 3.2 Hangi araç neyi ölçebiliyor

| Ölçüm | Araç ve işlev | Doğrulama |
|---|---|---|
| Su geçirmezlik, sargı tutarlılığı, hacim geçerliliği | trimesh `is_watertight`, `is_winding_consistent`, `is_volume`, `euler_number` | [yerel test] |
| Manifold doğrulaması (katı) | manifold3d `Manifold(mesh).status()`; bozuk girdide `NotManifold` döner | [yerel test] |
| Manifold olmayan kenar/köşe, öz-kesişim seçimi | PyMeshLab `compute_selection_by_non_manifold_edges_per_face`, `…_non_manifold_per_vertex`, `compute_selection_by_self_intersections_per_face`; `get_topological_measures` | İşlev adları [yerel test] |
| Öz-kesişim | MeshLib `SelfIntersections`, `fixSelfIntersections`; libigl `copyleft.cgal.remesh_self_intersections` | İşlev adları [yerel test] |
| Duvar kalınlığı | trimesh `proximity.thickness(method='ray' ya da 'max_sphere')`; MeshLib `computeRayThicknessAtVertices`, `computeInSphereThicknessAtVertices`; PyMeshLab `compute_scalar_by_shape_diameter_function_per_vertex` | 1,2 mm duvarlı kabukta trimesh ve MeshLib ışın yöntemi 1,200 mm verdi; trimesh 17,8 bin yüzde 0,31 sn, MeshLib 0,01 sn [yerel test] |
| Sarkma alanı | Yüz normali · Z eşiği (numpy, trimesh yüz alanları) ya da MeshLib `findOverhangs` | 20×10 mm düz sarkmada 200,0 mm² (tam) [yerel test] |
| Destek hacmi tahmini | Sarkan yüz alanı × izdüşüm × tablaya yükseklik (kaba üst sınır); kesin değer için slicer çıktısı | Kaba yöntem [yerel test]; gövdeye oturan desteği fazla sayar |
| Ada / yüzen parça | trimesh `split()` ve `body_count`; manifold3d `decompose()`; katman adaları için `section_multiplane` | Bileşen ayrımı [yerel test] |
| Kütle merkezi, atalet | trimesh `center_mass`, `moment_inertia`, `mass_properties` | [yerel test] |
| Devrilme | Kütle merkezi izdüşümü, taban temas noktalarının dışbükey kabuğu içinde mi (shapely); trimesh `compute_stable_poses` olasılıkla kararlı duruşları verir | [yerel test] |
| Taban temas alanı | Normali −Z ve z ≈ 0 olan yüzlerin alanı | [yerel test] |
| Parçalar arası en küçük boşluk | manifold3d `min_gap` | İşlev var, denenmedi |
| Kesit, dilim | trimesh `section`, `section_multiplane`; manifold3d `slice`, `project` | İşlev adları [yerel test] |
| Model bilgisi, slicer uyarıları | OrcaSlicer CLI `--info`; dilimleme sırasında yatak yapışması, çöken sarkma, uzun köprü uyarıları | K: Orca-CLI-Eylem; uyarı türleri K: arXiv-2603.22118 |

Notlar:

- Işın tabanlı kalınlık hızlı ve sezgiseldir ama keskin kenarlarda ve eğik yüzeylerde tek ışın yanıltır. MeshLib küre tabanlı yöntemi varsayılana yakın ayarla kenarlarda 0,05 mm gibi sahte küçük değerler verdi [yerel test]. Kural motoru en küçük değeri değil, alan ağırlıklı alt yüzdeliği ve eşik altı bağlantılı bölge alanını kullanmalı [çıkarım].
- Yüz normali ile sarkma ölçümü mesh çözünürlüğünden bağımsız çalışır ama köprüyü sarkmadan ayırmaz. Köprü tespiti için katman kesitlerinde "iki ucundan destekli" analizi ya da slicer çıktısı gerekir [çıkarım].
- Kesin destek hacmi, süre ve filament için en güvenilir kaynak dilimleyicinin kendi sonucudur; geometrik tahminler yalnızca yön karşılaştırmasında kullanılmalı. Yön optimizasyonu derlemesi de doğru hacim hesabının optimizasyon için çoğu zaman fazla yavaş olduğunu belirtir (K: MDPI-Yön).

---

## 4. Mesh onarımı

### 4.1 Araç kıyası

| Yaklaşım | Araç | Güçlü yan | Zayıf yan |
|---|---|---|---|
| Hafif temizlik | trimesh `merge_vertices`, `fix_normals`, `fix_winding`, `fill_holes`; PyMeshLab `meshing_remove_duplicate_*`, `meshing_repair_non_manifold_*`, `meshing_close_holes`; admesh | Hızlı, geometriyi değiştirmez | trimesh yalnız "basit" sorunları ve küçük delikleri onarır (K: trimesh). İç yüzler ve öz-kesişim kalır |
| Sayısallaştırılmış mesh onarımı | pymeshfix (MeshFix) | Tek, su geçirmez mesh; tekillik, öz-kesişim, dejenere öğeleri giderir | Girdiyi tek kapalı katı varsayar; CAD benzeri mesh'te "başarısız ya da kaba" olabilir (K: pymeshfix). GPL |
| Sarma | CGAL Alpha Wrap; PyMeshLab `generate_alpha_wrap` | Çıktı garantili su geçirmez, yönlendirilebilir, 2-manifold, öz-kesişimsiz; girdiyi kesin sarar; bağlantı önkoşulu yok | Onarım değil yaklaşıklamadır: alfa'dan küçük boşluk ve iç yapılar kaybolur, keskin kenar yumuşar. Alfa bir delikten küçükse sarma içeri girip çift taraflı kabuk üretir (K: CGAL-AlphaWrap) |
| Voxel yeniden kurma | MeshLib `rebuildMesh`, `offsetMesh` (işaretli mesafe alanı); Open3D/OpenVDB benzerleri | Delik, öz-kesişim ve manifold olmayan kenarları tek geçişte kaldırabilir | Çıktı yoğun, sonrasında sadeleştirme gerekir; voxel boyutundan ince detay kaybolur (K: MeshLib). Lisans kısıtı |
| Garantili boolean | manifold3d | Çıktı her zaman manifold; birleştirme, kesme, sadeleştirme güvenli | Girdinin zaten manifold olması gerekir; bozuk girdiyi reddeder (K: Manifold; [yerel test]) |
| Slicer onarımı | OrcaSlicer CLI `--repair`: delik ve çatlak kapatır, yüzleri dışa yönlendirir, yerel öz-kesişimleri kaldırır; katılaştıramadığı parçayı değiştirmeden bırakıp günlüğe uyarı yazar | Dilimleyiciyle aynı yol | macOS'ta denemedim [doğrulanamadı]. Meshy'nin yazısı Orca/Bambu "Fix" işlevini yalnız Windows olarak anıyor; bu, Orca wiki'sindeki platformdan bağımsız CLI tanımıyla çelişiyor. Wiki birincil ve daha yeni kaynak, ama yerinde doğrulanmalı (K: Orca-CLI-Dönüşüm, Meshy) |
| Sadeleştirme | manifold3d `simplify`, PyMeshLab `meshing_decimation_quadric_edge_collapse`, trimesh `simplify_quadric_decimation`, fast-simplification | — | Sadeleştirme yeni öz-kesişim üretebilir; sonrasında yeniden doğrula [çıkarım] |

### 4.2 Yerel deneme (tek örnek)

Bilerek bozulmuş bir mesh hazırladım: iç içe geçmiş küre ve kutu birleştirilmeden yan yana konmuş (iç yüzler ve öz-kesişim), kürenin yüzlerinin %3'ü silinmiş (delikler), kutuda ters çevrilmiş yüzler ve 0,4 mm'lik yüzen bir parçacık. Gerçek birleşim hacmi 49 260 mm³.

| Yöntem | Su geçirmez | Hacim hatası | Yorum |
|---|---|---|---|
| trimesh `fix_normals` + `fill_holes` | Hayır | +%22,7 | İç yüzler duruyor |
| PyMeshLab klasik zincir | Hayır | +%22,7 | Aynı |
| pymeshfix | Evet | −%32,1 | Kutuyu atıp tek bileşen bırakmış görünüyor |
| PyMeshLab alpha wrap (alfa %2–5) | Evet | −%22 ile −%29 | Deliklerden içeri girip kabuk üretti (belgelenmiş sınırlama) |
| MeshLib `rebuildMesh` (voxel 0,25–0,5) | Hayır (1 delik) | −%7 | En yakın sonuç ama kapalı değil; manifold3d reddetti |

Ne anlama geliyor: denenen hiçbir araç bu örneği varsayılana yakın ayarlarla tek adımda doğru onaramadı; "su geçirmez" sonuç verenler hacmi ciddi biçimde bozdu. Parametreleri ayarlamadım ve tek örnek denedim; bu bir araç sıralaması değildir. Ama "su geçirmez = onarıldı" varsayımının yanlış olduğunu gösteriyor.

### 4.3 AI üretimi mesh'ler için önerilen hat [çıkarım; 4.1 ve 4.2'ye dayanır]

AI mesh'lerinde kusurlar ince detayın yoğunlaştığı yerlerde toplanır (parmak ucu, saç, ince kenar); tipik kusurlar manifold olmayan kenar, dejenere yüz ve açık sınırdır (K: Meshy; satıcı yazısı, %97 "slicer geçiş oranı" kendi beyanı).

1. **Teşhis**: bileşen sayısı, sınır kenarı, manifold olmayan kenar, dejenere yüz, öz-kesişen yüz sayısı; sınırlayıcı kutu, hacim, yüzey alanı. Bunlar "önce" ölçüsü olarak saklanır.
2. **Kademe 0, zararsız temizlik**: köşe birleştirme, yinelenen ve dejenere yüz silme, küçük bileşenleri (çap ya da yüz sayısına göre) atma, normalleri düzeltme. manifold3d kabul ediyorsa dur.
3. **Kademe 1, yerel onarım**: küçük delikleri kapatma, manifold olmayan kenar/köşe onarımı, yerel öz-kesişim düzeltme. Yeniden doğrula.
4. **Kademe 2, bileşenleri birleştirme**: her bileşen tek başına kapalıysa manifold3d ile boolean birleşim (iç yüzleri temizler).
5. **Kademe 3, yeniden kurma**: voxel yeniden kurma ya da alpha wrap. Alfa, en büyük delikten büyük ve en ince korunacak detaydan küçük seçilmeli; ikisi çelişiyorsa kullanıcıya sor.
6. **Sadeleştirme** ve son doğrulama.
7. **Her kademeden sonra kabul ölçütü**: manifold3d `NoError`, tek (ya da beklenen sayıda) bileşen, hacim ve sınırlayıcı kutu değişimi eşik içinde, özgün yüzeye Hausdorff mesafesi (PyMeshLab `get_hausdorff_distance`) eşik içinde. Ölçüt sağlanmıyorsa bir sonraki kademeye geç; son kademe de sağlamıyorsa onarımı "başarısız" raporla, sessizce kabul etme.

Kademe 3 geometriyi değiştirdiği için rapora "detay kaybı olabilir" notu ve önce/sonra hacim farkı yazılmalı.

---

## 5. Otomatik baskı yönü seçimi

### 5.1 Tweaker-3

- Açık kaynak fiili standart; STL ve 3MF okur, STL yazar; CLI: `tweaker3 -i model.stl -x -vb`; `-min sur` destek yüzeyini, varsayılan destek hacmini en aza indirir; `-fs` ile bir yüz tercih ettirilebilir. GPL-3.0 (K: Tweaker).
- Algoritma (kaynak koddan): aday yönler alan ağırlıklı baskın yüz normallerinden (ilk 10), genişletilmiş kipte rastgele köşe üçlülerinin normallerinden ve 18 sabit yönden üretilir. Her aday için taban alanı, sarkma alanı ve taban çevre uzunluğu hesaplanır ve tek bir "basılamazlık" skoru çıkarılır; parametreler 100 nesne üzerinde evrimsel algoritmayla ayarlanmıştır (K: Tweaker-Kod).
- Sınırlama: dayanımı ve yüzey kalitesini hiç hesaba katmaz (K: Tweaker-Kod). Algoritmanın teknik raporunu açamadım (ResearchGate 403).

### 5.2 Dilimleyicilerin işlevleri

- **OrcaSlicer / Bambu Studio**: CLI'de `--orient` (Orca: 0 kapalı, 1 zorla, diğeri otomatik) ve `--arrange` (K: Orca-CLI-Dönüşüm, Bambu-CLI). Orca'nın `Orient.cpp` kodu aday üretimi (baskın normaller, dışbükey kabuk normalleri, 18 ek yön) ve skor yapısı bakımından Tweaker ile aynı kalıbı izler, parametre adları da aynıdır (`TAR_A`, `RELATIVE_F`, `CONTOUR_F`, `BOTTOM_F`); buna ek olarak dışbükey kabuk taban alanı, düşük açılı yüz cezası, izdüşüm alanı ve "görünüm yüzü" ağırlığı vardır. Varsayılan sarkma açısı 60°. Kodda Tweaker'a atıf yok; türetilmiş olduğu benim çıkarımım (K: Orca-Orient-Kod).
- **PrusaSlicer**: "Optimize orientation" yalnız SLA içindir (üç ölçüt: en iyi yüzey, en az sarkma eğimi, en düşük Z). FDM için "Place on face" elle yapılır (K: Prusa-Yön).
- **Cura**: Tweaker tabanlı bir otomatik yön eklentisi olduğu bilinir; bu çalışmada doğrulamadım [doğrulanamadı].

### 5.3 Ödünleşimler ve literatür

- Yön seçimi çok amaçlı bir problemdir: yüzey kalitesi (merdiven etkisi), destek hacmi/alanı, süre, maliyet, mekanik özellikler. Yöntemler: tek birincil amaç, ağırlıklı toplam (ağırlık seçimi zor), Pareto yaklaşımları (NSGA-II, PSO) ve ardından TOPSIS gibi seçim. Derlemenin sonuçları: süre tahmini güvenilmez, doğru destek hacmi pahalı, mekanik özellikler amaçtan çok **kısıt** olarak ele alınmalı (K: MDPI-Yön).
- Du ve ark. altı eksen yönünü şu skorla sıralar: 0,58·destek + 0,16·min(1, narinlik/10) + 0,12·(1 − min(1, taban)) + 0,14·yükseklik (K: arXiv-2608.22128).
- Samani ve Atkeson'da yalnız sezgisel yeniden yönlendirme, varsayılan yöne göre amaç fonksiyonunu 0,37'den 0,26'ya indiriyor; LLM yönlendirmeli optimizasyon 0,14'e (K: arXiv-2603.22118).

### 5.4 Öneri [çıkarım]

1. Adaylar: Tweaker tarzı baskın normaller + dışbükey kabuk yüzleri + 6 eksen yönü + trimesh `compute_stable_poses`.
2. Kesin ret: tablaya sığmıyor, taban teması yok, kütle merkezi taban çokgeninin dışında, kullanıcının yük ekseni katmanlara dik.
3. Skor: destek hacmi tahmini, sarkan alan, taban alanı, yükseklik (süre vekili), görünür yüzeyde destek teması, merdiven etkisi (düşük eğimli yüz alanı).
4. İlk 3 adayı LLM'e gerekçeli sun; en iyi 1–2 adayı gerçekten dilimleyip süre ve filamenti slicer'dan al.
5. Kullanıcı "işlevsel yük" ya da "görünür yüz" belirtmediyse sor; bunlar geometriden çıkarılamaz.

---

## 6. Parça bölme ve montaj

- **Chopper** (Luo ve ark., SIGGRAPH Asia 2012): düzlemsel kesimlerle BSP ağacı; kesim arayüzlerine bağlayıcı yerleştirir. PDF'i açamadım (boyut sınırı); yöntem özeti arama sonucundan [arama özeti].
- **pychop3d**: Chopper'ın Python uygulaması (trimesh tabanlı, MIT). Bağlayıcı çapı, aralığı ve toleransı ayarlanır. Örnek süreler: tavşan modeli ~2 dk, raf ~45 dk. Parça ayırma "deneysel"; kurulum notları eski (K: pychop3d). Üretim bağımlılığı olarak riskli, fikir kaynağı olarak yararlı.
- **PrusaSlicer kesme aracı**: düzlemsel kesimde tak (plug), dübel (ayrı basılan pim) ve geçmeli (snap) bağlayıcılar; ayrıca kırlangıç kuyruğu kipi. Yalnız arayüzden; sayfada varsayılan boyut/tolerans yok (K: Prusa-Kesme). OrcaSlicer CLI belgelerinde kesme bayrağı görmedim (K: Orca-CLI-Dönüşüm).
- **Stratasys Direct**: tablaya sığmayan parçaları kesitleyip yapıştırır; kesitler genellikle kırlangıç kuyruğu bağlantılıdır. Kesitleme ayrıca destek azaltmak ve kırılgan detayı korumak için de kullanılır (K: Stratasys-DG).
- **manifold3d**: `split_by_plane`, `trim_by_plane`, boolean işlemleri; çıktı manifold garantili [yerel test: işlevler mevcut].

Öneri [çıkarım]: bölmeyi kendimiz yapalım. Kesim düzlemi adayları eksen hizalı olsun; her aday için parça sayısı, kesit alanı (yapıştırma yüzeyi), kesitin ince bölgeden geçip geçmediği ve her parçanın düz tabanla basılabilirliği puanlansın. Bağlayıcı olarak ayrı basılan dübel tercih edilsin: iki tarafta da yalnızca delik açılır, sarkma oluşmaz. Dübel deliği boşluğu 2.5'teki değerlerle parametreli olsun (başlangıç 0,2–0,3 mm, FDM için üst sınır 0,5 mm). Model CAD (parametrik) kaynaklıysa bölme mesh'te değil CAD'de yapılmalı.

K2 Pro tabla hacmi 300 × 300 × 300 mm [arama özeti; birden çok satıcı sayfası tutarlı].

---

## 7. Ayar önerisi

### 7.1 Yayınlanmış yaklaşımlar

- **LLM kısıtlı karar modülü olarak** (Samani ve Atkeson, arXiv 2603.22118, Mart 2026): LLM doğrudan ayar önermez; dilimleyici tabanlı bir değerlendirici yapılandırılmış teşhis döndürür, LLM her yinelemede tek ana sorun seçip beyaz listedeki en çok iki düzeltmeyi (bir parametreyi artır/azalt ya da kategorik değiştir) önerir. Ayarlanan parametreler: yön, katman yüksekliği, ilk katman yüksekliği, dolgu yoğunluğu ve deseni, brim genişliği, destek açık/kapalı, çevre sayısı, alt/üst katman sayısı, azami hacimsel hız, fil ayağı telafisi, dikiş konumu. Kesin ret ölçütleri: slicer'ın düşük yatak yapışması, çöken sarkma ve uzun köprü uyarıları, desteksiz adalar, narin kule kararsızlığı. 100 Thingi10k parçasında: yönlendirmeli döngü parçaların %78'inde en iyi ve %0 "başarısız olması muhtemel"; doğrudan sohbet modeli önerileri %4–8 en iyi ve %15 başarısız. Sonuç yalnız benzetimle değerlendirilmiş, tek yazıcı (Prusa MK3S) ve PLA.
- **Geometri + bilgi çizgesi + LLM** (Du ve ark., arXiv 2608.22128): kural tabanlı geometri katmanı (üçgen ölçüleri, sınırlayıcı kutu, hacim, su geçirmezlik, sınır ve manifold olmayan kenarlar, dejenere üçgenler, yön skoru) sezgisel riskler, tasarım önerileri ve başlangıç ayarları üretir; LLM bunları malzeme-yazıcı bilgi çizgesiyle birleştirir. 96 fiziksel baskıda %75 basılabilirlik; malzeme seçimi doğruluğu çıplak LLM'de %37,5'ten çerçeveyle %90'a. Ön baskı (preprint).
- **FDM-Bench** (arXiv 2412.09819): LLM'lerle parametre iyileştirmede somut, ölçülebilir kalite artışı gözlenmediğini not eder [arama özeti].

İki çalışmanın ortak sonucu, bu projenin mimarisiyle örtüşüyor: LLM serbest ayar üretmemeli; ölçülmüş teşhisi alıp sınırlı bir eylem kümesinden seçmeli.

### 7.2 Kural tabanı olarak kullanılabilecek yayınlanmış kurallar

| Tetikleyici | Öneri | Kaynak |
|---|---|---|
| Her parça | Katman yüksekliği < 0,8·d; 0,10 mm altına inme | K: Prusa-Katman |
| İşlevsel yük | Dolgu yerine çevre hattı artır | K: Prusa-Katman, Prusa-Dolgu |
| Genel dolgu | %10–15 çoğu modele yeter; %30 üstü nadiren gerekir | K: Prusa-Dolgu |
| İnce katman | Üst katman sayısını artır (0,3 mm'de 3, 0,1 mm'de ~9) | K: Prusa-Katman |
| İnce duvar / ince detay | Arachne duvar üreteci; ama büyük baskılarda kusur riski notu | K: Orca-Duvar |
| Sarkma | Sarkma oranına göre kademeli yavaşlatma (%10–25, 25–50, 50–75, 75–87 bantları); kıvrılan çevre yavaşlatması açık kalsın | K: Orca-Sarkma |
| Uzun köprü | Köprü akışını ve hızını düşür; ortaya destek adası; ya da yeniden yönlendir | K: Prusa-Köprü |
| Destek türü | Ağaç (organik) daha az malzeme; büyük düz sarkmanın altında "Tree Hybrid" ya da normal ızgara; yalnız kritik bölgeler seçeneği ağaçta | K: Orca-Destek |
| Brim | Orca otomatik formülü (aşağıda) | K: Orca-Brim, Orca-Brim-Kod |
| Fil ayağı | Telafi ~0,2 mm (0,4 nozül) | K: Prusa-EFC |
| ABS/ASA | Kabin, tabla ~100 °C, cereyan yok; kabinsizse rüzgâr kalkanı | K: Prusa-ABS |
| TPU | 20 mm/s başlangıç, en çok 30–40; geri çekme düşük; destek Z aralığı ~0,3 mm | K: Prusa-Flex |
| Katman ayrılması | Dolguyu azalt, birkaç duvar ekle; daha büyük nozül | K: Polymaker-Warp |

**Orca otomatik brim** (koddan): `brim = yapışma × min( max(yükseklik/alan_oranı × azami_hız, termal_uzunluk × 8 / referans × min(yükseklik, 30) / 30), 18, 1,5 × termal_uzunluk )`. Termal uzunluk, taban sınırlayıcı kutusunun köşegenidir. Sonuç 5 mm'nin ve 1,5 × termal uzunluğun altındaysa brim sıfırlanır; üst sınır 18 mm. Referans değerleri: ABS, PA-CF, PET-CF 100; PC 40; TPU 1000. Yapışma katsayısı: varsayılan 1, PETG/PCTG 2, TPU 0,5 (K: Orca-Brim, Orca-Brim-Kod). Bu, geometri + malzeme → ayar eşlemesinin açık kaynakta bulduğum en somut örneği.

### 7.3 Öneri [çıkarım]

Ayar önerisi iki katmanlı olsun: (1) deterministik kural tablosu (yukarıdaki satırlar, yazıcı profili ve malzemeyle parametreli) her ihlal için "aday eylem" üretir; (2) LLM bu adaylar arasından seçer, çelişenleri çözer ve gerekçeyi yazar. LLM'in tabloda olmayan ayar anahtarı uydurmasına izin verilmemeli; ayar anahtarları slicer MCP'sinin kendi arama/tanım araçlarından alınmalı.

---

## 8. Rapor biçimi (LLM için)

Dayanak: Anthropic'in araç tasarım yazısı araç yanıtlarında yüksek sinyalli alanları, anlamsız teknik kimlikler yerine anlamlı adları, `concise` / `detailed` yanıt biçimi parametresini, sayfalama/süzme/kırpmayı ve "ne yapılmalı" diyen hata iletilerini önerir. Örneğinde kısa yanıt 72, ayrıntılı yanıt 206 token; Claude Code araç yanıtlarını varsayılan 25 000 token'la sınırlar (K: Anthropic-Araç). Görüntü maliyeti: 1000 × 1000 piksel 1 296 token, 200 × 200 piksel 64 token (K: Anthropic-Görüntü).

Öneriler [çıkarım; yukarıdaki ilkelere dayanır]:

1. **Tek satır hüküm** en üstte: `PASS` / `WARN` / `FAIL`, ihlal sayıları ve en kritik sorun.
2. **Yalnız ihlaller**. Geçen kurallar tek sayaçla ("14 kural geçti"). Ayrıntı ancak `detail=true` ile.
3. **Her ihlal bir kayıt**: kural kimliği (okunur ad), önem, ölçülen değer, eşik, eşiğin kaynağı (profil/malzeme), konum, kapsam (alan ya da yüz sayısı), en çok iki önerilen eylem.
4. **Konum** köşe/yüz listesi değil; bölge başına sınırlayıcı kutu merkezi + boyut (mm, model koordinatı) ve varsa CAD özellik adı ("sol tırnak", "M3 deliği 2"). Aynı türden bölgeler kümelenir; en kötü 3–5 küme listelenir, kalanı "+N bölge daha".
5. **Sayılar** 2–3 anlamlı basamak, birim alan adında (`_mm`, `_mm2`, `_deg`).
6. **Önce/sonra** alanı: onarım ya da yön değişikliği yapıldıysa hacim ve sınırlayıcı kutu farkı.
7. **Kimlikler** takip çağrıları için kısa ve anlamlı (`thin_wall#2`), böylece LLM "bu bölgenin görüntüsünü ver" diyebilir.

Örnek (yaklaşık 200 token):

```json
{"verdict":"WARN","summary":"2 uyarı, 1 hata; 14 kural geçti",
 "model":{"bbox_mm":[60,40,30],"volume_cm3":6.19,"watertight":true,"bodies":1},
 "profile":{"printer":"K2 Pro","nozzle_mm":0.4,"layer_mm":0.2,"material":"PETG"},
 "violations":[
  {"id":"thin_wall#1","sev":"error","measured_mm":0.38,"limit_mm":0.45,
   "where":{"center_mm":[12,0,22],"size_mm":[8,1,10]},"area_mm2":80,
   "fix":["duvarı >=0.9 mm yap","0.25 mm nozül profili"]},
  {"id":"overhang#1","sev":"warn","angle_deg":90,"limit_deg":45,
   "where":{"center_mm":[30,0,27]},"area_mm2":200,"est_support_cm3":5.4,
   "fix":["alt yüze 45 derece pah","X ekseninde 90 derece döndür: sarkma 0"]}],
 "more":0}
```

**Isı haritası görseli ne zaman**: varsayılan olarak hiç. Şu durumlarda istek üzerine: (a) ihlal bölgeleri çok ve dağınık, metin kümeleri anlamı taşımıyor; (b) organik/AI üretimi model, CAD özellik adı yok; (c) kullanıcıya gösterilecek; (d) LLM onarım ya da yön kararını görsel doğrulamak istiyor. Tek, 1000 pikselin altında, yalnız ihlal bölgeleri renkli (geri kalan gri), bakış açısı ihlale dönük ve altında renk ölçeği olan bir görüntü yeterli; maliyeti kabaca 1 000–1 300 token, yani yukarıdaki JSON'un 5–6 katı.

---

## 9. Öncelikli denetim listesi

Sıra: önce dilimlemeyi imkânsız kılanlar, sonra baskıyı başarısız kılanlar, sonra kalite ve işlev. `d` nozül, `w` ≈ 1,125·d, `h` katman. "Çıkarım" işaretli eşikler kalibrasyon ister.

| # | Kural | Eşik | Nasıl ölçülür | Araç | İhlalde öneri |
|---|---|---|---|---|---|
| 1 | Geçerli katı | Su geçirmez, sargı tutarlı, manifold | Topoloji denetimi | trimesh, manifold3d `status()` | Onarım hattı (4.3); başarısızsa kaynağa dön |
| 2 | Tek gövde / yüzen parça | Beklenmeyen bileşen yok; her bileşen tablaya ya da başka gövdeye bağlı | Bileşen ayrımı, her bileşenin en düşük z'si | trimesh `split`, manifold3d `decompose` | Küçük parçacığı sil; gerçek parçaysa birleştir ya da ayrı bas |
| 3 | Öz-kesişim / iç yüz | 0 | Öz-kesişen yüz seçimi | PyMeshLab ya da MeshLib | Boolean birleşim; olmazsa yeniden kurma |
| 4 | Tablaya sığma | K2 Pro 300³ mm (profilden), kenar payı ile | Sınırlayıcı kutu, yön adaylarıyla | trimesh | Döndür; ölçekle; böl (bölüm 6) |
| 5 | Birim / ölçek | Sınırlayıcı kutu makul (ör. < 1 mm ya da > 10 m değil) [çıkarım] | Kutu boyutu | trimesh; Orca `--convert-unit` | Birim dönüşümü öner |
| 6 | Duvar kalınlığı | < w hata; < 2w uyarı; işlevselde < 1,2 mm uyarı; Hubs alt sınırı 0,8 mm | Işınla kalınlık, eşik altı bölge alanı | trimesh `thickness('ray')`; isteğe bağlı MeshLib | Kalınlaştır; Arachne; daha ince nozül |
| 7 | Taban teması ve devrilme | Kütle merkezi taban çokgeni içinde (kesin); yükseklik/taban oranı [çıkarım] | Taban yüz alanı, dışbükey kabuk, kütle merkezi | trimesh, shapely | Yeniden yönlendir; brim; taban ekle; böl |
| 8 | Sarkma | > 45° (dikeyden) uyarı; profil sınırı (60–75°) üstü destek şart | Yüz normali · Z, bölge kümeleme | numpy + trimesh; MeshLib `findOverhangs` | Yön değiştir; pah/damla/kemer; destek aç |
| 9 | Köprü | ≤ 5 mm temiz; üstü bilgi/uyarı, eşik profilden [çıkarım] | Katman kesitinde iki ucu destekli açıklık; slicer uyarısı | trimesh `section_multiplane`; slicer | Açıklığı kısalt; destek adası; köprü hızı/akışı düşür |
| 10 | Destek miktarı | Model hacmine oranı raporla; eşik yok | Kaba prizma tahmini; kesin değer slicer'dan | numpy; slicer | Yön alternatifi; bölme |
| 11 | Çarpılma riski | Malzeme ABS/ASA/PA/PC ve taban köşegeni büyükse; Orca formülü | Taban kutusu köşegeni, yükseklik, alan atalet momenti | trimesh + formül | Brim / fare kulağı; köşe yuvarlat; kabin; malzeme değiştir |
| 12 | Katman yönü ve yük | Belirtilen yük ekseni katman düzleminde | Kullanıcı girdisi + yön | Kural | Yeniden yönlendir; çevre hattı artır; tırnakları yatay bas |
| 13 | Delik çapı | < 2 mm uyarı; dikey deliklerde küçülme notu | Silindir tespiti (CAD'den) ya da kesit daireleri | CAD özellikleri; trimesh kesit | Büyüt; +0,25 mm boşluk; matkapla aç |
| 14 | Geçme boşluğu | < 0,3 mm hareketli; < 0,5 mm snap-fit (FDM) | Gövdeler arası en küçük mesafe | manifold3d `min_gap` | Boşluğu artır; tolerans testi bas |
| 15 | Pim / ince yüksek özellik | Çap < 5 mm pim: zayıf | Kalınlık + yükseklik/çap oranı | trimesh | Tabana kavis; kalınlaştır; metal pim |
| 16 | Diş ve insert | Basılı diş < M5 hata; insert çevresi < 2 mm duvar uyarı | CAD özellikleri | CAD | Insert / gömme somun; duvarı artır |
| 17 | Minimum detay / yazı | < 2 mm detay uyarı; < w detay basılmaz | Kalınlık (dış yönlü) ve kesit | trimesh | Büyüt; ince nozül; oymayı derinleştir |
| 18 | Fil ayağı | Tablaya değen keskin kenar + geçme yüzeyi | Taban kenarlarında pah var mı | CAD / kenar açıları | 45° pah; telafi 0,2 mm |
| 19 | Katman yüksekliği uyumu | h < 0,8·d; dikey ölçüler h'nin katı | Profil + z ölçüleri | Kural | h'yi düşür; ölçüyü yuvarla |
| 20 | Malzeme-donanım uyumu | PA-CF: sertleştirilmiş nozül; ABS/ASA: kabin | Profil | Kural | Nozül/malzeme değiştir |

---

## 10. Önerilen araç yığını

| Katman | Seçim | Gerekçe |
|---|---|---|
| Çekirdek geometri | **trimesh** (MIT) + numpy, scipy, shapely | Ölçümlerin çoğunu karşılıyor; yerel testte doğru |
| Geçerlilik kapısı, boolean, bölme, boşluk | **manifold3d** (Apache-2.0) | Manifold garantisi; `status`, `decompose`, `split_by_plane`, `min_gap`, `simplify` |
| Onarım, teşhis, Hausdorff | **PyMeshLab** (GPL-3.0), ayrı süreçte CLI olarak | Öz-kesişim seçimi, delik kapama, alpha wrap, mesafe ölçümü tek pakette |
| Voxel yeniden kurma, hızlı kalınlık | **MeshLib** yalnız isteğe bağlı eklenti | Teknik olarak güçlü ve hızlı, ama lisansı ticari kullanımı yasaklıyor |
| Yön | Kendi aday + skor uygulamamız; karşılaştırma için Tweaker-3 ve slicer `--orient` ayrı süreçte | Tweaker dayanım/yüzeyi kapsamıyor ve GPL |
| Kesin süre, filament, destek, uyarılar | Mevcut slicer MCP'si (Creality Print) | Tek doğruluk kaynağı dilimleyici |
| Bölme | manifold3d üzerine kendi uygulamamız | pychop3d bakımı zayıf |
| Görsel | Çevrimdışı işleyici (ısı haritası), yalnız istek üzerine | Token maliyeti |

Kullanmamayı önerdiklerim: admesh (bakım modu, yalnız STL), pymeshfix'i birincil onarım olarak (tek katı varsayımı, yerel testte bileşen kaybı), Open3D'yi çekirdek bağımlılık olarak (bu makinede sistem kitaplığı eksikliğiyle açılmadı; sağladığı ek ölçüm yok).

Lisans notu: GPL araçları ayrı süreç olarak çağırmanın dağıtım yükümlülüğü doğurup doğurmadığı hukuki bir sorudur; proje dağıtılacaksa netleştirilmeli. MeshLib'in "ticari olmayan" koşulu, proje ticarileşirse doğrudan engeldir.

---

## 11. Belirsizlikler ve boşluklar

- **Bambu Lab wiki** sayfaları (tasarım kılavuzu, malzeme tablosu, PA-CF ipuçları, otomatik yön) ödeme duvarı (HTTP 402) verdi; Bambu'ya ait hiçbir sayı birincil kaynaktan doğrulanmadı.
- **Hubs "tasarım kuralları" posteri** (köprü 10 mm, kabartma/oyma ölçüleri, pim çapı) açılamadı. Hubs'ın açabildiğim sayfaları köprü için 5 mm verir.
- **Köprü, devrilme, çarpılma** için evrensel eşik yok; önerilen değerler çıkarımdır, K2 Pro'da test baskısıyla kalibre edilmeli.
- **Z yönü dayanımı**: okuduğum tek ölçüm çalışması durum başına 2 numuneli. PETG, ASA, TPU, PA-CF için birincil veri okunamadı.
- **Malzeme büzülme yüzdeleri**: yalnız ABS (%1–2, Prusa) doğrulandı.
- **Isıyla çakma insert delik çapları** ve **damla delik açısı** birincil kaynaktan okunamadı.
- **Arachne varsayılan yüzdeleri** belgelerde yok; slicer profilinden okunmalı.
- **OrcaSlicer `--repair` ve `--orient`** yalnız wiki'den; bu makinede OrcaSlicer kurulu değil, denenmedi. Creality Print'in aynı bayrakları destekleyip desteklemediği bilinmiyor. PrusaSlicer CLI bayrakları yalnız eski kılavuz sayfalarında; güncel sürümde `--repair` sorunları bildiren forum iletileri var [arama özeti].
- **Onarım kıyası** tek sentetik örnek ve ayarlanmamış parametrelerle yapıldı; gerçek AI mesh'lerinde (Meshy, Tripo vb. çıktıları) 20–50 örnekli bir sınama şart. ManifoldPlus ve benzeri araçları incelemedim.
- **Tweaker-3** son commit tarihi ve teknik raporu alınamadı; bakım durumu belirsiz. Orca'nın yön kodunun Tweaker'dan türediği çıkarımdır.
- **arXiv 2603.22118 ve 2608.22128** ön baskıdır; ilki yalnız benzetimle değerlendirilmiş.
- **K2 Pro özellikleri** (300³ mm, nozül 300 °C, tabla 110 °C, kabin 60 °C) arama özetinden; Creality sayfasını ayrıca açmadım.
- **Reçine ve SLS** kuralları kapsam dışında kaldı.

---

## 12. Kaynaklar

Tasarım kuralları

- Hubs-FDM — How to design parts for FDM 3D printing: https://www.hubs.com/knowledge-base/how-design-parts-fdm-3d-printing/
- Hubs-FDM-Servis — FDM 3D printing service (yetenek ve tasarım tablosu): https://www.hubs.com/3d-printing/fdm/
- Hubs-Genel — Key design considerations for 3D printing: https://www.hubs.com/knowledge-base/key-design-considerations-3d-printing/
- Hubs-Snap — How to design snap-fit joints: https://www.hubs.com/knowledge-base/how-design-snap-fit-joints-3d-printing/
- Hubs-Vida — Threaded fasteners for 3D printed parts: https://www.hubs.com/knowledge-base/how-assemble-3d-printed-parts-threaded-fasteners/
- Hubs-Muhafaza — Enclosure design for 3D printing: https://www.hubs.com/knowledge-base/enclosure-design-3d-printing-step-step-guide/
- Prusa-Model — Modeling with 3D printing in mind: https://help.prusa3d.com/article/modeling-with-3d-printing-in-mind_164135
- Prusa-Katman — Layers and perimeters: https://help.prusa3d.com/article/layers-and-perimeters_1748
- Prusa-Dolgu — Infill: https://help.prusa3d.com/article/infill_42
- Prusa-Arachne — Arachne perimeter generator: https://help.prusa3d.com/article/arachne-perimeter-generator_352769
- Prusa-EFC — Elephant foot compensation: https://help.prusa3d.com/article/elephant-foot-compensation_114487
- Prusa-Köprü — Poor bridging: https://help.prusa3d.com/article/poor-bridging_1802
- Prusa-ABS: https://help.prusa3d.com/article/abs_2058
- Prusa-PETG: https://help.prusa3d.com/article/petg_2059
- Prusa-Flex — Flexible materials: https://help.prusa3d.com/article/flexible-materials_2057
- Prusa-Yön — Object orientation: https://help.prusa3d.com/article/object-orientation_1658
- Prusa-Kesme — Cut tool: https://help.prusa3d.com/article/cut-tool_1779
- Stratasys-DG — Stratasys Direct FDM Design Guide (DG_SDM_FDM_0725, 2025): https://www.stratasys.com/siteassets/sdm/content---website-storage/design-guides/dg_sdm_fdm_0725a.pdf
- Polymaker-Warp — Warping: https://wiki.polymaker.com/printing-tips/common-printing-issues/warping
- CNCKitchen — Gewindeeinsätze ipuçları: https://www.cnckitchen.com/blog/tipps-amp-tricks-fr-gewindeeinstze-im-3d-druck-3awey
- PMC6119930 — PLA ve ABS'de üretim parametrelerinin mekanik davranışa etkisi: https://pmc.ncbi.nlm.nih.gov/articles/PMC6119930/
- UniMelb — Modelling for FDM: https://ms-kb.msd.unimelb.edu.au/the-fablab/3d-printing/fdm/modelling-for-fdm
- Core-Electronics — Designing FDM printed parts for manufacture: https://core-electronics.com.au/guides/designing-fdm-printed-parts-for-manufacture/
- PrintPal (üçüncü taraf, satıcı): https://printpal.io/docs/3d-printing-design-guide

Araçlar

- trimesh: https://github.com/mikedh/trimesh ; kalınlık işlevleri: https://trimesh.org/trimesh.proximity.html
- Manifold: https://github.com/elalish/manifold
- PyMeshLab: https://github.com/cnr-isti-vclab/PyMeshLab ; süzgeç listesi: https://pymeshlab.readthedocs.io/en/latest/filter_list.html
- MeshLib: https://github.com/MeshInspector/MeshLib ; MeshLib-Lisans: https://github.com/MeshInspector/MeshLib/blob/master/LICENSE
- pymeshfix: https://github.com/pyvista/pymeshfix
- admesh: https://github.com/admesh/admesh
- CGAL-AlphaWrap: https://doc.cgal.org/latest/Alpha_wrap_3/index.html
- PyPI sürüm verileri (2026-12-01): https://pypi.org/pypi/trimesh/json ve aynı kalıpta manifold3d, pymeshlab, meshlib, open3d, libigl, pymeshfix, fast-simplification
- Meshy (satıcı yazısı): https://www.meshy.ai/blog/fix-non-manifold-edges-stl-repair

Yön, bölme, slicer

- Tweaker: https://github.com/ChristophSchranz/Tweaker-3 ; Tweaker-Kod: https://raw.githubusercontent.com/ChristophSchranz/Tweaker-3/master/MeshTweaker.py
- Orca-Orient-Kod: https://raw.githubusercontent.com/SoftFever/OrcaSlicer/main/src/libslic3r/Orient.cpp ve https://raw.githubusercontent.com/SoftFever/OrcaSlicer/main/src/libslic3r/Orient.hpp
- Orca-CLI-Eylem: https://www.orcaslicer.com/wiki/cli/cli_actions
- Orca-CLI-Dönüşüm: https://www.orcaslicer.com/wiki/cli/cli_transform
- Bambu-CLI: https://github.com/bambulab/BambuStudio/wiki/Command-Line-Usage
- Orca-Brim: https://www.orcaslicer.com/wiki/print_settings/others/others_settings_brim ; Orca-Brim-Kod: https://raw.githubusercontent.com/SoftFever/OrcaSlicer/main/src/libslic3r/Brim.cpp
- Orca-Destek: https://www.orcaslicer.com/wiki/print_settings/support/support_settings_support
- Orca-Duvar: https://www.orcaslicer.com/wiki/print_settings/strength/strength_settings_walls
- Orca-WallGen: https://www.orcaslicer.com/wiki/print_settings/quality/quality_settings_wall_generator
- Orca-Sarkma: https://www.orcaslicer.com/wiki/print_settings/speed/speed_settings_overhang_speed
- OrcaSlicer sürümleri (2.5.3): https://github.com/OrcaSlicer/OrcaSlicer/releases
- MDPI-Yön — Di Angelo, Di Stefano, Guardiani, yapı yönü derlemesi: https://www.mdpi.com/2504-4494/4/3/71
- pychop3d: https://github.com/gregstarr/pychop3d
- Chopper makalesi (açılamadı): https://gfx.cs.princeton.edu/pubs/Luo_2012_CPM/chopper.pdf

Ayar önerisi ve rapor biçimi

- arXiv-2603.22118 — Samani ve Atkeson, LLMs as Tuning Experts for FDM Print Configuration Selection: https://arxiv.org/abs/2603.22118 (tam metin: https://arxiv.org/html/2603.22118v1)
- arXiv-2608.22128 — Du, Zheng, Zhang, Task-Driven 3D Printability Assistance: https://arxiv.org/abs/2608.22128
- Anthropic-Araç — Writing tools for agents: https://www.anthropic.com/engineering/writing-tools-for-agents
- Anthropic-Görüntü — Vision belgeleri: https://platform.claude.com/docs/en/build-with-claude/vision

Açılamayan (402/403/404) ve bu yüzden kullanılmayan sayfalar: Bambu Lab wiki (dört sayfa), Markforged heat-set insert yazısı, ResearchGate Tweaker teknik raporu, Protolabs FDM tasarım kılavuzu sayfası, Hubs tasarım kuralları posteri, Louisville/Hydra Research kural sayfası.

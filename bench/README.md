# CAD kıyaslama seti (Görev 0.2, 2.0 sürümü)

Üç çekirdeğin (build123d, OpenSCAD, SolidCraft) aynı parçaları modellemesini ve sonucun çekirdekten bağımsız, mesh üzerinden hakemlenmesini sağlar. Hakem yalnızca STL'e bakar: hangi çekirdeğin ürettiğini bilmez ve bilmesi gerekmez.

**2.0 ile gelenler:** (1) 12 parçalık *uzman* kademe (19–30); (2) hakeme beş yeni, isteğe bağlı kontrol: kesit alanı/çevresi, ışın kalınlığı/boşluğu, yüzey noktası, kütle merkezi, genus (delik sayısı). 01–18 ve `results/` olduğu gibi kalır; eski parçalarda hakemin çıktısı bit düzeyinde aynıdır (test kanıtı aşağıda).

## Klasör düzeni

| Yol | İçerik | Kim görür |
|---|---|---|
| `parts/NN-slug.md` | Modelleyene verilen tarif (ölçüler, konum, yön) | Modelleyen |
| `expected/NN-slug.json` | Hacim, sınır kutusu, katı/boş noktalar | Yalnızca hakem |
| `reference/NN-slug.py` | build123d referans modeli; beklenen değerleri bundan üretir | Yalnızca hakem |
| `validate.py` | Hakem CLI'si | Modelleyen çalıştırabilir |
| `test_validate.py` | Hakemin kendi testleri, 01–18 (pytest) | Geliştirici |
| `test_expert.py` | Yeni kontrollerin birim testleri, 01–18 eşdeğerlik kanıtı, 19–30 testleri | Geliştirici |
| `legacy/validate_v1.py` | Hakemin 2.0 öncesi donmuş kopyası (eşdeğerlik ve "eski hakem kaçırır mı" testleri için) | Geliştirici |
| `reference/_expert.py` | 19–30 için ortak yardımcılar ve beklenen değer üreticisi | Yalnızca hakem |
| `fixtures/openscad/NN-slug.scad` | Tariften bağımsız yazılmış, `$fn=32` OpenSCAD modelleri (yanlış-pozitif sınaması) | Yalnızca hakem |
| `results/<kernel>/NN.json` | Kayıtlar | Koşturan |

Zorluk: 01–06 kolay, 07–12 orta, 13–18 zor, 19–30 **uzman**. Zor düzey fillet + kabuk + desen + süpürme + dönel parçayı birlikte kullanır. Uzman kademe, ilk üç çekirdeğin 18/18 geçtiği sette ayırt edilemeyen şeyleri ayırt etmek için eklendi: baskı toleransları (0.2–0.4 mm boşluk), ince duvar (0.5–1.2 mm), küçük fillet (R1), bileşik açılar, standart ölçülerden hesap, helis, çok kesitli loft, eğri yüzeyde desen. Bu kademede tarif ölçüleri, eski setteki gibi, yuvarlanamaz; sapmanın yakalanması için hakeme yeni kontroller eklendi (aşağıda).

| # | Parça | Düzey | Öne çıkan özellik |
|---|---|---|---|
| 01 | montaj plakası | kolay | köşe yuvarlama, 4 delik |
| 02 | L braket | kolay | iki düzlemde delik |
| 03 | ara parça | kolay | pah, eksenel delik |
| 04 | kablo klipsi | kolay | açık halka, kulak |
| 05 | cepli blok | kolay | cep (köşe R2), 4 delik |
| 06 | havşalı plaka | kolay | 4 konik havşa |
| 07 | muhafaza tabanı | orta | kabuk, port, vida direkleri |
| 08 | muhafaza kapağı | orta | dudak, yuva deseni |
| 09 | duvar kancası | orta | içbükey fillet, delikler |
| 10 | nervürlü braket | orta | üçgen nervür, 2 düzlemde delik |
| 11 | boru adaptörü | orta | dönel profil, koni, kanal |
| 12 | ofset huni | orta | eğik loft (ruled) |
| 13 | havalandırmalı kutu | zor | fillet + kabuk + yuva deseni + direkler |
| 14 | oluklu düğme | zor | dönel + fillet + 12'li polar desen + D delik + küresel çukur |
| 15 | telefon standı | zor | eğik yüzey, yuva, köşe fillet |
| 16 | tel tutamak | zor | sweep (yay + doğru), ayaklar |
| 17 | kanatlı soğutucu | zor | 7'li doğrusal desen + fin kökü fillet |
| 18 | flanşlı gövde | zor | dönel + fillet + 6'lı polar delik + radyal delikler |
| 19 | geçmeli tırnak tutucu | uzman | 2 mm konsol kiriş, kanca profili, kök R1 içbükey fillet |
| 20 | yerinde baskılı pim | uzman | iki ayrı gövde, 0.3 radyal / 0.4 eksenel boşluk; temas = başarısız |
| 21 | canlı menteşeli plaka | uzman | 0.5 mm esnek bant (yarım daire oluk), R3 köşe |
| 22 | insert cepli vida direkleri | uzman | ısıl insert cebi (pah + kademeli kılavuz), kör vida deliği, direk dibi R1.5 |
| 23 | bileşik açılı delikli blok | uzman | 4 eğik delik (θ, φ ile verilmiş); vektör hesabı; delikler hiçbir eksene paralel değil |
| 24 | standart bağlantı elemanlı plaka | uzman | dolaylı tarif: M3 havşa (90°), M4 somun cebi (s + 0.2), M5 oblong; ölçüleri tablodan hesapla |
| 25 | zincir filletli blok | uzman | R6 / R2 / R1 / 1×1 pah, kapalı teğet kenar zincirleri, oblong ağız fillet'i |
| 26 | basma yayı | uzman | helis süpürme (5 devir, Ø1.8 tel, yola dik kesit), analitik hacim πr²L |
| 27 | kare–daire geçiş adaptörü | uzman | 3 kesitli ruled loft, 2 mm duvarlı içi boş, flanş + delikler |
| 28 | çukur desenli manşon | uzman | eğri yüzeyde 3×12 kaydırmalı küresel çukur (36), radyal delikler |
| 29 | nervürlü havalandırmalı tepsi | uzman | 1.2 mm kabuk + 2 iç nervür + 4 vida direği + 12 yuva + R1.5 alt fillet |
| 30 | referans düzlemli braket | uzman | A/B/C referansları, eşit aralık hesabı, PCD deseni, asimetrik kulak |

**Uzman kademenin yükü.** OpenSCAD'in yerleşik komutlarıyla yapısal olarak zor olanlar: 25 (gerçek fillet zinciri), 26 (süpürme/helis), 27 (loft; `hull()` ile mümkün ama kesit tanımının tam karşılığı gerekir); orta düzeyde zorlayanlar 19, 22, 29 (içbükey/alt fillet'i elle profilden çıkarma). Çekirdekten bağımsız, akıl yürütme/ölçü hesabı ağırlıklı olanlar: 20 (boşluk aritmetiği), 23 (birim vektör, açılar), 24 (standart tablodan çap/derinlik/altıgen köşe hesabı), 30 (eşit aralık, referans zinciri, PCD koordinatı).

Bozuk varyantlar (parça başına ≥ 3; **koyu** = eski hakemin kaçırdığı, yeni kontrollerin yakaladığı incelikte):

| # | Varyantlar |
|---|---|
| 19 | **kiriş 2.4**, **kök fillet R2**, **kanca 0.8 alçakta**, **delik Ø4.4** |
| 20 | **radyal boşluk 0.1**, **radyal boşluk 0.5**, **eksenel boşluk 0.2**, **pim 0.15 kaçık**, pim bloğa kaynamış |
| 21 | **bant 0.8**, **bant 0.3**, **oluk R1**, **köşe R2** |
| 22 | **insert Ø4.6**, **insert 0.4 derin**, **vida deliği Ø2.9**, **fillet yok**, insert 1 mm sığ |
| 23 | **delik 1 θ 22.8°**, **delik 3 Ø5.4**, **delik 2 φ 146.5°**, **delik 4 ε 29.4°**, delik 1 ters yöne |
| 24 | **havşa 82°**, **somun cebi 7.0**, **cep 30° dönük**, **geçiş Ø3.6**, havşa üstü Ø6.3 |
| 25 | **üst fillet R1**, **ağız fillet R2**, **pah 0.5**, **köşe R5**, ağız fillet'i yok |
| 26 | **hatve 5.05**, **ortalama yarıçap 7.1**, sol elli, tel Ø2.0, 4 devir |
| 27 | **orta kesit Z = 16**, **flanş delikleri Ø4.9**, **orta köşe R8**, duvar 2.4 |
| 28 | **çukur R2.65**, **radyal delik Ø3.4**, kaydırma yok, sıra aralığı 9 |
| 29 | **yuva 2.0**, **nervür 11 yüksek**, **direk deliği Ø2.9**, **alt fillet R0.5**, duvar 1.5 |
| 30 | **delik aralığı 13.8**, **PCD yarıçapı 9.4**, **duvar delikleri 0.5 aşağıda**, PCD 30° dönük, kulak deliği 1 mm kaçık |

## Protokol

1. Modelleyen (insan ya da agent) **yalnızca** `parts/NN-slug.md` dosyasını görür. `expected/`, `reference/`, `validate.py`'nin `--verbose` çıktısı ve `test_validate.py` modelleyenden saklanır. Çekirdeğe özel ipucu verilmez; her çekirdek kendi dokümantasyonunu kullanabilir.
2. Çıktı bir STL dosyasıdır (mm, Z yukarı, tarifteki mutlak koordinatlar). Eğri yüzeylerde en az 32 segment/çember (OpenSCAD için `$fn >= 32`).
3. Her parça için **en fazla 3 gönderim**. Gönderim = `validate.py`'nin (verbose'suz) çalıştırılması. Modelleyen yalnızca kategori sonucunu görür: örneğin `"solid_points":"fail"` der ki bir katı nokta tutmadı ama hangisi olduğunu söylemez. Üçüncü gönderimde geçmeyen parça "başarısız" sayılır.
4. Kayıt: `results/<kernel>/NN.json`, `<kernel>` ∈ `build123d | openscad | solidcraft`.

```json
{
  "part": "07-enclosure-base",
  "kernel": "openscad",
  "submissions": 2,
  "passed": true,
  "final_checks": {"watertight": "pass", "volume": "pass", "bbox": "pass", "solid_points": "pass", "void_points": "pass"},
  "duration_s": 412.7,
  "notes": "ilk gönderimde port 2 mm yukarıdaydı"
}
```

`submissions`: yapılan gönderim sayısı (1–3). `passed`: son gönderim geçtiyse true. `duration_s`: tarifin verilmesinden geçen gönderime (ya da üçüncü başarısızlığa) kadar duvar saati. Çekirdek başına başarı oranı = geçen parça / 30 (01–18 için ayrıca / 18; eski sonuçlarla karşılaştırma bu alt kümeyle yapılır); ek olarak ilk gönderimde geçen sayısı raporlanır. `final_checks` yeni kontrolleri de içerir (yalnızca o parçanın beklenen dosyası istiyorsa). Token harcaması (Görev 0.3 ölçütü) aynı dosyaya `tokens` alanıyla eklenebilir; hakem bu alanı okumaz.

## Hakem

```
uv run bench/validate.py 07 model.stl            # repo kökünden
uv run validate.py 07-enclosure-base model.stl   # bench/ içinden
uv run bench/validate.py 07 model.stl --verbose  # yalnızca hakem
```

`validate.py` PEP 723 betik başlığı taşır (bağımlılıklar sabit sürümlü); `bench/` dışından da çalışır. Tek satır JSON basar, çıkış kodu geçti = 0, kaldı = 1, bilinmeyen parça = 2:

```json
{"part":"07-enclosure-base","pass":false,"checks":{"watertight":"pass","volume":"pass","bbox":"pass","solid_points":"fail","void_points":"pass"}}
```

Kontroller (`pass` / `fail` / `not_checked`):

| Anahtar | Ne sınar |
|---|---|
| `watertight` | Mesh su geçirir ve yönleri tutarlıdır, hacmi pozitiftir, bileşen sayısı beklenenle aynıdır (tüm parçalar için 1). Tümden ters normal düzeltilir, hata sayılmaz. |
| `volume` | Mesh hacmi, B-rep hacminin göreli toleransı içinde. |
| `bbox` | Sınır kutusunun 6 değeri de ±tol içinde (konum dahil). Açık mesh'te de hesaplanır. |
| `solid_points` | Beklenen noktaların tamamı malzemenin içinde. |
| `void_points` | Beklenen noktaların tamamı boşlukta (delik içi, cep, kabuk içi, özellik dışı). |

Su geçirmez olmayan mesh'te `volume`, `solid_points`, `void_points` `not_checked` olur ve genel sonuç `fail` olur. Okunamayan dosyada hepsi `not_checked`, `"error":"unreadable_mesh"` eklenir. `--verbose` `details` ekler: ölçülen hacim ve sınır kutusu, tutmayan noktaların koordinatı ve etiketi.

Nokta içeride mi sorusu, mesh üç farklı yönde ışın atılarak, çoğunluk oyuyla çözülür (tek yönlü ışın kenara denk gelirse yanılabilir).

### Yeni (isteğe bağlı) kontroller, 2.0

`expected/*.json` aşağıdaki anahtarlardan hangisini taşıyorsa, çıktıdaki `checks` yalnızca o anahtarları ekler. 01–18'de hiçbiri yoktur; çıktıları değişmez. Varsayılan çıktı yine yalnızca kategori bildirir (`"sections":"fail"` der, hangi düzlem ya da hangi sayı olduğunu söylemez). Mesh su geçirmezse beşi de `not_checked` olur.

| Anahtar | Ne ölçer | Neyi yakalar |
|---|---|---|
| `sections` | Verilen düzlemde (isteğe bağlı `window`: düzlem içi dikdörtgen) kesit **alanı** ve **çevresi**, beklenen ± mutlak tolerans. Kesit sınırı yüzey normalinden yönlendirilerek Green teoremiyle alan hesaplanır (delikler otomatik çıkar); pencere kenarının malzeme içinde kalan parçaları sarım sayısıyla eklenir. | Delik çapı, duvar kalınlığı, fillet/pah yarıçapı, cep çapı/derinliği (alanda kare, çevrede doğrusal etki). Pencere, tek bir deliğe, direğe ya da fillet bölgesine odaklanıp geri kalanın gürültüsünü atar. |
| `ray_thickness` | Dışarıdaki bir noktadan verilen yönde atılan ışının delikli/dolu aralıkları: `profile` = [dolu, boş, dolu, …] uzunlukları, `[]` = hiçbir şeye değmeden geçmeli; isteğe bağlı `first_hit` = ilk yüzeyin mutlak uzaklığı. Her ışın için 5 paralel ışın (merkez + 4 × 0.02 mm kaydırma) atılır; çoğunluk vuruş sayısı ve ortanca alınır, kenara denk gelen ışın sonucu bozamaz. | Duvar kalınlığı, **montaj boşluğu** (dolu–boş–dolu), konumlar (`first_hit`), yan yana fillet/pah profilini tarama. **Kaliper ışınları:** delik ekseni doğrultusunda, yarıçap − 0.15'te (boş geçmeli) ve + 0.15'te (dolu çarpmalı) 8 ışın: çap, konum ve eksen açısını delik boyunca ±0.15 mm'de ölçer. |
| `surface_points` | Verilen noktaların mesh yüzeyine en yakın uzaklığı ≤ `tol` (0.04–0.1 mm). Nokta tarifin tek anlamlı belirlediği yüzeyde seçilir. | Fillet (45° noktası, R'den %41 etkili), pah, koni (havşa), küre çukur, giriş elipsi; yani eğri yüzeyin yarıçapı/açısı. |
| `center_of_mass` | Mesh kütle merkezi (düzgün yoğunluk), beklenen ± tolerans (mm). | Asimetrik eksik/fazla özellik, genel kayma. |
| `topology` | Bileşenler üzerinden toplam genus (Euler karakteristiğinden): *geçen* delik sayısı. Kör delik sayılmaz. | Kör bırakılmış/delinmemiş delik, kapanmış delik, kaynamış parçalar. |

Beklenen değerlerin kaynağı mesh değil, **kesin B-rep** (düzlem/doğru ile boolean) olur; ayrıca ince bir mesh'te aynı hakem koduyla ölçülüp %0.2 (helis: %1.2) içinde uyuştuğu doğrulanır. Böylece hakem, kendi ürettiği değeri kendine karşı test etmiş olmaz. Uzman parçalarda `components` 1 olmak zorunda değildir (20'de 2: blok ve pim).

Pencere/kesit/ışın seçimi üç kuralla yapılır: (1) pencere kenarı hiçbir yüzeyle çakışmaz, kesit düzlemi bir yüzeyle çakışmaz (çakışan düzlem facet'ler hesaba alınmaz); (2) düzlem, çokgen köşelerinin simetri eksenine denk gelmesin diye 0.13/0.37 gibi dengesiz ofsetlerle seçilir; (3) ışın başlangıcı malzemenin dışındadır.


## Beklenen değerler nasıl üretildi

Elle hesap yok. Her `reference/NN-slug.py`, parçayı build123d ile modeller, `bench/.build/NN.stl` olarak dışa aktarır ve `expected/NN.json` dosyasını yazar (`cd bench/reference && uv run python NN-slug.py`). Betik üretim sırasında şunları doğrular, biri tutmazsa JSON yazılmaz:

- STL su geçirir, tek katı; STL hacmi ve sınır kutusu B-rep ile uyumlu,
- her nokta doğru tarafta ve yüzeye **en az 0.5 mm** uzakta (yüzeye yakın noktalar tessellation farkıyla yanlış çıkar),
- hacim, kapalı formüle sahip parçalarda formülle %0.5 içinde uyuşur.

Analitik çapraz doğrulama (B-rep hacmine göre fark): 01–12, 15, 16, 18 için ≤ %0.001; 17 için %0.12 (fin kökü fillet köşe yamaları formülde yok sayıldı). 13 ve 14 için pratik bir kapalı formül yoktur (fillet + kabuk, oluğun fillet'i kesmesi); orada tek kaynak B-rep hacmidir. Bu iki parçanın hacmi bu yüzden daha az bağımsız doğrulanmıştır.

Noktalar iki aileden oluşur: (1) her delik için eksen noktası, yarıçaptan 0.6 mm içeride dört boş nokta ve yarıçaptan 0.6 mm dışarıda dört katı nokta (delik kayarsa ya da çapı belirgin yanlışsa yakalar); (2) özellik başına tek tek (cep tabanı, yuva uçları, fillet dolgusu ve fillet dışı, kabuk boşluğu, eğik yüzeyin ön/arka tarafı). Her parçada ≥ 10 katı ve ≥ 9 boş nokta var (şart: 4+4).

### Uzman kademe (19–30) beklenen değerleri

`cd bench/reference && uv run python NN-slug.py` (NN ∈ 19…30). Her betik `build(shift, drop, **parametre)`, `SOLID`/`VOID`, `SECTIONS`, `RAYS`, `SURF`, `GENUS`, `VARIANTS`, `SUBTLE` tanımlar; yazma sırasında `reference/_expert.py` şunları doğrular (biri tutmazsa JSON yazılmaz):

- STL su geçirir ve bileşen sayısı beklenenle aynı (20'de 2); STL hacmi ve sınır kutusu B-rep ile uyumlu (%0.2; helis %1.2);
- nokta payı: her nokta doğru tarafta ve yüzeyden ≥ 0.5 mm;
- **kesit alanı/çevresi, ışın profilleri ve kütle merkezi kesin B-rep'ten** alınır (düzlem yüzü ya da doğru ile boolean); ince mesh'te hakem koduyla ölçülen değerle uyuşmazsa üretim durur (bu, ilk denemede 30 numaranın pencere kenarının bir yüzeyle çakıştığı hatayı yakaladı);
- yüzey noktaları ince mesh'e ≤ 0.01 mm uzaklıktadır; genus, mesh'ten hesaplanan değerle bildirilen değer aynıdır;
- analitik hacim (kapalı formül): 19–27 ve 30 için B-rep ile ≤ %0.001 (25'te Pappus + fillet kesit ağırlık merkezi, 27'de prismatoid formülü, 26'da tüp hacmi πr²L). 28 ve 29'da pratik formül yoktur.

**Bulgu:** build123d 0.13'ün `Shape.volume` değeri, çok sayıda küre/silindir kesişimi içeren 28'de ince mesh'e göre %0.47 küçüktü (14 839.6 yerine 14 767.7). Uzman beklenen değerler bu yüzden OCC'nin uyarlamalı integrali (`BRepGProp.VolumeProperties`, Eps = 1e-7) ile hesaplanır; mesh ile %0.045'e iner. 01–18 etkilenmez (hepsi analitik formülle ≤ %0.12 doğrulanmıştı).

## Tolerans seçimi

STL, eğriyi çokgenle yaklaşıkladığı için dairesel kesitin alanı ve dolayısıyla hacim küçülür (delik ise büyümüş görünür, etki ters yönde olur). n segmentli çokgenin alan oranı sin(2π/n)/(2π/n):

| n | kayıp |
|---|---|
| 16 | %2.6 |
| 24 | %1.2 |
| 32 | %0.64 |
| 64 | %0.16 |

- **Referans dışa aktarma:** `tolerance=0.002 mm`, `angular_tolerance=0.05 rad` (~125 segment/çember); STL hacmi B-rep'e göre ≤ %0.1 (12 numarada %0.07, en kötü).
- **Hacim toleransı: ±%2** (göreli, `expected/*.json` içinde `volume.tol_rel`). 32 segmentli (`$fn=32`, ~0.2 rad) modelleyen STL'inde ölçülen en kötü sapma %0.3 (11 numara); tolerans bunun yaklaşık 7 katıdır, çünkü modelleyen farklı tessellation seçebilir. Üst sınırı, "bir ölçü %3 büyük" hatasını yakalamak belirler: bir eksende %3 ölçeklemek hacmi tam %3 artırır, yani %2 tolerans her parçada yakalar (testlerle kanıtlı).
- **Sınır kutusu: ±0.3 mm** (mutlak). 32 segment ve tam çember köşeleri eksen üzerindeyse sapma yok; çokgen köşeleri eksende değilse en kötü r·(1−cos(π/n)) (R35 flanşta 32 segment için 0.17 mm). 0.3 mm bunu karşılar. Sınır kutusu tek başına yalnızca ≥ 10 mm'lik ölçüdeki %3 hatayı yakalar; ince ölçülerdeki %3 hata hacim kontrolüne (%3 > %2) kalır. Bu yüzden "en az 32 segment" tarifte zorunlu.
- **Nokta payı: yüzeyden ≥ 0.5 mm.** Referans noktaları 0.5 mm'den yakın yüzeye konmaz; 32 segmentli mesh'in en kötü kiriş sapması (R15'te 0.07 mm) bunun çok altındadır.

### Yeni kontrollerin toleransları (2.0)

Aynı ilke: tolerans, **dürüst** bir 32 segmentli mesh'in kaçınılmaz sapmasının üstünde, yakalanması istenen hatanın altında olmalı. Her giriş kendi toleransını taşır (`tol_area`, `tol_perimeter`, `tol`); aşağıdaki sınırlar, `test_expert.py`'nin bağımsız OpenSCAD (`$fn=32`) modelleriyle doğrulanmıştır.

- **Kesit alanı.** Çokgenleşmiş daire alanı %0.64 (n = 32) küçülür, delik büyür. Doğrusal kesitlerde (eksenden geçen düzlem, düz duvar) tolerans 0.1–0.15 mm²; dairesel kesitlerde pencere içindeki dairelerin alanının ≈ %1.5'u (0.25–1.0 mm²); büyük tamamlayıcı dairelerde (boru kesiti vb.) %0.5–1. Eğri bir duvarı kesen *dikey* düzlem pencere dışında bırakılır (R18'de kiriş sapması 0.09 mm, 40 mm yükseklikte 7 mm² gürültü yapar; bu yüzden 28'de dikey kesit yoktur).
- **Işın.** Düz ya da eksen yönündeki duvarlarda ±0.05–0.06 mm; eğri duvarı radyal kesen ışınlarda ±0.07–0.10 mm (kiriş sapması 0.005·R: R = 18'de 0.09). Kaliper ışınları yarıçap ±0.15'e konur; çokgen yüzey yarıçapı 0.005·r kadar içeridedir, bu yüzden kaliper yalnızca r ≤ 15 mm için kullanıldı.
- **Yüzey noktası.** ±0.04–0.06 mm; küre/fillet için kiriş sapması ≤ 0.02 mm. 45° fillet noktası R'ye 0.41·ΔR duyarlı: ΔR ≥ 0.12 mm yakalanır.
- **Kütle merkezi.** ±0.1–0.15 mm.
- **Genus.** Tam sayı; tessellation'dan bağımsız.

## Hakemin kendi sınavı

`cd bench && uv run pytest -q` şunları sınar (01–18; uzman kademe ve yeni kontroller için aşağıdaki "2.0" başlığına bakın):

- 18 referansın STL'i kendi beklenen değerinden geçer (ince ve ~31 segmentli kaba tessellation ile), JSON ile referans eşzamanlıdır, analitik hacim uyuşur, her parçanın `parts/` dosyası vardır ve cevap anahtarı kelimesi sızdırmaz;
- bozuk varyantlar **kalır** (her parça için): bir özellik 2 mm kaydırıldı, bir özellik silindi, her üç eksende bir boyut %3 büyütüldü, parça 1 mm ötelendi, mesh'e delik açıldı (watertight `fail`, diğerleri `not_checked`), iki bileşenli mesh, başka parçanın modeli;
- CLI sözleşmesi: tek satır, varsayılan çıktıda koordinat/etiket yok, çıkış kodları.

Her parçanın `build(shift=…, drop=…)` işlevi bu varyantları üretir. Kaydırılan özellik: 01, 02, 05, 06 ve 10'da 0 numaralı delik; 03'te eksenel delik; 04'te vida deliği; 07'de ilk direk deliği; 08'de ilk vida deliği; 09'da ilk plaka deliği; 11'de O-ring kanalı (Z yönünde); 12'de Ø6 delik; 13'te ilk direk deliği; 14'te D delik (Y yönünde); 15'te kablo yuvası; 16'da ilk ayak deliği; 17'de ilk montaj deliği (içe doğru); 18'de ilk cıvata deliği (radyal).

### Hakemin kendi sınavı, 2.0 (`test_expert.py`)

- **Birim testler (yeni kontroller).** Bilinen cevaplı sentetik mesh'ler: delikli blok, kör delik, boşluklu iki kutu. Kesit alanı/çevresi (pencereli, döndürülmüş pencereli, dikey düzlem), kenara denk gelen ışın, delikli/boşluklu profil, genus (kör delik 0, geçen delik 1, iki bileşen).
- **01–18 değişmedi.** 18 parçanın iyi (ince ve kaba), bozuk (kaydırılmış, eksik özellik, +%3 ölçek, 1 mm ötelenmiş, açık mesh) STL'leri hem donmuş `legacy/validate_v1.py` hem yeni `validate.py` ile `--verbose` ayrıntılarına kadar *aynı sözlüğü* verir; CLI satırı da aynı. Eski `test_validate.py` (226 test) dokunulmadan geçer.
- **Yanlış-pozitif sınaması.** Her uzman referans ince (0.002 mm / 0.05 rad), orta (0.02 / 0.1) ve kaba (1.0 / 0.2 rad, ≈ 31 segment) tessellation'da tüm kontrollerden geçer (26 ve 28'de ince seviye 0.006–0.01 mm, helis/küre boyutu için hafifletildi: `TESS`). Ayrıca `fixtures/openscad/` altındaki, tariften bağımsız elle yazılmış 9 OpenSCAD modeli (19, 20, 21, 22, 23, 24, 27, 29, 30; `$fn = 32`, çokgen köşeleri 0°'de) paketlenmiş OpenSCAD ile dışa aktarılıp hakemden geçirilir. Bu sınama ilk turda 22'nin bir kesit toleransının (0.2 mm²) 32 segmentli dürüst modeli reddettiğini gösterdi; tolerans 0.7'ye çıkarıldı.
- **Bozuk varyantlar kalır.** Her uzman parça için ≥ 3 varyant (toplam 56) yeni hakemden kalır; her parça için en az 1 varyant **eski hakemin geçirdiği, yeni kontrollerden birinin yakaladığı** inceliktedir (toplam 42 "ince" varyant; test hem eski hakemin geçtiğini hem yeni hakemde bir yeni anahtarın `fail` olduğunu doğrular). Genel bozmalar (2 mm kaydırma, özellik silme, 3 eksende +%3, 1 mm öteleme, açık mesh, fazladan bileşen) 12 parçaya da uygulanır. OpenSCAD modellerine de gerçekçi birer hata sokulur (kiriş 2.4, boşluk 0.1, cep 30° dönük, θ 0.8°, …) ve reddedilmeleri sınanır.
- **CLI.** Varsayılan çıktıda hiçbir sayı, koordinat, etiket ya da beklenen değer yoktur; yalnızca kategori.

## Bilinen sınırlar (hakem körlükleri)

- **Çözünürlük:** nokta payı ve %2 hacim toleransı yüzünden, bir deliğin çapındaki sapma yaklaşık ±1.2 mm'nin altındaysa, bir fillet yarıçapı ±0.5 mm civarında yanlışsa ya da ince bir ölçü (4 mm kalınlık) %3'ten az saparsa hakem yakalamaz. Bu bir CAD "çizim kontrolü" değil, işlevsel doğrulamadır.
- **Fillet/pah:** yalnızca ilgili köşede 1–2 nokta ile (≥0.5 mm payla) sınanır; yarıçap R1'den küçük olanlar sınanamaz, bu yüzden setteki en küçük fillet R2'dir.
- **Hacim/nokta kapsamayan şeyler:** iç yüzey kalitesi, yüzey normali, kenar keskinliği (keskin kenarın yuvarlatılması 0.5 mm'den küçükse), parçanın baskı yönü.
- **Elle sağlanan tek anlamlılık:** tarifler tek anlamlı olacak şekilde yazıldı; yine de modelleyen yorumlarsa (ör. 13'te iç taban fillet'ini 1 yerine 2 yapmak) hacim ve noktalar bunu hatalı sayar. Bu tasarım gereğidir; tarif eksikse tarif düzeltilir, tolerans genişletilmez.
- **Çekirdekler arası adalet:** bkz. aşağıdaki dönüş notları; OpenSCAD'in fillet ve sweep'te yapısal olarak zorlanacağı, SolidCraft'ın primitif + desen komutlarında avantajlı olacağı parçalar vardır. Bu sonuç raporlanmalıdır, düzeltilmemelidir.

### Kalan körlükler (2.0'dan sonra)

Yeni kontroller körlüğü küçülttü, kaldırmadı. Dürüst liste:

- **Yalnız ölçülen yerde görür.** Kesitler, ışınlar ve yüzey noktaları seçilmiş konumlardadır. Kaliper ışınları delik boyunca tüm uzunluğu tarar (iyi), ama fillet, pah ve eğri yüzeyler yalnızca birkaç düzlem/ışın/noktada sınanır; arada kalan yerel bir çukur ya da şişkinlik görünmez.
- **Çözünürlük.** Delik çapı: kaliper ışınlarıyla yarıçap ±0.15 (Ø ±0.3), pencereli kesit tanımlı deliklerde Ø ±0.1 civarı; kesit/ışın tanımsız bir deliğin Ø ±0.3'ten küçük sapması yakalanmaz. Fillet: 45° yüzey noktasıyla ΔR ≳ 0.12 mm; ΔR < 0.1 yakalanmaz. Duvar ve boşluk: ±0.05–0.10 mm (düz duvar), eğri duvarda ±0.10; 0.05 mm'lik fark ayırt edilmez. Bu, FDM için anlamlı sınırın altındadır ama 0.1 mm hatalı bir boşluk kararsızdır.
- **Eğri duvarda tessellation gürültüsü.** 32 segmentli bir çokgenin kirişi R·0.005 sapar (R = 18'de 0.09 mm); bu yüzden büyük yarıçaplı duvar kalınlıkları ve eğri duvarı kesen dikey kesitler gevşek tutuldu ya da hiç konmadı. Daha ince çözünürlük için hakem, modelleyenden daha fazla segment istemeli (`$fn ≥ 64`), bu da tarifleri değiştirirdi.
- **Fonksiyon ölçülmez.** Montaj, baskılanabilirlik (ilk katman, destek, köprü), yüzey normali, kenar keskinliği (0.3 mm altı), iç yüzey kalitesi. 20'de boşluk yalnızca bildirilen üç doğrultuda ve bir kesitte ölçülür; başka bir yerde kapanan boşluk (örn. kafanın alt yüzünde yerel bir çıkıntı) kaçabilir.
- **Çakışan özellikler.** İki hatanın birbirini götürmesi (bir delik hem 0.2 büyük hem 0.2 kaymış) ölçülen büyüklükleri tutturabilir; kaliper ışınları bunu çoğu zaman yakalar ama garanti değildir.
- **Genus tek sayıdır.** Hangi deliğin eksik olduğunu bilmez; iki hata (biri delik ekleyip biri çıkaran) birbirini götürebilir. Nokta kontrolleri bunu yakalar.
- **Kütle merkezi zayıf bir kontroldür** (simetrik parçalarda ve küçük özelliklerde 0.1 mm'nin altında tepki vermez); yalnızca eksik/fazla özellik ve kayma için ek güvence.
- **Referans doğruluğu.** Beklenen değerler build123d/OCC'den çıkar; 10/12 uzman parçada kapalı formülle ≤ %0.001 doğrulandı, 28 ve 29'da tek kaynak B-rep (28'de uyarlamalı integral, ince mesh ile %0.045). Tarif, referansın yaptığıyla aynı şeyi söylemiyorsa (aşağıda şüpheli parçalar) hakem haklı olarak modelleyeni cezalandırabilir; bu durumda tarif düzeltilir, tolerans gevşetilmez.
- **Tarif belirsizliği şüphesi (insan gözüyle gözden geçirilmedi):** 26 (tel uç yüzeylerinin yola dik olması; yatay kesen bir model hacmi ≈ %0.1 değiştirir, kütle merkezi tolerans sınırına yakın), 27 (kesitler arası "doğrusal geçiş" tanımı; hull ile aynı olduğu sayısal kanıtlı, ama modelleyen farklı yorumlayabilir), 23 (ε ve θ işaret kuralı), 24 (standart değerleri tablodan okuyup hesaplama; tablo tek kaynak yazıldı).

## Yeniden üretme

```
cd bench
for f in reference/[0-9][0-9]-*.py; do (cd reference && uv run python $(basename $f)); done   # expected/*.json (01–30)
uv run pytest -q
```

Yalnızca uzman kademeyi yeniden üretmek için: `cd bench/reference && for n in 19 20 21 22 23 24 25 26 27 28 29 30; do uv run python $n-*.py; done`. Tam paket 608 test (eski 226 + yeni 382) ve bu makinede ≈ 4.5 dakika sürer (eski 226 test ≈ 1 dakika; kalanı uzman parçaların tessellation/varyant derlemeleri).
Yalnızca eski seti sınamak için `uv run pytest -q test_validate.py`.

Sürümler `pyproject.toml` ve `uv.lock` ile sabittir (build123d 0.13.0, trimesh 5.2.2, numpy 2.5.5, manifold3d 3.5.5, scipy 1.18.1, rtree 1.4.1, pytest 9.2.0; Python 3.12). `validate.py` betik başlığındaki sürümler bunlarla aynı tutulmalıdır.

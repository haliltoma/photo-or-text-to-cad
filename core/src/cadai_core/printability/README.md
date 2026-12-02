# printability: basılabilirlik ölçümü ve baskı yönü seçimi

`analyze(mesh, setup, limits, calibration=None, intent=None, *, orientation=None)` saf bir ölçümdür:
STL (mm) + seçili yazıcı/malzeme/süreç → `PrintabilityReport`. Aynı girdi aynı raporu verir
(örnekleme tohumlu). `summarize(report)` ≤ 900 karakterlik Türkçe özeti üretir (yapay zekâ ve
kullanıcı aynı metni okur). Eşik, ağırlık ve kaynakları `thresholds.py` içinde veridir; her bulgunun
`method` alanı eşiğin kaynağını (profil alanı / kalibrasyon alanı / araştırma 05) söyler.

**Yön sözleşmesi** (`printing.py` açık bırakmıştı): `rpy_deg` = dışsal X, Y, Z dönüşleri,
`R = Rz(yaw)·Ry(pitch)·Rx(roll)`, model orijini çevresinde; sonra parça Z'de tablaya indirilir (X, Y
kaymaz). Bölgeler bu eksenlerde (mm).

## Yöntemler (hepsi seçilen yönde; 2,5B tarama = `raster.py`)
- **Tarama**: üçgenler XY ızgarasına izdüşürülür (hücre ≈ en uzun kenar/192, ≥ 0,2 mm; yön adaylarında /64),
  her hücrede Z'de "madde başlar/biter" aralıkları, katman doluluğu (katman = süreç katman yüksekliği).
  Doğruluk ±1 hücre; hücreden ince özellik kaybolabilir. Tutarsız hücreler atılır (gerçek parçalarda %0).
- **OVERHANG** (kesin): yüz normali ile dikey arası açı > `calibration.max_overhang_deg`; tablaya değen,
  tabladan 2 katman içindeki, iki ucu dayanaklı kısa köprü (≤ 2×`max_bridge_mm`) ve küçük boşluğun
  (≤ `max_bridge_mm` genişlik, iki yanı dolu: delik kemeri, yuva) tavanı olan yüzler sayılmaz. Alan ≥ 20 mm²
  ve destek hacmi ≥ 100 mm³ ise `needs_setting`, değilse `warning`. Rampalarda analitik alanla ±%3 içinde.
- **Destek hacmi**: sütun modeli (sarkan yüzün altından tablaya/alttaki yüzeye kadar hücre sütunları).
  Gövdeye oturan desteği fazla, ağaç desteğin tasarrufunu hiç hesaba katmaz: yönleri kıyaslamak içindir.
- **BRIDGE** (yaklaşık): katman başına altı boş, iki ucu (hem bu hem alt katmanda) dolu satır/sütun
  açıklığı; uzunluk = hücre × sayı (±1 hücre; eğik köprüyü fazla ölçer). > sınır `warning`, > 2×sınır `needs_setting`.
- **FLOATING** (yaklaşık): önceki katmanla örtüşmeyen kesit parçası (ilk 3 katman ve < 1 mm² hariç).
- **THIN_WALL / SMALL_FEATURE**: yüzeyden seçilen 4 000–20 000 örnekten (≈1 mm aralık, tohum 0) içe,
  2 hat genişliği uzunluğunda kısa ışın; karşı yüz ≤ 25° paralelse duvar. Paralel kalınlık ±0,05 mm
  (kutularda ölçüldü). İki teğet yönde de ince ise pim/çıkıntı (`SMALL_FEATURE`). Kümeler ≥ 3 (pim ≥ 2) örnek.
- **BED_CONTACT / STABILITY**: tablaya değen yüz alanı / (hacim ÷ yükseklik) < 0,2; yükseklik / en dar
  taban boyutu ≥ 8; ağırlık merkezi (eş yoğunluk) temas dışbükey zarfının dışında mı.
- **SMALL_HOLE**: eksene dik 14 kesitte kapalı dairesel halkalar (dairesellik ≥ 0,85); çap − `hole_shrink_mm`.
  Dikey < 2 mm, yatay < 3 mm. `approximate`.
- **WARPING**: ilk katman izinin köşegeni ve ≤ 100° dışbükey köşe; malzeme sınıfı filament adının
  sözcüklerinden (ABS/ASA/PA/PC ⇒ 80 mm, PLA/PETG/TPU ⇒ 160 mm `info`); bilinmiyorsa `approximate`.
- **LAYER_HEIGHT, BUILD_VOLUME**: profilden; sığma Z çevresinde 5° adımla aranır (uzun çubuk köşegene yatar).
- **MESH**: su geçirmez, tutarlı, pozitif hacim değilse tek `blocking` bulgu; başka bulgu üretilmez.

## Yön seçimi (`orient.py`)
Adaylar: modellendiği gibi, 5 eksen yönü, dışbükey zarfın büyük yüzleri (≤ 24; ≤ 4° ve ≤ 3° tekrarlar
atılır, simetrik kopyalar raporda tekrarlanmaz). Puan = Σ ağırlık × terim (`WEIGHTS`): destek, sarkan alan,
taban, yükseklik, kararlılık, devrilme, sığmama; `appearance_matters` sarkan alan ve basamaklanma ekler;
`load` metninden okunan eksenin yapı Z'sine paralelliği cezalanır (X/Y/Z, dikey = Z, yatay = X ve Y;
okunamazsa söylenir, puana karışmaz). `orientation_notes` yalnızca gösterilir.

## Bilinen yaklaşıklıklar ve KÖR NOKTALAR
- Yük yönü serbest metinden okunur; sayısal yük, gerilme, dolgu ve çevre sayısı hesaba katılmaz.
- Görünür yüz bilinmez: `appearance_matters` tüm sarkan yüzeyi görünür sayar.
- Geçme boşluğu (`CLEARANCE`), diş, snap-fit, fil ayağı, parçalar arası mesafe ölçülmez.
- Eğik eksenli delikler, hücreden ince detaylar, 1 mm'den küçük örnek aralığına düşen ince bölgeler kaçabilir.
- Yön adayları eşit yoğunluk ve düz yüz varsayar; yüzey kalitesi (merdiven) yalnızca kaba terimdir.
- Çarpılma, devrilme ve köprü eşikleri yayımlanmış değil [çıkarım]; kalibrasyon ister. Süre/filament
  tahmini yoktur (kesin değer dilimleyiciden gelir).
- Isı haritası (`overhang_faces`, `thin_wall_regions`) yalnızca veridir; yüz indeksleri STL dosya sırasındadır.

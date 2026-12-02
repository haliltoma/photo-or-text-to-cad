# Hat değerlendirmesi — birleşik sonuç (tur 1)

**Tarih:** 2026-12-02 · 30 parça, üç agent (Sonnet), gerçek hat + gerçek MCP. Teslim edilen her STL ana oturumda bağımsız hakemle (`bench/validate.py`) yeniden yargılandı; tablo o koşunun sonucudur.

| Ölçü | Sonuç |
|---|---|
| Hat tamamlandı | 26 / 30 |
| Tamamlananlardan bağımsız hakemden geçen | 25 / 26 |
| Sessiz hata (hat "tamamlandı", hakem "kaldı") | 1 (parça 28) |
| Hat tamamlanamadı | 4 (11, 14, 20, 23): dördünde de model doğruydu, görsel kapı yanlış alarm verdi |
| Model gönderimi | 36 (parça başına 1,2) |
| MCP metni | yaklaşık 586 bin karakter (parça başına yaklaşık 19,5 bin) + kılavuzlar 10,4 bin (oturum başına bir kez) |

## Sessiz hata (28, çukur desenli manşon)

Geometri doğru. Teslim edilen STL'de 36 küresel çukurun kutuplarından gelen 32 sıfır alanlı üçgen var; sayısal doğrulama bunları atıp yargılıyor, teslim ise temizlenmemiş dosyayı veriyordu. Temizlenmiş dosya hakemin on kontrolünden geçiyor. Aynı kusur parça 14'ün ara STL'inde de var.

**Kök neden:** doğrulanan dosya ile teslim edilen dosya aynı değil.

## Yanlış alarmlar (model doğru, kapı kaldı)

| Kök neden | Parçalar |
|---|---|
| Görsel denetim listesi, dört görünümün hiçbirinde görünmeyen özellikleri soruyor (alt yüzdeki kör delik, dolu delik, −X yüzündeki delik) | 11, 14, 20, 23 |
| Görsel listede "yerleşim" maddesi: render'da eksen yok, mutlak konum görülemez | 01 |
| Havşa, pah ve yuvarlatılmış ağızlı deliklerde "giriş yüzü" tanımı: hat silindirin başladığı yerden ölçüyor | 06, 22, 25 |
| Oluk, uzun delik, eş eksenli iç boşluk "fazladan delik" sayılıyor; özet bunları tarif edemiyor | 04, 21, 24, 25 |
| Eğik delik gruplaması yanlış ("3 eğik + 1 −Z") | 23 |

## Hattın yakaladığı gerçek hatalar

- 02: taban deliği boydan boya değildi (sayısal doğrulama).
- 18: ayar vidası delikleri kör bırakılmıştı; hacim toleransı görmedi, delik konumu yakaladı.
- 13, 22, 28: geçersiz model / API hatası (üretim kapısı).

## Bilinen kör noktalar

Küçük yuvarlatma ve pah yarıçapları, altıgen cep yönü ve köşe yarıçapları doğrudan ölçülmüyor; hacim ve özeti yazanın seçtiği noktalar koruyor. Hat özeti doğrular, tarifi değil.

## Kılavuz ve mesaj eksikleri

`add_input` biçimi; `walls` ve `sections` alanları; negatif ve adet parametreleri; pahlı ağızda giriş yüzü; onay kartında adet parametresinin "mm" görünmesi ve yuva/port/eksen bilgisinin eksikliği; `submit` yanıtının iş talebini yinelemesi; `detail=full`'ün 16,5 bin karakter dökmesi; geçersiz B-rep hatasının nedeni.

---

# Tur 2 (düzeltmelerden sonra, 12 parça)

**Tarih:** 2026-12-02 · tur 1'de sorun çıkan 12 parça, tek agent (Sonnet). Teslim edilen STL'ler ana oturumda bağımsız hakemle yeniden yargılandı.

| Ölçü | Sonuç |
|---|---|
| Hat tamamlandı | 9 / 12 |
| Tamamlananlardan bağımsız hakemden geçen | 9 / 9 |
| Sessiz hata | 0 |
| Hat tamamlanamadı | 3 (14, 20, 23) |
| MCP metni | parça başına ortalama 12,8 bin karakter (tur 1: 19,5 bin) |

## Düzelenler

- 28 (tur 1'in sessiz hatası): teslim STL'i hakemden geçti.
- 06, 22, 25, 24, 21, 04, 01: tur 1'de yanlış alarm veren yedi parça ilk gönderimde, yanlış alarmsız tamamlandı.
- 11: tamamlandı (bir yanlış alarmla, aşağıda).

## Yeni ve kalan kusurlar

| Kusur | Parçalar |
|---|---|
| **Çökme:** "görünmüyor" yanıtı takip turunda `ValueError: 'axis h1' is not a valid View`; `retry` ve `rerun` aynı çökmeye dönüyor, çalıştırma kurtarılamıyor | 14, 20, 28 (28 yeni çalıştırmayla tamamlandı) |
| Görünüm seçimi gerçek özetlerle eksik: alt görünüm, yakın kesit, 120° konumlu delik | 14, 20, 28 |
| Denetim listesi talimatı 1200 karakter sınırında kesiliyor; sayfa/görünüm ipuçları düşüyor | 28 |
| Eğik delikte giriş konumu silindirin başladığı yerden ölçülüyor (yanlış alarm) | 23 |
| Yuvaya açılan boydan boya delikte `through` tutarsız | 11 |

**Ders:** birim ve istasyon testleri yeşilken gerçek hatta çökme çıktı. Düzeltmeler artık gerçek hat üzerinden (daemon + MCP + gerçek arka uç) yeniden üreten testle başlıyor.

---

# Tur 3 (ikinci düzeltmelerden sonra, 8 parça)

**Tarih:** 2026-12-02 · tur 2'de sorun çıkan beş parça (14, 20, 23, 28, 11) ve kontrol grubu olarak üç parça (16, 19, 29); tek agent (Sonnet), önceki turların dosyalarını görmeden. Teslim edilen STL'ler ana oturumda bağımsız hakemle yeniden yargılandı.

| Ölçü | Sonuç |
|---|---|
| Hat tamamlandı | 8 / 8 |
| Bağımsız hakemden geçen | 8 / 8 |
| Sessiz hata | 0 |
| İlk model gönderiminde sayısal kapıdan geçen | 8 / 8 |
| "Görünmüyor" akışı | 4 parçada kullanıldı (11 madde); çökme yok; tek ek turda hepsi görüldü |
| MCP metni | parça başına ortalama 14,2 bin karakter |

## Kalan yanlış alarmlar (parça 29, kabuk + kaburga + direk + yuvalar)

- Ağzı iç yüzeyde olan delik (vida direğinin tepesi, Z=16): hat girişi sınır kutusunun üstünde (Z=22) ölçüyor.
- Keskin köşeli dikdörtgen yuvalar `slots[]` ile tarif edilemiyor (yalnızca yuvarlak uçlu uzun delik tanınıyor).
- Uzun özetlerde onay kartı kesiliyor.

## Kılavuz tutarsızlıkları

`PARAMS`'ta ek ad (kılavuz izin veriyor, talimat "tam bu adlar" diyor); delik ağzı "dış yüzey" tanımı iç ağızlarla çelişiyor; boş noktanın sınır kutusu içinde olması gerektiği yazmıyor; eksene dik (radyal) delikler "eğik" diye etiketleniyor.

## Üç turun toplamı

Otuz parçanın her biri en az bir turda gerçek hattan geçip bağımsız hakemden geçti. Son durumda bilinen sessiz hata yok.

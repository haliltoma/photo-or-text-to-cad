# 27 — Kare–daire geçiş adaptörü (uzman)

**Çıktı:** tek parça, içi boş katı gövde (duvarlı boru); STL, birim mm; eğri yüzeylerde en az 32 segment/çember (her köşe yayı için en az 8 segment).
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Altta kare, üstte neredeyse yuvarlak ağızlı, flanşlı hava kanalı geçişi. Gövde çok bölümlü bir loft (kesitler arası geçiş) ile tanımlıdır.

**Kesit tanımı.** Her kesit XY düzleminde (0, 0) merkezli bir *yuvarlatılmış karedir*: kenar uzunluğu s, dört köşesi yarıçap r yayla yuvarlatılmış (4 doğru parça + 4 çeyrek yay; doğru parçaların uzunluğu s − 2r). Ardışık iki kesit arasındaki yüzey, **doğrusal (ruled) geçiştir**: bir kesitteki her nokta, diğer kesitte aynı sırada karşılık gelen noktaya (aynı doğru parçasının aynı oransal noktasına, aynı yayın aynı açısal noktasına) düz çizgiyle bağlanır; Z ekseni boyunca s ve r doğrusal değişir. (Her iki kesit dışbükey olduğundan bu, iki kesitin dışbükey zarfı ile aynı şekli verir; Z'deki herhangi bir ara kesit de yine yuvarlatılmış karedir ve s ile r, komşu kesitlerin doğrusal ara değeridir.)

**Dış yüzey (flanşın üstünde, Z 0 … 30), üç kesit:**

| Z | s (kenar) | r (köşe yarıçapı) |
|---|---|---|
| 0 | 40 | 4 |
| 15 | 34 | 10 |
| 30 | 28 | 13.5 |

**İç boşluk:** dış yüzeyin duvar kalınlığı 2 olacak şekilde iç karşılığıdır: aynı Z'lerdeki kesitler s − 4 kenarlı ve r − 2 köşe yarıçaplıdır (Z = 0'da 36 / 2, Z = 15'te 30 / 8, Z = 30'da 24 / 11.5), yine doğrusal geçişle. İç boşluk Z = 30'daki üst ağızda açıktır ve aşağıda flanşı da baştan başa delerek alt yüzde (Z = −3) açılır; flanşın içinde boşluk 36 × 36, köşeleri R2 olan dikdörtgen prizmadır (Z −3 … 0 arası sabit kesit).

**Flanş:** X −28 … 28, Y −28 … 28, Z −3 … 0, dört dikey köşe kenarı R4 (köşe yayı merkezleri (±24, ±24)); gövdenin altına (Z = 0 düzlemi) yapışık, tek gövde.

**Flanş delikleri:** dört adet Ø4.5, Z ekseninde yalnız flanşı deler, merkezler (X, Y) = (24, 24), (−24, 24), (24, −24), (−24, −24).

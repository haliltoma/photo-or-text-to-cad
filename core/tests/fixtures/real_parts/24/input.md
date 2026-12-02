# 24 — Standart bağlantı elemanlı plaka (uzman)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Standart cıvata ve somunlar için delikleri olan düz plaka. Delik ölçülerini aşağıdaki standart tablodan ve verilen kurallardan kendin hesaplarsın; tarifte başka çap ya da derinlik yoktur.

- Plaka: X −35 … 35, Y −20 … 20, Z 0 … 6.

**Standart değerler (bu parçada geçerli olan tek kaynak):**

| Eleman | Değer |
|---|---|
| M3 havşa başlı vida (ISO 10642 / DIN 7991) | geçiş deliği Ø3.4; havşanın üst çapı (plaka üst yüzünde, Z = 6) Ø6.7; havşa tam açısı 90° (koni eksenle her iki yanda 45°); havşa, geçiş deliğinin çapına kadar iner, sonra silindirik delik devam eder |
| M4 altıgen somun (ISO 4032) | anahtar genişliği s = 7.0, kalınlık m = 3.2 |
| M4 geçiş deliği (orta seri, ISO 273) | Ø4.5 |
| M5 geçiş deliği (orta seri, ISO 273) | Ø5.5 |
| Somun cebi kuralı | cep anahtar genişliği = s + 0.2, cep derinliği = m + 0.3 |

**Delikler:**
1. İki adet M3 havşa başlı vida deliği, merkezler (X, Y) = (−25, 10) ve (−25, −10). Havşa üstten (Z = 6'dan) açılır; geçiş deliği baştan başa alt yüze kadar iner. Havşa derinliğini (Z = 6'dan aşağı), üst çap, geçiş çapı ve 90° açıdan hesapla.
2. Bir adet M4 somunlu bağlantı, merkez (X, Y) = (0, 0): Ø4.5 geçiş deliği plakayı baştan başa deler; altıgen somun cebi alt yüzden (Z = 0) yukarı doğru açılır. Altıgen düzgündür, merkezi (0, 0), iki karşılıklı köşesi X ekseni üzerindedir (köşeden köşeye ölçü X yönündedir), düz kenar çiftleri Y = ± yönünde durur. Cep ölçüleri yukarıdaki kurala göre hesaplanır; cep tabanı (tavanı) düzdür.
3. Bir adet M5 uzun delik (oblong), merkez (X, Y) = (25, 0), uzun ekseni Y yönünde. Genişliği M5 geçiş çapı kadardır; iki yarım dairenin merkezleri arası 8 mm'dir (merkezler (25, −4) ve (25, 4)). Plakayı baştan başa deler.

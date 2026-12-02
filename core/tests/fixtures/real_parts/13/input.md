# 13 — Havalandırmalı kutu (zor)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Yuvarlatılmış, kabuklu, havalandırma yuvalı ve vida direkli kutu (üstü açık). Fillet, kabuk ve desen birlikte kullanılır.

- Dış gövde: X −35 … 35, Y −25 … 25, Z 0 … 30. Dört dikey dış köşe kenarı R5; alt yüzün çevresindeki dört kenar R3 (R5 köşelerle birlikte kesintisiz yuvarlak alt çerçeve).
- Kabuk: üst yüz (Z = 30) açık; duvar ve taban kalınlığı her yerde 2 (içe ofset). İç boşluk: X −33 … 33, Y −23 … 23, Z 2 … 30; iç dikey köşeler R3, iç taban kenarları R1 (dış yüzeyle eş merkezli).
- Dört vida direği: dikey silindir, dış Ø7, Z 2 … 14. Merkezler (X, Y): (24, 14), (−24, 14), (24, −14), (−24, −14). Her direkte Ø2.8 kör delik: Z = 14'ten Z = 4'e (10 mm derin).
- Havalandırma deseni: yalnızca +Y duvarında (Y = 25 yüzü), altı yuva; her biri X yönünde 2 geniş, Z 9 … 21 (12 yüksek), dikdörtgen, köşeleri keskin, duvarı baştan başa keser. Yuva merkezleri X = −20, −12, −4, 4, 12, 20 (8 mm aralıkla). Diğer duvarlarda yuva yoktur.

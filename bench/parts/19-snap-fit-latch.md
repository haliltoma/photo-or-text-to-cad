# 19 — Geçmeli tırnak (snap-fit) tutucu (uzman)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir. Bu parçada ince ölçüler (2 mm kiriş, R1 fillet) işlevseldir; yuvarlama ya da "yaklaşık" ölçü kabul edilmez.

## Parça
Plakadan yükselen, ucunda kanca olan konsol kiriş. Kanca +X yönüne bakar.

- Taban plakası: X −25 … 25, Y −15 … 15, Z 0 … 5.
- Kiriş: X −1 … 1 (kalınlık tam 2), Y −5 … 5, Z 5 … 21 (plakanın üstünden başlar, üst yüzü Z = 21).
- Kanca: kirişin +X yüzüne (X = 1) eklenir, Y −5 … 5 boyunca sabit kesitlidir. XZ düzlemindeki kesiti dörtgendir, köşeleri (X, Z) = (1, 18), (2.5, 18), (2.5, 19), (1, 21). Yani alt yüz (tutma yüzü) Z = 18'de yataydır, uç yüz X = 2.5'te dikeydir (1 mm yüksek), üstte (2.5, 19) noktasından kirişin tepesine (1, 21) giden eğik giriş rampası vardır.
- Kiriş kökü fillet'i: kirişin plakayla birleştiği iki iç köşede (X = −1 ve X = +1 yüzlerinde, Z = 5 hizasında), Y −5 … 5 boyunca R1 içbükey fillet. Fillet çeyrek dairedir: X = −1 tarafında merkezi (X, Z) = (−2, 6), X = +1 tarafında (2, 6).
- Montaj delikleri: iki adet Ø4, Z ekseninde plakayı deler, merkezler (X, Y) = (18, 0) ve (−18, 0).

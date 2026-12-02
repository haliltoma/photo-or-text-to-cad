# 02 — L braket (kolay)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Yatay tabanı ve dikey duvarı olan, iki yüzeyden vidalanan L braket. İç köşede fillet yok.

- Taban: X 0 … 40, Y −15 … 15, Z 0 … 3.
- Duvar: X 0 … 3, Y −15 … 15, Z 0 … 40. Taban ve duvar tek gövdedir; duvarın arka yüzü X = 0, tabanın alt yüzü Z = 0 düzlemindedir.
- Taban delikleri: iki adet Ø5, Z ekseninde tabanı deler, merkezler (X, Y) = (25, 8) ve (25, −8).
- Duvar delikleri: iki adet Ø5, X ekseninde duvarı deler, merkezler (Y, Z) = (8, 25) ve (−8, 25).

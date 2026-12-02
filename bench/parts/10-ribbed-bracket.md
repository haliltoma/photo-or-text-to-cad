# 10 — Nervürlü braket (orta)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Tabanı ve dik duvarı iki nervürle desteklenmiş braket; fillet yok.

- Taban: X −30 … 30, Y −20 … 20, Z 0 … 4.
- Dik duvar: X −30 … 30, Y −20 … −16, Z 0 … 40 (tabanla birleşik; arka yüzü Y = −20).
- İki nervür, her biri 3 mm kalınlıkta: biri X 13.5 … 16.5, diğeri X −16.5 … −13.5. Nervür profili YZ düzleminde dik üçgendir; köşeleri (Y, Z) = (−16, 4), (14, 4), (−16, 34). Nervürler tabanın üst yüzüne ve dik duvarın ön yüzüne (Y = −16) birleşir.
- Taban delikleri: iki adet Ø5, Z ekseninde tabanı deler, merkezler (X, Y) = (22, 8) ve (−22, 8).
- Duvar delikleri: iki adet Ø5, Y ekseninde dik duvarı deler, merkezler (X, Z) = (22, 28) ve (−22, 28).

# 12 — Ofset huni (orta)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Büyük bir çıkıştan, yana kaymış küçük bir ağza geçen huni bloğu (loft).

- Alt kesit: Z = 0 düzleminde Ø30 daire, merkez (X, Y) = (0, 0).
- Üst kesit: Z = 25 düzleminde Ø16 daire, merkez (X, Y) = (0, 10).
- Aradaki yüzey doğrusal geçişlidir (düz çizgilerle birleştirilmiş, "ruled" loft): her Z yüksekliğindeki kesit bir dairedir; merkez ve yarıçap Z ile doğrusal değişir (eğik kesik koni). Gövde dolu bir kesik konidir.
- Delik: Z ekseninde Ø6, merkez (X, Y) = (0, 8), alt yüzden üst yüze tüm boy boyunca açık.

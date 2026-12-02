# 16 — Tel tutamak (zor)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
İki ayağından vidalanan, köprü biçimli dolu tel tutamak (süpürme / sweep).

- Tel: Ø8 dairesel kesitli dolu tel. Kesit merkezinin izlediği yol XZ düzleminde (Y = 0) yer alır ve sırayla şudur: (−30, 0, 0) → (−30, 0, 15) düz; merkezi (−20, 0, 15) olan R10 çeyrek yay ile (−20, 0, 25); düz (−20, 0, 25) → (20, 0, 25); merkezi (20, 0, 15) olan R10 çeyrek yay ile (30, 0, 15); düz (30, 0, 15) → (30, 0, 0). Yol teğet sürekli, tel uçları Z = 0 düzleminde düz kesilmiştir (uç yüzeyleri XY düzlemine paralel).
- Ayaklar: iki dikdörtgen plaka, X −45 … −15 ve X 15 … 45, Y −7 … 7, Z 0 … 3. Telin uçları ayak plakalarının içine girer (tek gövde).
- Ayak delikleri: dört adet Ø4, Z ekseninde plakaları deler, merkezler (X, Y) = (21, 0), (39, 0), (−21, 0), (−39, 0).

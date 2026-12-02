# 17 — Kanatlı soğutucu (zor)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Dört köşesinden vidalanan, yedi kanatlı alüminyum soğutucu. Kanat–taban birleşimleri yuvarlatılmıştır.

- Taban: X −25 … 25, Y −25 … 25, Z 0 … 4; dört dikey köşe kenarı R4.
- Kanatlar: yedi adet, her biri X yönünde 2 kalın, Y −15 … 15 (30 uzun), Z 4 … 24 (taban üstünden 20 yüksek), dikdörtgen. Kanat merkezleri X = −21, −14, −7, 0, 7, 14, 21 (7 mm aralık).
- Kanat–taban birleşimi: her kanadın tabanla birleştiği kapalı çevre (dört kenar: iki uzun yan, iki kısa uç) R2 ile yuvarlatılmış (içbükey fillet). Kanatların üst ve uç kenarları keskin.
- Montaj delikleri: dört adet Ø3.5, Z ekseninde tabanı deler, merkezler (X, Y) = (21, 21), (−21, 21), (21, −21), (−21, −21) (köşe yuvarlaklarıyla eş merkezli).

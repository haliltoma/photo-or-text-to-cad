# 26 — Basma yayı (uzman)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember (tel kesitinde en az 24 segment, helis boyunca en az 48 segment/devir).
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma.

## Parça
Tek parça helisel tel (sarmal yay). Yay ekseni Z, eksenin XY konumu (0, 0). Uç düzeltmesi, taban ya da halka yoktur; yalnızca helis boyunca süpürülmüş tel vardır.

**Tel yolu (helis, sağ elli):** parametre t, 0 … 10π (5 tam devir):

- x = 7 · cos t
- y = 7 · sin t
- z = 5 · t / (2π)

Yani ortalama yarıçap 7, hatve (devir başına yükselme) 5, yükseklik (merkez yolunun) 25, yolun başı (7, 0, 0), sonu (7, 0, 25). Z yukarı bakıldığında saat yönünün tersine yükselir (sağ elli).

**Tel kesiti:** Ø1.8 daire (yarıçap 0.9), her noktada yola **dik** düzlemdedir (yani tel, merkez yolu etrafında sabit yarıçaplı bir borudur; kesit eksene değil yola diktir). Tel uçları da yola dik düz kesim yüzeyleridir (başta t = 0, sonda t = 10π). Komşu devirler birbirine değmez (devirler arası net aralık hatveden büyüktür: 5 − 1.8 = 3.2 civarı).

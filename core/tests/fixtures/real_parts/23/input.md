# 23 — Bileşik açılı delikli blok (uzman)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Düz bir bloğu, farklı düzlemlerde eğik açılmış dört delik deler. Delik eksenleri hiçbir koordinat eksenine paralel değildir; delikler birbirini kesmez.

- Blok: X −25 … 25, Y −25 … 25, Z 0 … 30.

**Yön tanımı.** Her deliğin ekseni bir giriş noktasından geçen düz bir doğrudur ve delik bu doğru boyunca bloğu baştan başa deler (silindirik, dik kesitli, Ø verilen çapta; giriş ve çıkış yüzlerinde eliptik ağız oluşur). Delik 1–3 üst yüzden (Z = 30) girer. Bunların ekseninin birim vektörü, düşeyden (−Z yönünden) sapma açısı θ ve sapmanın XY düzlemindeki yönü φ (+X ekseninden saat yönünün tersine ölçülür) ile

d = (sin θ · cos φ, sin θ · sin φ, −cos θ)

şeklindedir; yani delik, girişten aşağı inerken XY düzleminde φ yönüne doğru kayar. Delik 4 yan yüzden (X = −25) girer ve yatayın altına doğru iner; ekseni, yatayın altındaki yükselme açısı ε ve yatay yönü φ ile

d = (cos ε · cos φ, cos ε · sin φ, −sin ε)

biçimindedir (ε = alt yönde pozitif açı).

| Delik | Çap | Giriş noktası (X, Y, Z) | Açılar |
|---|---|---|---|
| 1 | Ø5 | (−16, −14, 30) | θ = 22°, φ = 40° |
| 2 | Ø5 | (18, −16, 30) | θ = 28°, φ = 145° |
| 3 | Ø5 | (−10, 15, 30) | θ = 16°, φ = −80° |
| 4 | Ø5 | (−25, −4, 24) | ε = 30°, φ = 15° |

Delik eksenleri giriş noktalarından geçer; çapı delik eksenine dik ölçülür (yani giriş yüzündeki ağız Ø5'ten büyük elips olur, Ø5 daire değil). Delik 1–3 alt yüzden, delik 4 alt yüzden çıkar; hiçbiri başka bir yüzden dışarı taşmaz.

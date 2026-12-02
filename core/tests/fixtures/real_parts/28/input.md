# 28 — Çukur desenli manşon (uzman)

**Çıktı:** tek parça, dolu katı gövde (boru); STL, birim mm; eğri yüzeylerde en az 32 segment/çember (küresel çukurlarda meridyen ve enlem başına en az 24 segment).
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Dış yüzeyi küresel çukur deseniyle kaplı kısa boru (kavrama manşonu). Desen eğri yüzey üzerindedir.

- Boru: dış Ø36, iç Ø28 (duvar 4), Z 0 … 40, ekseni Z, merkezi (X, Y) = (0, 0). İki ucu da açıktır.
- Küresel çukurlar: her çukur, merkezi **dış silindir yüzeyinin üzerinde** (yani merkezin eksene uzaklığı tam 18) olan yarıçap 2.5'lik küreyle duvardan kesilen yuvadır (kürenin boru malzemesine giren kısmı çıkarılır). Böylece çukur en derin noktasında dış yüzeyden 2.5 mm içeridedir (eksenden 15.5 uzaklıkta), çukur tabanında duvarda 1.5 mm malzeme kalır.
- Çukur deseni, üç sıra, her sırada 12 çukur, çevrede 30° aralıkla. Sıralar Z = 10, Z = 20 ve Z = 30 düzlemindedir (küre merkezlerinin yüksekliği). Çukur merkezinin konumu açıyla verilir: (18 · cos φ, 18 · sin φ, Z); φ, +X ekseninden saat yönünün tersine ölçülür.
  - 1. sıra (Z = 10) ve 3. sıra (Z = 30): φ = 0°, 30°, 60°, … 330°.
  - 2. sıra (Z = 20): φ = 15°, 45°, 75°, … 345° (yani 15° kaydırılmış, çukurlar komşu sıraların arasına düşer).
- Radyal delikler: altı adet Ø3, Z = 37 yüksekliğinde, eksenleri radyal (eksene dik, eksene doğru), boru duvarını dıştan iç boşluğa kadar baştan başa deler. Delik yönleri φ = 0°, 60°, 120°, 180°, 240°, 300°.

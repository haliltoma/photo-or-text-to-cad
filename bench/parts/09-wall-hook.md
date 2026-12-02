# 09 — Duvar kancası (orta)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Duvara iki vidayla tutturulan J biçimli kanca. Profil XZ düzleminde çizilir ve Y yönünde Y −10 … 10 (20 mm genişlik) kalınlaştırılır.

- Arka plaka: X 0 … 4, Z 0 … 40 (duvara yaslanan yüz X = 0).
- Kol: X 4 … 32, Z 0 … 5 (alt yüzü plakanın alt yüzüyle aynı, Z = 0).
- Uç: X 26 … 32, Z 5 … 20 (kolun ucundan yukarı kalkar).
- Profildeki iki iç (içbükey) köşe R4 ile yuvarlatılır: plaka ön yüzü ile kol üst yüzünün birleştiği köşe (X = 4, Z = 5) ve kol üst yüzü ile uç iç yüzünün birleştiği köşe (X = 26, Z = 5). Diğer tüm kenarlar keskin.
- Plakada iki Ø4 delik, X ekseninde plakayı deler, Y = 0, Z = 12 ve Z = 32.

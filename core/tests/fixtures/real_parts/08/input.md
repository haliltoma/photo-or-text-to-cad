# 08 — Muhafaza kapağı (orta)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
07 numaralı kutunun iç boşluğuna oturan, havalandırma yuvalı kapak. Baskı yönünde (plaka altta, dudak yukarıda) modellenir.

- Plaka: X −30 … 30, Y −20 … 20, Z 0 … 2. Dört dikey köşe kenarı R4.
- Dudak (lip): plakanın üstünde Z 2 … 5. Dış sınır: X −27.8 … 27.8, Y −17.8 … 17.8, dikey köşeler R1.8. İç sınır: X −26.6 … 26.6, Y −16.6 … 16.6, dikey köşeler R0.6 (duvar kalınlığı 1.2). Dudağın içi plakaya kadar boştur; üstü açıktır.
- Dört vida deliği Ø3.2, Z ekseninde plakayı deler, merkezler (X, Y): (22, 12), (−22, 12), (22, −12), (−22, −12).
- Üç havalandırma yuvası, plakayı (Z 0 … 2) baştan başa keser: her biri X −10 … 10 (20 uzun), Y yönünde 2 geniş, dikdörtgen, köşeleri keskin. Merkez Y koordinatları: −6, 0, 6.

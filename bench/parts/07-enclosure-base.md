# 07 — Muhafaza tabanı (orta)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Elektronik kart için üstü açık kutu; portlu, dört vida direkli.

- Dış gövde: X −30 … 30, Y −20 … 20, Z 0 … 25. Dört dikey dış köşe kenarı R4.
- Kabuk: üst yüz (Z = 25) açık. Duvar kalınlığı 2, taban kalınlığı 2. İç boşluk: X −28 … 28, Y −18 … 18, Z 2 … 25; iç dikey köşeler R2; iç taban kenarları keskin.
- Port: +X duvarında dikdörtgen geçiş: Y −6 … 6, Z 10 … 16, duvarı (X 28 … 30) baştan başa keser.
- Dört vida direği: dikey silindir, dış Ø6, taban üst yüzünden (Z = 2) Z = 12'ye kadar. Merkezler (X, Y): (22, 12), (−22, 12), (22, −12), (−22, −12).
- Her direkte Ø2.5 kör delik: direğin üst yüzünden (Z = 12) aşağı Z = 4'e kadar (8 mm derin).

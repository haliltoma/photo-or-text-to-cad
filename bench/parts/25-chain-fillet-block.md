# 25 — Zincir filletli blok (uzman)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir. Bu parçada yarıçaplar işlevseldir: farklı kenar zincirlerinin farklı yarıçapları vardır, hiçbirini birbirine eşitleme.

## Parça
Yuvarlatılmış gövdeli, üst çevresi ve yuvası farklı yarıçaplarla yumuşatılmış, altı pahlı blok.

- Gövde (yuvarlamadan önce): X −30 … 30, Y −20 … 20, Z 0 … 16.
- Dört dikey köşe kenarı R6.
- Üst yüzün (Z = 16) dış çevresi: dikey köşe yaylarını da içeren, kesintisiz kapalı kenar zincirinin tamamı (4 doğru parça + 4 yay) R2 fillet ile yuvarlatılmış. Fillet, üst yüzden yana doğru kenarla teğet olarak iner (üst yüz düzlüğü çevreden 2 mm içeridedir, dış yan yüz ise Z = 14'ten aşağıda düzdür).
- Alt yüzün (Z = 0) dış çevresi: aynı zincirin tamamında 1 × 1 mm simetrik pah (alt yüzde çevreden 1 mm içeri, yan yüzde Z = 1'e kadar).
- Uzun delik (oblong, tüm kalınlığı baştan başa deler): genişlik 8 (Y yönünde), uzun ekseni X yönünde, yarım daire uçların merkezleri (X, Y) = (−7, 0) ve (7, 0) (toplam uzunluk 22). Üst yüzdeki ağız kenarının tamamı (2 doğru parça + 2 yay) R1 fillet ile yuvarlatılmış. Deliğin alt ağzı keskin kalır (alt yüzdeki pah yalnızca dış çevrededir).

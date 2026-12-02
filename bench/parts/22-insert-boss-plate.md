# 22 — Insert cepli vida direkleri (uzman)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
İki vida direkli plaka. Birinde M3 ısıl geçme (heat-set) insert için cep, diğerinde dişsiz (kendinden kılavuzlu plastik vidası için) kör delik vardır. Dişler modellenmez.

Plaka ve direkler:
- Plaka: X −30 … 30, Y −20 … 20, Z 0 … 3.
- İki direk: dikey silindir Ø9, Z 3 … 13 (10 mm yüksek), merkezler (X, Y) = (−15, 0) [direk A] ve (15, 0) [direk B]. Direkler plakayla tek gövdedir.
- Direk dibi fillet'i: her direğin plakayla birleştiği çember kenarda (Z = 3, yarıçap 4.5) R1.5 içbükey fillet.
- Köşe delikleri: dört adet Ø3.4 (M3 geçiş), Z ekseninde plakayı deler, merkezler (X, Y) = (25, 15), (−25, 15), (25, −15), (−25, −15).

Direk A, M3 insert cebi (cep ölçüleri aşağıdaki tablodan; direğin üst yüzünden, Z = 13'ten aşağı açılır):

| Özellik | Değer |
|---|---|
| Cep çapı | Ø4.2 |
| Cep derinliği | 6.0 (taban Z = 7, düz) |
| Ağız pahı | 0.4 × 45°: Z = 13'te cep yarıçapı 2.5, Z = 12.6'da 2.1'e iner (koni, sonra düz silindir) |
| Cep tabanı altı ek kılavuz delik | Ø2.5, ekseni aynı, Z 5 … 7 (2.0 derin, kör, tabanı düz) |

Direk B, M3 kendinden kılavuzlu vida deliği: Ø2.5, ekseni direk ekseni, Z = 13'ten Z = 5'e (8.0 derin, kör, tabanı düz). Ağzında pah yoktur.

Başka delik ya da pah yoktur.

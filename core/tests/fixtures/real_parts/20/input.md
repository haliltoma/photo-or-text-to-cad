# 20 — Yerinde baskılı pim bağlantısı (uzman)

**Çıktı:** iki ayrı katı gövde (blok ve pim) tek STL dosyasında, birbirine hiçbir yerde temas etmeden; birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Bir FDM yazıcıda tek seferde (montajsız) basılacak pimli menteşe örneği. Bu parçada boşluklar kritiktir: pim bloğa saplanıp kaynarsa ya da boşluk yanlışsa parça basılamaz ya da gevşek çalışır. Blok ve pim ayrı gövdelerdir; iki gövde de kendi başına kapalı ve tek parçadır.

**Blok:** X −20 … 20, Y −15 … 15, Z 0 … 10.
- Merkez deliği: Ø8.6, Z ekseninde bloğu baştan başa deler, merkez (X, Y) = (0, 0).
- İki montaj deliği: Ø3.4, Z ekseninde bloğu deler, merkezler (X, Y) = (15, 0) ve (−15, 0).

**Pim** (ekseni merkez deliğiyle aynı, X = 0, Y = 0):
- Şaft: Ø8.0, Z −2.4 … 12.4.
- Üst kafa: Ø14, Z 10.4 … 12.4 (şaftla tek gövde).
- Alt flanş: Ø14, Z −2.4 … −0.4 (şaftla tek gövde).

Sonuç olarak şaft ile merkez deliği arasında her yerde 0.3 mm radyal boşluk, kafa ve flanşla bloğun üst ve alt yüzü arasında 0.4 mm eksenel boşluk kalır. Pimin hiçbir yeri bloğa değmez; boşlukları ne kapat ne büyüt.

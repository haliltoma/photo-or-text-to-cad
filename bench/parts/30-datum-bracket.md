# 30 — Referans düzlemli simetrik braket (uzman)

**Çıktı:** tek parça, dolu katı gövde; STL, birim mm; eğri yüzeylerde en az 32 segment/çember.
**Koordinat sistemi:** Z yukarı, sağ-el sistemi (X sağa, Y ileriye). Aşağıdaki koordinatlar mutlaktır; parçayı bu konuma ve yöne yerleştir, kaydırma veya döndürme yapma. Belirtilmeyen kenarlar keskindir.

## Parça
Montaj plakası, arka duvarı, destek köşebentleri ve yükseltilmiş göbeği olan braket. Ölçüler farklı referans düzlemlerine göre verilmiştir; koordinatları kendin hesaplarsın. Referanslar: **A** = taban alt yüzü (Z = 0), **B** = simetri düzlemi (X = 0), **C** = arka yüz (Y = 0). Parça B düzlemine göre simetriktir; yalnızca sağ uçtaki kulak (aşağıda) bu simetriyi bozar.

**Ana gövde:**
- Taban plakası: X −45 … 45 (B'ye simetrik, toplam 90), Y 0 … 40 (C'den başlar), Z 0 … 6.
- Arka duvar: X −45 … 45, Y 0 … 6, Z 0 … 34 (taban ile tek gövde).
- Köşebentler (iki adet, B'ye simetrik): her biri 4 mm kalınlıkta; biri X 28 … 32, diğeri X −32 … −28. Profil (Y, Z) düzleminde dik üçgendir, köşeleri (Y, Z) = (6, 6), (26, 6), (6, 26) (taban üst yüzüne ve arka duvarın ön yüzüne, Y = 6, oturur).
- Göbek: dikey silindir Ø24, ekseni (X, Y) = (0, 20), Z 6 … 14 (taban üst yüzünden 8 yukarı; üst yüzü Z = 14), tabanla tek gövde.
- Sağ kulak: X 45 … 55, Y 12 … 24, Z 0 … 6 (taban plakasının sağ kenarına bitişik, tek gövde).

**Delikler:**
1. Taban delikleri: altı adet Ø5, Z ekseninde tabanı baştan başa deler. Ön kenardan (Y = 40) 6 mm geride, yani Y = 34. X yönünde eşit aralıklı: ilk delik merkezi sol uçtan (X = −45) 11 mm, son delik merkezi sağ uçtan (X = 45) 11 mm içeride; aralarındaki üç delik eşit aralıkla yerleşir (altı delik toplam). Aralık hesaplanır.
2. Duvar delikleri: üç adet Ø6, Y ekseninde arka duvarı baştan başa deler (Y 0 … 6). Merkez yüksekliği Z, duvarın üst kenarından (Z = 34) 12 mm aşağıdadır. X'te ortadaki delik B düzleminde, diğer ikisi ondan 22'şer mm sağda ve solda.
3. Göbek merkez deliği: Ø10, göbek ekseni boyunca, göbek ve tabanı baştan başa deler (Z 0 … 14).
4. Göbek cıvata deliği deseni: üç adet Ø3.4, Z ekseninde göbek ve tabanı baştan başa deler; merkezleri, göbek eksenini (0, 20) merkez alan Ø18 çember (yarıçap 9) üzerinde, açılar +X yönünden saat yönünün tersine 90°, 210°, 330°.
5. Kulak deliği: bir adet Ø5, Z ekseninde kulağı deler. Merkezi, kulağın dış kenarından (X = 55) 5 mm içeride ve kulağın Y genişliğinin tam ortasındadır.

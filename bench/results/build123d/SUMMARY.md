# build123d özeti
Geçen: 18/18. İlk gönderimde geçen: 16/18. Toplam gönderim: 20.
Başarısız parça yok. Süreler yaklaşık (toplu ölçüldü, parça başı kesin değil).

İlk gönderimde kalanlar
- 14: Sphere kutbu kesim içinde kalınca STL su geçirmez değil (B-rep geçerliydi). Çözüm Solid.make_sphere(..., Plane.YZ, -90, 90, 360).
- 16: ajan hatası; düzeltilmemiş dosya gönderildi (yol XY'de kaldı).

API zorlukları
- BuildLine(Plane.XZ) 2-tuple noktaları döndürmüyor; XY'de çizip wire().rotate(Axis.X, 90).
- path.wire bir yöntem: path.wire().
- Sphere'i rotation/Rot ile döndürmek boolean'ı geçersiz kıldı; küre kutbu kesim bölgesindeyse mesh açık kalıyor.
- Hole() mevcut Locations Z'sinden aşağı iner; Plane.XZ/YZ'de yerel y = Z, normal -Y/+X.
- add() kullanımdan kalkıyor (insert).
- Fillet için edges() konumla (center()) süzmek gerekiyor; assert ile sayı doğrulandı.

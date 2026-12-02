# OpenSCAD kolu özeti

- Sürüm: OpenSCAD 2026.11.30 (geliştirme anlık sürümü), `--backend=manifold`, `tools/openscad/OpenSCAD.app`.
- Sonuç: 18/18 geçti; ilk gönderimde 18/18; toplam 18 gönderim; başarısız parça yok.
- Süreler toplu ölçüldü (6'şarlı gruplar: 12 sn, 25 sn, 65 sn); JSON'daki duration_s parça başı yaklaşık değerdir.
- Fillet: içbükey fillet için "kare eksi daire" 2B profilini elle çıkardım (09, 17, 18). 17'de kanat-taban fillet'i
  için düz kenarlar linear_extrude, köşeler rotate_extrude(angle=90) ile süpürüldü. Dış yuvarlak köşe + alt kenar fillet'i
  (13) köşe başına rotate_extrude profili + hull ile elde edildi; iç kabuk aynı eksenli küçük yarıçaplı ikinci hull'un çıkarılmasıyla.
- Kabuk: yerleşik kabuk yok; dış gövde eksi eş merkezli iç gövde.
- Sweep: yerleşik sweep yok; 16'da düz silindirler + rotate_extrude(angle=90) tor dilimleri (yön hatası bir kez yerel ölçümde yakalandı).
- Loft: 12'de multmatrix ile eğilmiş koni (shear).
- En çok uğraştıran: sweep yön/eksen dönüşümleri (rotate_extrude Z ekseni etrafında; XZ düzlemine çevirme) ve 17'nin fillet halkası.

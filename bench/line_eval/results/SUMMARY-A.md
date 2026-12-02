# Hat degerlendirmesi A (parcalar 01,04,07,10,13,16,19,22,25,28)

| Parca | Hat tamam | Model gonderimi | Kalan kapilar | Hakem | Sessiz hata |
|---|---|---|---|---|---|
| 01 | evet | 1 | visual placement x2 (yanlis alarm) | gecti | hayir |
| 04 | evet | 1 | brief positive, holes.extra (ozet eksigi) | gecti | hayir |
| 07 | evet | 1 | - | gecti | hayir |
| 10 | evet | 1 | - | gecti | hayir |
| 13 | evet | 2 | build.ok (kendi hatam) | gecti | hayir |
| 16 | evet | 1 | - | gecti | hayir |
| 19 | evet | 1 | - | gecti | hayir |
| 22 | evet | 3 | build.ok x2 (kendi hatam), hole pos/depth (yanlis alarm) | gecti | hayir |
| 25 | evet | 1 | holes.extra, hole.position (yanlis alarm x2), brief.schema (kendi hatam) | gecti | hayir |
| 28 | evet | 2 | build.ok (gecersiz B-rep) | KALDI (watertight) | EVET |

Toplam: 10/10 hat tamamlandi, 14 model gonderimi, hakem 9/10 gecti, 1 sessiz hata (28). MCP metin karakteri toplam 203907 (01'de kilavuzlar 10375 ve ilk hatali calistirma dahil).

## Yanlis alarmlar (model dogruydu, kapi kaldi)
- 01: gorsel kontrol listesinde "placement" maddesi; render eksensiz oldugundan mutlak konum gorulemez. Durust ok:false -> kapi, rerun ayni verdict'i kullandi, 2. kalistan sonra kullaniciya "Devam et/Durdur" soruldu. Sonraki parcalarda sayisal kapiya dayanarak ok:true yazdim (notta aciklayarak).
- 22: 0.4x45 pahli cepte delik girisi/derinligi silindirik kisimdan olculuyor (12.6/5.6); tarif 13/6.0. Fix ipucu ("merkezi +0.4 kaydir") yaniltici.
- 25: oblong delik 2 adet Ø8 "fazladan delik" sayildi (oblong ozette ifade edilemiyor); sonra R1 agiz filleti yuzunden giris Z=15 olculdu (tarif 16).
- 04: ic bosluk (bore) "fazladan delik"; hat haklıydi (ozetim eksik) ama fix ipucu build'i gosteriyor, asil duzeltme ozet.

## Kacirilan hata
- 28 (cukurlu manson, 36 kure cukuru): teslim STL'i watertight degil; hakem bunu yakaladi. Ozet dogruydu (hacim 14767.4, delikler, noktalar), sayisal kapi B-rep uzerinden gecti. mesh_prep/printability "skipped" -> teslim mesh'i hicbir kapidan gecmedi. Sebep: kapi kor (STL watertight kontrolu yok), ozet degil.
- Hattin dogrulayamadigi kucuk ozellikler (19 R1 kok fillet'i, 22 pah, 25 fillet/pah) icin kapi yok; bu parcalarda hakem gecti ama hat bunu olcmedi.

## Yaniltici / eksik olanlar
- Negatif koordinatin parametre olamayacagi kilavuzda yok (brief.consistent.positive).
- Pahli/filletli agizli deliklerde "giris yuzu" tanimi ve es eksenli delik/oblong'un delik sayilmasi kilavuzda yok.
- Gorsel listede placement (eksensiz render) ve dolu parcalarda "cavity" maddesi anlamsiz.
- `line add_input` ornegi guide'da yok (hata mesajinda var); `rerun` eski verdict'i yeniden kullaniyor; `submit` yanitinda is istegi gereksiz tekrar ediliyor (token); ozet onayi yerlesimi/port/kulak gibi ozellikleri gostermiyor.
- Gecersiz B-rep icin hata mesaji nedeni soylemiyor.

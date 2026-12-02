# Hat değerlendirmesi B (parçalar 02, 05, 08, 11, 14, 17, 20, 23, 26, 29)

| Parça | Hat tamam | Model gönd. | Kalan kapı | Hakem | Sessiz hata |
|---|---|---|---|---|---|
| 02 l-bracket | evet | 3 (biri boşa) | numeric 2 (kendi hatam, yakalandı) | geçti | hayır |
| 05 pocket-block | evet | 1 | - | geçti | hayır |
| 08 enclosure-lid | evet | 1 | - | geçti | hayır |
| 11 pipe-adapter | HAYIR | 1 | görsel (yanlış alarm) | geçti* | - |
| 14 fluted-knob | HAYIR | 1 | görsel (yanlış alarm) | KALDI* (watertight) | - |
| 17 finned-heatsink | evet | 1 | - | geçti | hayır |
| 20 print-in-place-pin | HAYIR | 1 | görsel (yanlış alarm) | geçti* | - |
| 23 compound-angle-block | HAYIR | 1 | görsel (yanlış alarm) | geçti* | - |
| 26 compression-spring | evet | 1 | - | geçti | hayır |
| 29 ribbed-vented-tray | evet | 1 | - | geçti | hayır |

(*) Teslim STL yok; hakem bilgi amacıyla build aşaması STL'i üzerinde bir kez çalıştırıldı. Not: 11'de ilk validate çağrısı yanlış yola gitti (unreadable_mesh, geçersiz), sonra build STL ile bir kez daha çalıştırdım.

Toplam: 6/10 tamamlandı, 4/10 görsel kapıda takıldı. Tamamlananların hepsi hakemden geçti: sessiz hata 0/6. MCP metni (parçalara ait) 195094 karakter, ayrıca 4 kılavuz 10375.

## Yanlış alarmlar (model doğru, kapı kaldı): 11, 14, 20, 23
Hepsi aynı kök neden: görsel kontrol listesi, render'da gösterilemeyen deliği sayıyor. Render yalnızca iso/ön/üst/sağ veriyor; alt yüzdeki kör delik (11 alt yuva, 14 D mil), pimle dolu delik (20 merkez delik) ve -X yüzündeki delik (23) hiçbir görünüşte yok. Kesit sayfası ancak "boşluk/cep" varsayılan bir ifade ile geldi; 11 ve 14'te hiç üretilmedi (14'te sections beklentisi versem de). Dürüst ok:false -> HALT; fix önerisi "modeli değiştir" yanlış yönlendiriyor. rerun station=visual_verify yeni iş istemiyor (eski hükmü yeniden değerlendiriyor); rerun build sonrası hat kullanıcıya visual_review soruyor, "Devam et" dedim ama hat yine halted: "yalnız uygulamadaki kullanıcı kabul edebilir". Öneri: alt görünüş ekle, kesit sayfasını kör delik/çıkış içeren parçalarda da üret, ya da görünmeyen delikleri kontrol listesinden çıkar/"not checked" say.
Ek kusur (23): kontrol listesi "3 eğik + 1 -Z delik" diyor, oysa dört delik de eğik.

## Kaçırılan hata
14: hat çıktısı build STL (stations/03-build/attempt-5/build/model.stl) hakemce watertight=fail, trimesh de is_watertight=False. numeric_verify geçti (hacim 11192.5, beklenen 11193.6); mesh_prep atlandı. Kapı mesh kapalılığına bakmıyor. Sessiz hata sayılmadı çünkü hat tamamlanmadı, ama tamamlansaydı bozuk STL teslim edilirdi. Neden: kapı kör değildi, ilgili kontrol hattın yolunda yok (mesh_prep skipped). Küresel çukur + R3 fillet + oluk kesişimi olası kaynak.

## Yanıltıcı / eksik
- brief kılavuzu: sections alanı (id, point, normal, area_mm2) anlatılmıyor, iki halt ile öğrendim; sections vermek kesit render'ı da üretmedi.
- parameters pozitif olmalı (negatif Z/açı reddedildi), kılavuzda yok.
- Onay kartı: adet parametreleri "mm" ile gösteriliyor (Kanat sayısı: 7 mm); 23'te delik eksen yönleri/açıları kartta yok; yuva sayısı ve konumu (08, 29) kartta yalnız metin özetinde.
- D milli kör delik brife eklenmeyince holes.extra verdi (gerçek, benim eksiğim); kılavuz "delik olmayan kesim" için yol göstermiyor.
- line add_input argüman biçimi (input nesnesi) kılavuzda yok; ilk çağrıda hata, intake HALT.
- 02: numeric_verify gerçek hatamı (Ø5 deliğin taban Z'si) iyi mesajla yakaladı (iyi davranış).
- Çıktılar: results/02,05,08,11,14,17,20,23,26,29.json.

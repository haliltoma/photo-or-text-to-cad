# Deneme 0.7 — Bu Mac'te fotoğraftan 3D

**Tarih:** 2026-12-02 · **Makine:** Mac mini, Apple M4 (temel), 16 GB · **Sonuç:** çalışıyor, yalnızca "yavaş, dokusuz taslak" olarak

Ana oturum doğrulaması: üretilen dört mesh trimesh ile bağımsız ölçüldü; üçgen sayısı, su geçirmezlik ve bileşen sayıları aşağıdaki tabloyla aynı çıktı. Kontak sayfaları gözle incelendi. `verify.sh` yeniden koşturulmadı (yaklaşık 3 dakika ve 10 GB bellek ister; o sırada başka işler çalışıyordu).

## Model

Hunyuan3D-2.1 şekil hattı, dokusuz, `dgrauet/Hunyuan3D-2.1-mlx` MLX portu, fp16. Ağırlıklar 7,7 GB (`hf-cache/`).

| Aday | Sonuç |
|---|---|
| trellis2mlx | Denenemedi: DINOv3 ağırlıkları kapılı (HTTP 401, elle onay) |
| AgenticVibes/hy3dmlx | Kullanılamadı: kod deposu yok (GitHub ve PyPI 404) |
| dgrauet/Hunyuan3D-2.1-mlx | Çalıştı |

Lisans: Hunyuan3D 2.1 lisansı AB, Birleşik Krallık ve Güney Kore'de geçerli değil.

## Ölçümler

30 adım, octree 256, adım başına yaklaşık 17 sn.

| | Muz | Figür | Braket | Braket (50 adım, octree 384) |
|---|---|---|---|---|
| Toplam süre | 8,9 dk | 8,9 dk | 8,8 dk | 15 dk |
| Tepe bellek | 10,5 GB | 10,7 GB | 10,4 GB | 11,8 GB |
| Takas artışı | 1,2 GB | 1,6 GB | 1,3 GB | 3,2 GB |
| Üçgen | 142 bin | 226 bin | 114 bin | 267 bin |
| Su geçirmez | hayır | evet | evet | hayır |
| Bağlı bileşen | 6 | 5 | 1 | 2 |

Üretim sırasında makine kullanılabilir kaldı: boş bellek en az %21, en uzun sistem çağrısı gecikmesi 0,58 sn. Arayüz donması ölçülmedi.

## Kalite

- **Figür:** çok iyi; yüz, saç, çanta ve ayakkabı ayrıntıları tutuyor. Beş ayrı bileşen var; birleştirme gerekir.
- **Muz:** iyi; açık yüzeyler ve altı bileşen, onarım gerekir.
- **Braket:** genel biçim ve altı delik var; delikler ve düzlemler düzensiz, yüzeyler yumuşak, perspektiften gelen bozulma belirgin. İşlevsel parça için uygun değil.
- Yüksek ayar (50 adım, octree 384) gözle fark yaratmadı, 1,7 kat yavaş ve mesh açık çıktı.
- Su geçirmezlik ayara değil şansa bağlı: her çıktıda doğrulama ve onarım şart.

## Bulunan hata

`mlx-arsenal` 0.19 zamanlayıcısı son sigma'yı 0 ekliyor (asıl kodda 1); ilk iki koşuda mesh çıkmadı (`No surface found at the given iso value`). `generate.py` içinde yamalandı. Bağımlılık sürümleri kilitlenmeli.

## Karar

"Yerel taslak" kademesi sunulur, şu koşullarla:

- Arka planda yaklaşık 9 dakikalık iş olarak; ilerleme göstergesi ve "yoğun iş" uyarısıyla.
- Yalnızca organik nesnelerde. Mekanik parça fotoğrafı parametrik yola yönlendirilir.
- Her çıktı zorunlu mesh hazırlık hattından geçer (bileşen birleştirme, onarım, ölçek, taban düzleme).
- Yüksek kalite için kullanıcının NVIDIA sunucusundaki uzak işçi kullanılır.

## Doğrulanmadı

- Çıktılar dilimlenmedi ve basılmadı.
- Her görselde tek tohum (seed) denendi.
- Örnek görsellerin (Tencent deposu) ayrı lisansı belirtilmemiş.

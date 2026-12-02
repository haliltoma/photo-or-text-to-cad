# Deneme 0.4 — Python çekirdeğini paketleme

**Tarih:** 2026-12-01 · **Platform:** macOS arm64 (Mac mini M4, 16 GB) · **Sonuç:** geçti

`./verify.sh` ana oturumda yeniden koşturuldu: paket sıfırdan derlendi (373 MB), üretilen STL'in hacmi 22275,114 mm³ (analitik 22274,690; bağıl hata 1,9e-5), STEP/STL/3MF yazıldı, `/health` yanıt verdi, `VERIFY OK`.

## Öneri

PyInstaller `--onedir` ve **kalıcı daemon**. İlk çalıştırma gecikmesi paketleme yöntemiyle değil macOS'un taramasıyla ilgili; çözüm, çekirdeği bir kez başlatıp açık tutmak ve ağır kütüphaneleri arka planda önceden yüklemek.

## Ölçümler (ortanca, n=5, her tekrar yeni kopyada)

| Kurulum | Boyut | İlk çalıştırma | Isınmış |
|---|---|---|---|
| PyInstaller `--onedir` | 373 MB | 26,0 sn | 1,46 sn |
| PyInstaller, harici diskte | — | 26,8 sn | — |
| PyInstaller, yeniden ad-hoc imzalı | — | 24,2 sn | — |
| Gömülü uv ortamı | 630 MB | 27,9 sn | 1,34–1,49 sn |
| Gömülü ortam + `.pyc` ön derleme | — | 27,6 sn | — |
| Gömülü ortam, harici diskte | — | 30,7 sn | — |

Daemon olarak: `/health` 0,53 sn; ikinci dışa aktarma isteği 0,05 sn. Ön yükleme ile ağır kütüphaneler 26–29 sn'de hazır, sonraki ilk istek 0,2–0,3 sn.

## İlk çalıştırma gecikmesinin nedeni

macOS `syspolicyd`, yeni bir yoldaki her ikili dosyayı ilk yüklenişinde sırayla tarıyor.

- CPU süresi 3 sn, duvar saati 26 sn: süreç bekliyor.
- Sistem günlüğünde 250–256 `GK performScan` kaydı; seri, tarama başına yaklaşık 105 ms.
- Her taramada notarization/XProtect ağ isteği var (ortanca 63 ms, toplam 16,8 sn).
- Aynı içerik yeni bir yola kopyalanınca yeniden taranıyor.
- Yüklenen 174 uzantının 143'ü scipy ve scikit-learn'den geliyor.

**Elenen hipotezler:** disk önbelleği, harici disk, ad-hoc imza (PyInstaller zaten imzalıyor), genişletilmiş öznitelikler, içe aktarma süresi ve OCP boyutu, `.pyc`.

## Üretim için sonuçlar

- Çekirdek kalıcı daemon olarak çalışır; arayüz açılışta `ready` bayrağını bekler.
- Ağır kütüphaneler arka planda önceden yüklenir.
- scipy/scikit-learn bağımlılığını azaltmak ya da tembel yüklemek ilk açılışı kısaltabilir (yaklaşık 15 sn; kuramsal, ölçülmedi).
- İlk açılış gecikmesi kurulumdan ve her güncellemeden sonra bir kez yaşanır.

## Doğrulanmadı

- Ağ kapalıyken süre.
- Gerçek soğuk disk (`purge` yönetici yetkisi istiyor).
- Developer ID imzası ve notarization'ın etkisi (sertifika yok).
- `--preload`, PyInstaller'da `/health` yanıtını 8,8 sn'ye çıkardı (gömülü ortamda 0,03 sn); nedeni bilinmiyor.
- Windows ve Linux davranışı.

Ham veri: `bench/results.jsonl`.

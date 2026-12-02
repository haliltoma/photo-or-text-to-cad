# Deneme 0.5 — Electron arayüzü + Python daemon

**Tarih:** 2026-12-01 · **Platform:** macOS arm64 · **Sonuç:** geçti

`./verify.sh` ana oturumda yeniden koşturuldu: daemon testleri ve 4 uçtan uca test geçti, çıkış kodu 0.

## Kanıtlanan

- Daemon rastgele port ve token seçer, tek satır JSON olarak stdout'a yazar.
- Host, Origin ve token denetimi: yetkisiz istek 401/403 alır.
- 11 istasyonlu hat bilerek bozulan istasyonda durur; yeniden denemeyle tamamlanır.
- SSE `Last-Event-ID` ile kaçan olayları yeniden oynatır.
- GLB çekirdekte build123d'den üretilir; hacmi analitik değerin %0,5'i içinde.
- Renderer Node'dan yalıtık (`contextIsolation`, `sandbox` açık; köprü iki fonksiyon).
- Daemon dışarıdan öldürülünce arayüz hata gösterir; uygulama kapanınca daemon da ölür.

Ekran görüntüleri: `evidence/`.

## Tuzaklar

- `file://` sayfası `Origin: null` gönderir. Çözüm: `app://cadai` özel şeması ve tam origin izin listesi.
- `EventSource` başlık gönderemez. SSE `fetch` + `ReadableStream` ile okunur; token URL'ye girmez.
- `frame-ancestors` meta CSP'de yok sayılır. `connect-src` loopback için port joker karakteri ister.
- Electron 45'in postinstall'ı yok; ikili `install-electron` ile iner. pnpm 11 `allowBuilds` ayarını `pnpm-workspace.yaml`'dan okur.
- build123d içe aktarması GIL'i tutar; açılışta arka planda ısıtılır.
- Ebeveyn SIGKILL ile ölürse daemon yetim kalmasın diye stdin EOF'u izlenir.
- Daemon `uv run` ile değil, doğrudan ortamın python'u ile başlatılmalı.

## Üretim mimarisi için öneriler

- Kapı dosyası ve sahiplik bilgisi (MCP istemcisinin çalışan daemon'u bulması için).
- Olay günlüğünü diske yazma; SSE'ye yeniden bağlanma.
- Ağır CAD işini ayrı işçi süreçte çalıştırma (GIL daemon'u kilitlemesin).
- Topoloji haritasını GLB ile birlikte üretme.
- Z-yukarı / Y-yukarı dönüşümünü tek yerde sabitleme.

## Doğrulanmadı

Windows ve Linux'ta hiçbir şey denenmedi. Şüpheli noktalar: süreç öldürme, `chrome-sandbox`, WebGL, Job Object.

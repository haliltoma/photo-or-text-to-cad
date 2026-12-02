# cadai-maker — arayüz tasarım şartnamesi

Dosyalar: `tokens.css` (belirteçler), `mockup.html` (5 durumlu maket; üstteki seçiciyle geçilir, `?state=halted&theme=dark&tool=dims` ile doğrudan açılır), `evidence/` (ekran görüntüleri), `tools/contrast.py` (kontrast hesabı). Maketteki token bloğu `tokens.css` kopyasıdır (`>>> tokens.css` işaretli bölge); kaynak her zaman `tokens.css`.

## 1. Tasarım dili ve gerekçe

**"Tezgâh paftası".** Atölye masasındaki teknik çizim kâğıdı ve tezgâh boyası gibi sakin, soğuk, hafif yeşilimsi gri yüzeyler; üzerinde tek bir ölçü-mürekkebi vurgusu (camgöbeği). Süs yok: yapıyı kenarlıklar, ikon silüetleri ve sayılar taşır. Akılda kalması gereken tek öğe: hat durduğunda dock'un üstündeki **kırmızı-gri çapraz "dur" şeridi** (fabrika uyarı bandı) ve altındaki beklenen/ölçülen/tolerans sayı bloğu ile cetvel.

- **Palet.** Nötrler soğuk gri-yeşil (`#dce1de` ... `#16201c`). Yaygın "krem + toprak rengi" ve "siyah + neon" kalıplarından bilerek kaçınıldı. Vurgu camgöbeği `#00687a` / `#4fc3d6`: "çalışıyor" ve etkileşim rengi, hata kırmızısı ve uyarı kehribarından uzak durur. Beş durum rengi (yeşil, kırmızı, kehribar, mor, camgöbeği) yalnızca durum içindir, dekor için kullanılmaz.
- **Yazı tipi.** IBM Plex Sans (gövde, etiket, sayı; `tabular-nums`) + IBM Plex Mono (yalnızca kimlikler, parametre adları, yollar). Gerekçe: mühendislik izlenimi, Türkçe karakter kapsamı (ğ ş ı İ ö ç), açık lisans (OFL), ondalık virgüllü sayılarda hizalı rakamlar. Maket sistem yığınına düşer; uygulamada woff2 olarak paketlenir (`@font-face` + `local()` önce). Küçük veri etiketleri mono değil sans (şablon görünümünden kaçınmak için); mono yalnızca gerçekten kod olan metinde.
- **Yoğunluk.** Masaüstü aracı: taban 13 px, yardımcı metin en az 12 px, 4 px ızgara. Ölçek: 12/13/14/16/20/24.
- **Yarıçap hiyerarşisi.** 2 px rozet/etiket, 4 px düğme/girdi, 8 px kart/dock. Gölge yalnızca yüzen öğede (3D araç çubuğu, toast); paneller çizgiyle ayrılır.
- **Hareket.** 80-360 ms, yalnızca eylemin sonucunu gösterir: durak/soru kartı bir kez yükselir, "çalışıyor" ikonu döner, sekme ve düğme geçişleri. `prefers-reduced-motion` altında süreler 0.
- **Sayı biçimi.** Ondalık virgül, birim önünde boşluk (`45,00 mm`), uzun sayılarda ince boşluk (`14 920 mm³`).

## 2. Yerleşim ve kırılma noktaları

```
┌ üst çubuk 44: marka · proje · hat durumu · tema · ayarlar ─────────────┐
│ HAT PANELİ │ 3D GÖRÜNÜM (esner)                      │ SAĞ PANEL        │
│ 17-20 rem  │  araçlar sol üst · küp sağ üst          │ 22-28 rem        │
│ 11 istasyon├─────────────────────────────────────────┤ sekmeler:        │
│ liste      │ DOCK: duruma göre karar alanı           │ Girdi ve özet    │
│            │ (çalışıyor/durdu/soru/teslim)           │ Rapor · Ayarlar  │
└ durum çubuğu 26: daemon · Claude · run/rev/olay · kısayol ipuçları ────┘
```

| Genişlik | Hat | Sağ panel | Not |
|---|---|---|---|
| 1100 (en az) | 17 rem | 22 rem | Orta ~480 px. Dock tek sütun, klavye ipuçları gizli, araç çubuğu <520 px'te yalnız ikon. `min-width:1100`, Electron `minWidth 1100, minHeight 700` |
| 1280-1679 | 18 rem | 24 rem | |
| 1680+ | 20 rem | 28 rem | Dock >=700 px'te iki sütun (sayılar+cetvel / öneri) |

- Yükseklik: 700'de dock en çok %72, 3D alanı en az 190 px; fazlası dock içinde kayar. `max-height:760px` altında dock dolgusu ve başlıkları küçülür.
- Üç bölge de bağımsız kayar; sayfa kayması yok. Yeniden boyutlandırma: sağ panel ve hat paneli ayırıcıdan sürüklenir (v2).

## 3. Bileşenler ve durumları

| Bileşen | Durumlar |
|---|---|
| Hat satırı (istasyon) | bekliyor, çalışıyor, geçti, kaldı, kullanıcı bekleniyor, atlandı; her biri x seçili, hover, odak. İçerik: no, ad, durum metni, süre, deneme sayısı. Uzun ad kırpılır (başlık özniteliğiyle tamamı) |
| Durum ikonu | 7 ayrı silüet: dolu daire+onay (geçti), dolu kare+çarpı (kaldı), dolu eşkenar dörtgen+? (kullanıcı bekleniyor), dönen yay (çalışıyor), kesikli daire+çizgi (kontrol edilmedi), üstü çizili daire (atlandı), boş halka (bekliyor) |
| Hat durumu hapı | boş, çalışıyor, durdu, kullanıcı bekleniyor, tamamlandı (ikon+metin) |
| Kontrol kartı | geçti / kaldı / kontrol edilmedi x zorunlu / isteğe bağlı x kabul edildi. Kaldı: sol kalın çizgi + kırmızı zemin, açık; kontrol edilmedi: kesikli mor kenar + tarama deseni + "ölçülmedi"; geçti: sade, kapalı |
| Beklenen/ölçülen/tolerans bloğu | normal, sapmalı (ölçülen kırmızı+kalın). Cetvel: tolerans bandı, beklenen ve ölçülen imleci, sapma etiketi |
| Dock (5 yüz) | çalışıyor; durdu (karar); soru; teslim; gizli (boş durum) |
| Karar düğmeleri | Yeniden dene (birincil), Bu istasyondan yeniden çalıştır, Uyarıyı kabul et (ikincil, kehribar kenarlı; gerekçe isteyen satır içi onay açar). Her biri: varsayılan, hover, odak, basılı, devre dışı (çalışırken) |
| Soru formu | sayı alanı + birim son eki, hızlı seçenek çipleri (seçilince değer dolar, odak Yanıtla'ya gider), geçersiz (`aria-invalid` + toast + odak), gönderildi |
| Sekmeler | seçili, odak; durum noktası (rapor: kaldı, girdi: soru var) |
| 3D araç çubuğu | Kesit, Ölçüler, Sarkma, Katmanlar: kapalı/açık (`aria-pressed`), devre dışı (model yok). Açık araç kendi seçenek şeridini açar (eksen+konum, eşik+gösterge, katman kaydırıcısı) |
| Görünüm küpü | 6 yüz + Ana görünüm; seçili yüz vurgulu |
| Girdi bırakma | boş, üstüne sürüklerken (`is-over`), dosya türü hatalı (v1'de toast), metin girilmiş |
| Rapor paneli | istasyon seçili/yok; bekliyor (boş), çalışıyor (iskelet), soru bekliyor, atlandı, kontrollü, kontrol ayrıntısı yok |
| Ayarlar kayıt satırı | seçili, devre dışı ("Bağlı değil"), hazır; slicer sürümü: etkin / duman testi başarısız |
| Toast, yardım penceresi | 2,6 sn, `role=status`; yardım `<dialog>` |

Uzun içerik: tüm metinler sarar (sabit genişlik yok), değerler `overflow-wrap:anywhere`, düğmeler çok satıra inebilir. Türkçe çeviri payı için düğme ve etiketlerde genişlik verilmez.

## 4. Etkileşim kuralları

- **Hat durunca** (b): dock yükselir, başarısız satır iki kez vurgulanır, `role=alert` ile okunur, 3D'de ilgili delik (beklenen kesikli yeşil, ölçülen kırmızı) ve etiket görünür, sağ panel Rapor'a geçer. Odak çalınmaz.
- **Soru gelince** (c): sağ panel Girdi'ye geçer; gerçek uygulamada, kullanıcı başka bir alanda yazmıyorsa odak soru alanına gider. Enter veya Ctrl/⌘+Enter yanıtlar; birden çok soru sırayla gelir ("Soru 1/2").
- **Yeniden dene** aynı istasyonu aynı girdiyle çalıştırır; **Bu istasyondan yeniden çalıştır** etkilenen istasyondan başlar, aşağı akıştaki denemeleri `current=false` yapar, kanıt korunur. Düğme metni istasyon adını taşır.
- **Uyarıyı kabul et** her zaman satır içi onay ister (gerekçe girilir), kısayolu yoktur, kontrol "kaldı" olarak kalır, teslimde görünür.
- **Kontrol edilmedi** hiçbir yerde "geçti" sayılmaz, sayaçta ayrı sayılır, hat özetinde ayrı satırdır.
- İstasyon seçmek yalnız raporu değiştirir; hattı etkilemez.
- Sekme panelleri durum değişince kendiliğinden döner; kullanıcı elle seçtiyse sonraki olay onu geri almaz (v2: yalnız kapıda durunca zorla).

**Kısayollar.** Tek tuş kısayolları yalnızca ilgili bileşende odak varken çalışır (WCAG 2.1.4).

| Kısayol | İş |
|---|---|
| F6 / Shift+F6 | Bölge: hat, 3D, dock, sağ panel |
| Ctrl/⌘+1, 2, 3 | Girdi, Rapor, Ayarlar |
| Ctrl/⌘+, | Ayarlar |
| ↑ ↓ Home End, Enter | Hat listesinde gezin, istasyon raporunu aç |
| Ctrl/⌘+R / Ctrl/⌘+Shift+R | Yeniden dene / bu istasyondan yeniden çalıştır (yalnız durdu durumunda; Electron'da sayfa yenileme kapatılır) |
| Ctrl/⌘+Enter | Soruyu yanıtla, girdiyle hattı başlat |
| 3D odaklıyken C, M, O, L | Kesit, ölçüler, sarkma, katmanlar |
| 3D odaklıyken 1-6, 0 | Ön, arka, sağ, sol, üst, alt; ana görünüm |
| ← → (araç çubuğu, küp, sekmeler) | Aynı grupta gezin (roving tabindex) |
| ? | Kısayol penceresi |

## 5. Erişilebilirlik

- Durum **asla yalnız renkle** verilmez: her durumun silueti, metni ve (kontrolde) kenar/doku farkı var. "Kontrol edilmedi" = kesikli mor kenar + tarama + kesikli daire ikonu + yazı; "geçti" = düz kenar + dolu yeşil daire.
- Odak: 2 px `--focus-ring` halka, 2 px ofset, tüm etkileşimli öğelerde; hiçbir yerde `outline:none` yok. Odak sonuçları >= 3:1.
- Okuyucu: hat satırı `aria-label` ile "İstasyon 5, Sayısal doğrulama: Kaldı, 11 sn, 3 deneme"; seçili satır `aria-current`; durak kartı `role=alert`; canlı bölge (`aria-live=assertive`, gizli) durum değişimini ve toast'ı söyler; cetvel `role=img` + sayısal etiket; sekmeler `tablist` deseni.
- İkon düğmeleri etiketlidir (`aria-label`); 3D araçları dar genişlikte yalnız ikon ama etiketli.
- Hedef boyutu: masaüstünde en az 32 px (`--hit-min`), dokunmatik/`pointer:coarse` 44 px.
- `prefers-color-scheme` izlenir; "Sistem" varsayılan. `prefers-reduced-motion` desteklenir.
- 3D tuvali klavyeyle yönetilebilir (kısayollar + küp düğmeleri); tuval metin alternatifi: model özeti + işaretli delik.
- Metin büyütme %200'de yatay kayma yok (hat ve dock sarar). 1100 px altı desteklenmez.

## 6. Kontrast (hesaplanmış, `tools/contrast.py --compact`)

WCAG 2.x oranı; metin eşiği 4,5, arayüz bileşeni/odak/ikon 3,0. Sütunlar, listelenen zeminlerin **en kötüsündeki** oran. 44 çiftin tamamı eşiği geçti (`--check` çıkış kodu 0).

| Ön plan token | Açık | Koyu | Eşik | Sınanan zeminler |
|---|---|---|---|---|
| `text-primary` | 11,08 | 12,86 | 4,5 | canvas, panel, raised, sunken, viewport |
| `text-secondary` | 6,25 | 8,52 | 4,5 | aynı |
| `text-tertiary` | 4,75 | 5,57 | 4,5 | canvas, panel, raised, sunken |
| `status-passed` | 5,12 | 7,66 | 4,5 | panel, raised, kendi `-bg` |
| `status-failed` | 5,10 | 6,63 | 4,5 | panel, raised, kendi `-bg` |
| `status-waiting` | 5,21 | 7,84 | 4,5 | panel, raised, kendi `-bg` |
| `status-running` | 5,23 | 6,40 | 4,5 | panel, raised, kendi `-bg` |
| `status-unchecked` | 5,90 | 7,01 | 4,5 | panel, raised, kendi `-bg` |
| `status-skipped` / `status-pending` | 5,53 | 5,57 | 4,5 | panel, raised |
| `accent` | 5,23 | 6,40 | 4,5 | panel, raised, `accent-subtle` |
| `text-on-accent` / `accent` | 6,44 | 8,77 | 4,5 | düğme dolgusu |
| `focus-ring` | 5,66 | 8,82 | 3 | panel, raised |
| `line-strong` (girdi/düğme kenarı) | 3,17 | 3,36 | 3 | panel, raised |
| `dim-line` | 4,27 | 9,35 | 3 | viewport |
| `model-edge` / `model-face` | 5,37 | 3,95 | 3 | model yüzü |
| `overhang-bad` | 3,19 | 5,18 | 3 | viewport |

Ölçülmeyenler: kesikli mor kenar ve tarama deseninin zemin üzerindeki oranı (süs; anlam ikon+metinde), `text-disabled` (devre dışı, muaf), 3D'deki yarı saydam kesit/katman düzlemleri, hat panelindeki kesikli ray (süs).

## 7. Geliştirici için uygulama sırası

1. `tokens.css` + tema anahtarı (`data-theme`, "Sistem" öznitelik yok) + yazı tipi gömme + `:focus-visible` tabanı.
2. Kabuk: ızgara, üst/durum çubuğu, bölge gezintisi (F6), `minWidth/minHeight`.
3. Durum ikonu seti ve `StatusBadge` (ikon+metin; tek kaynak, her yerde bunu kullan). `StationStatus` ve `CheckStatus` eşlemesi `contracts.py` ile birebir.
4. Hat paneli (SSE ile canlı) ve istasyon seçimi.
5. **Dock: durdu ve soru yüzleri** (ürünün asıl anı) + rapor paneli kontrol kartları + kanıt görselleri.
6. Çalışıyor ve teslim yüzleri, boş başlangıç/girdi bırakma.
7. 3D alanı: model yükleme (GLB), görünüm küpü, ardından Ölçüler, Kesit, Sarkma, Katmanlar.
8. Ayarlar sekmesi, kısayol penceresi, komut kısayolları (menüye bağlı).
9. Parlatma: yeniden boyutlandırılabilir paneller, sürükle-bırak hata durumları, hareket.

## 8. Açık noktalar (kullanıcı kararı)

- **Kabul kaydı:** `contracts.py`'de "uyarıyı kabul et" için alan yok (kontrol `failed` kalır, kabul ayrı kayıt olmalı: kim/ne zaman/gerekçe). Çekirdekte eklenmeli.
- **Yeniden çalıştırma hedefi:** Kontrol düzeltmesi çoğu kez önceki istasyonu (Üretim) etkiler. Düğme, `fix_hint` bir hedef istasyon verirse onu, vermezse başarısız istasyonu adıyla göstermeli; çekirdek `fix_hint`'e hedef istasyon eklemeli.
- **Yazı tipi paketleme** (IBM Plex ~300 KB woff2) onayı bekliyor; yoksa sistem yığını kalır.
- Kısayol harfleri (C/M/O/L) Türkçe mnemonik değil; kullanıcı yeniden atayabilmeli (WCAG 2.1.4) ve ayarlara eklenmeli.
- 3D önizleme gerçek WebGL değil, SVG yer tutucu; araç şeritlerinin gerçek davranışı three.js tarafında doğrulanmalı.

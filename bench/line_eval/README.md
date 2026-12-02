# Hat değerlendirmesi (Görev 2.8)

Soru: gerçek fabrika hattı (MCP üzerinden bir yapay zekâ tarafından sürülen) kıyaslama
parçalarını ne kadar doğru üretiyor ve hattın "geçti" dediği modeller gerçekten doğru mu?

İki ayrı hakem vardır:

1. **Hattın kendi kapıları** (özet ↔ model sayısal doğrulaması, görsel hüküm).
2. **Bağımsız kıyaslama hakemi** `bench/validate.py`: modelleyenin görmediği beklenen
   değerlerle teslim edilen STL'i yargılar.

Asıl ölçü **sessiz hata**: hat "tamamlandı" dediği halde bağımsız hakemin "kaldı" dediği parça.

## Protokol

- Modelleyen yalnızca `bench/parts/NN-slug.md` tarifini okur. `bench/expected/`,
  `bench/reference/`, `bench/results/`, `bench/test_*.py`, `validate.py`'nin kaynağı ve
  `--verbose` çıktısı yasaktır.
- Her parça gerçek hattan geçirilir: proje → çalıştırma → tarif metni girdi olarak →
  tasarım özeti → (sorular/onay) → model kaynağı → sayısal doğrulama → görsel hüküm → teslim.
- MCP çağrıları: `core/.venv/bin/python bench/line_eval/mcp_call.py <durum_dizini> <çağrılar.json>`
  (`<durum_dizini>/data` daemon'un veri klasörü olur; çağrılar `[["tool", {args}], ...]`).
- Tarif eksiksiz olduğu için tüm ölçüler `source: "user"`'dır. Modelleyen aynı zamanda
  kullanıcı rolündedir: onay sorusunu, özet tarifle birebir uyuyorsa "Onayla" ile yanıtlar.
- Render'a gerçekten bakılır (PNG dosyası çalıştırma dizininde; görsel olarak açılır) ve
  hüküm dürüst verilir.
- Parça başına en fazla 3 model gönderimi (ilk + 2 düzeltme). Hat tamamlanamazsa parça
  "hat tamamlanamadı" olarak kaydedilir.
- Hat tamamlandıktan SONRA ve yalnızca bir kez: `uv run validate.py <part-id> <teslim.stl>`
  (bench klasöründe). Sonuca göre düzeltme YAPILMAZ: bu ölçümdür, geri bildirim değil.

## Kayıt

`bench/line_eval/results/NN.json`:

```json
{"part": "07-enclosure-base", "line_completed": true, "model_submissions": 2,
 "failed_gates": {"numeric_verify": 1}, "questions_asked": 1,
 "bench_pass": true, "bench_checks": {"watertight": "pass", "volume": "pass", "...": "..."},
 "silent_error": false, "mcp_text_chars": 18234, "images_viewed": 1,
 "duration_s": 412, "notes": "ilk gönderimde port 2 mm yukarıdaydı; hat yakaladı"}
```

`silent_error` = `line_completed and not bench_pass`.

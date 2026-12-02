# 06 — MCP Tool Tasarımı ve Skill Mimarisi

**Tarih:** 2026-12-01

Doğrulama notu: İddiaların çoğu ilgili resmi sayfa açılarak kontrol edildi. Açılamayan ya da kaynağı bulunamayan noktalar Bölüm 10'da listelenir.

## 0. Özet

1. Tool sayısı en büyük bağlam maliyetidir. Claude Code'da MCP tool'ları varsayılan olarak ertelenmiş yüklenir (tool search); oturum başında yalnızca tool adları ve sunucu talimatları bağlama girer. Anthropic, tool'ları API uç noktası başına değil iş akışı başına tasarlamayı öneriyor.
2. Varsayılan MCP çıktı sınırı 25.000 token. Metin sonucu 50.000 karakteri aşarsa Claude Code onu dosyaya kaydedip yerine yol yazar.
3. Bir görsel `⌈genişlik/28⌉ × ⌈yükseklik/28⌉` token tutar. Standart katmanda uzun kenar en fazla 1.568 px ve 1.568 token; yüksek çözünürlük katmanında (Claude 4.7 ve sonrası) 2.576 px ve 4.784 token.
4. İkili dosyalar bağlama girmemeli; yol veya `resource_link` ile taşınmalı.
5. MCP 2026-07-28 revizyonu oturumsuz bir model getiriyor. Durumu açık tanıtıcılarla (`project_id`) taşımak şimdiden doğru tasarım. Sampling ve Roots kullanımdan kalkıyor.
6. Skill açıklaması her oturumda bağlamdadır, gövde yalnızca tetiklenince yüklenir. Ayrıntı `references/` altında, deterministik kontroller betik olarak durmalı.
7. Prompt cache, tool tanımlarının kararlılığına bağlıdır; tool listesi oturum boyunca sabit kalmalı.

## 1. MCP tool tasarımı

### 1.1 Sayı ve adlandırma
- Az sayıda hedefli tool; çok adımlı işler tek çağrıya indirilir (ör. `list+create` yerine `schedule_event`). Claude Code'un kendisi yaklaşık 20 tool'la çalışır ve yeni tool eklemek "yüksek eşik" sayılır. Kaynak: [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents), [Seeing like an agent](https://claude.dev/blog/seeing-like-an-agent/).
- Tool search, 10 veya daha fazla tool ya da 10 bin token'ı aşan tanımlar için önerilir; seçim doğruluğunun 30–50 tool civarında düştüğü belirtilir (dokümanda sezgisel değer, ölçüm değil). Kaynak: [Tool search tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool).
- Claude Code'da tam ad `mcp__plugin_<plugin>_<server>__<tool>` biçimindedir; 128 karakteri aşarsa tool gizlenebilir. Adlar kısa tutulmalı. Kaynak: [Claude Code MCP](https://code.claude.com/docs/en/mcp.md).
- Spesifikasyon: ad 1–128 karakter, `A-Z a-z 0-9 _ - .`. Kaynak: [MCP Tools (2025-11-25)](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).

### 1.2 Açıklamalar
- Açıklama yeni bir ekip üyesine anlatır gibi yazılır; parametre adları belirsiz olmamalı (`user` değil `user_id`).
- Claude Code kesme sınırları: sunucu talimatları ve baştan yüklenen tool açıklamaları 4.096 karakter; tool search ile yüklenen açıklamalar 16.384 karakter. Önemli kelimeler başa konur.
- Sunucu `instructions` alanı "ne zaman aranmalı" bilgisini taşır (alan, birimler, tipik akış); ayrıntılı kılavuz buraya konmaz.
- `alwaysLoad` yalnızca birkaç temel tool için kullanılmalı.

### 1.3 Yanıt biçimi
- `response_format` (kısa/ayrıntılı) parametresi: Anthropic'in örneğinde kısa yanıt yaklaşık üçte bir token kullandı.
- Yüksek sinyalli alanlar döndürülür; UUID, MIME türü gibi düşük seviyeli alanlar çıkarılır.
- Sayfalama, filtre ve kesme makul varsayılanlarla; kesme yapılıyorsa modele daha verimli strateji söylenir.
- Claude Code sınırları: `MAX_MCP_OUTPUT_TOKENS` varsayılanı 25.000; 10.000 üstünde uyarı; 50.000 karakteri aşan metin dosyaya kaydedilir; `_meta["anthropic/maxResultSizeChars"]` ile 500.000'e kadar yükseltilebilir; uzak sunucuda tek JSON yanıtı 16 MiB'ı aşamaz.
- Girdi doğrulama hataları `isError: true` ile tool yürütme hatası olarak döner, böylece model kendini düzeltir. Hata metni neden, düzeltme ipucu ve örnek içerir. Claude Code 11.000 karakteri aşan hata metninin başından ve sonundan 5.000 karakter tutar.

### 1.4 Güvenlik
- `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint` eklenir.
- Yazıcıya gönderme ve baskı başlatma gibi yan etkili işlemler insan onayı gerektirir.

## 2. Görsel döndürme

Kaynak: [Vision](https://platform.claude.com/docs/en/build-with-claude/vision).

| Katman | Modeller | En uzun kenar | En fazla token |
|---|---|---|---|
| Yüksek çözünürlük | Claude 4.7 ve sonrası | 2.576 px | 4.784 |
| Standart | Diğer modeller | 1.568 px | 1.568 |

- Örnekler: 1000×1000 → 1.296 token; 1092×1092 → 1.521 token.
- Biçimler: JPEG, PNG, GIF, WebP. Görsel başına en fazla 8000×8000 px.
- İstekte 20'den fazla görsel varsa her biri en fazla 3000 px olmalı; `tool_result` içindeki ve önceki turlardan gelen görseller de sayılır.

Kontak sayfası ile ayrı görseller (dokümandaki sınırlardan türetilmiş hesap, ölçüm değil):
- Standart katman, 4 görünüm: ayrı görseller toplam en fazla 6.272 token; tek 2×2 kontak sayfası 1.568 token (görünüm başına yaklaşık 780 px).
- Yüksek çözünürlük katmanı: ayrı 4×1000² = 5.184 token; tek sayfa 4.784 token.
- Öneri: genel bakış için tek kontak sayfası; ayrıntı gerekirse tek görünüm. Sunucu görseli önceden boyutlandırmalı.

## 3. Büyük dosyalar

- Tool `file_id`, yol, boyut, hash ve kısa metrikler (hacim, sınır kutusu, üçgen sayısı) döner; base64 dönmez.
- `resource_link` ile URI döndürülebilir. Claude Code'da MCP kaynakları `@server:protocol://path` ile anılır.
- Oturumsuz modelde durum `project_id` ve `model_id` ile taşınır; sunucu kendi dosya deposunu tutar.
- Anthropic'in vaka çalışmasında ara sonuçları modelden çıkarıp kodla filtrelemek token kullanımını 150.000'den 2.000'e düşürdü. Sonuç: analiz sunucuda yapılır, modele yalnızca sonuç döner. Kaynak: [Code execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp).

## 4. MCP'nin güncel özellikleri

- **2025-11-25:** Tasks (deneysel), URL modu elicitation, sampling'de tool çağrısı, JSON Schema 2020-12. Kaynak: [changelog](https://modelcontextprotocol.io/specification/2025-11-25/changelog).
- **2026-07-28:** Oturumsuz model (`Mcp-Session-Id` ve `initialize` kaldırıldı), `server/discover` zorunlu, Tasks uzantıya taşındı, sunucu soruları `resultType: "input_required"` ile; Roots, Sampling, Logging ve HTTP+SSE kullanımdan kalkıyor; `tools/list` deterministik sırada dönmeli. Kaynak: [changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog).

| Özellik | Claude Code durumu |
|---|---|
| Tool'lar, `list_changed` | Destekleniyor |
| Tool search | Varsayılan açık (`ENABLE_TOOL_SEARCH`) |
| Kaynaklar, `@` mention | Destekleniyor |
| Elicitation | Destekleniyor (form ve URL) |
| MCP üzerinden skill | Genel beta, v2.1.331+ |
| Uzun çağrılar | 2 dakikayı aşan çağrı arka plana alınır |
| Tasks | Doğrulanamadı |
| `structuredContent` iletimi | Doğrulanamadı |

Uygulama önerisi: 2025-11-25 hedeflenir, tüm durum tanıtıcılarla geçirilir, sampling kullanılmaz, uzun işler `start → status → result` deseniyle yapılır, yapısal çıktının yanında her zaman metin özeti de döner.

## 5. Skill yazımı

Kaynak: [Claude Code skills](https://code.claude.com/docs/en/skills.md), [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices).

- `description` tetiklemenin asıl belirleyicisidir: ne yaptığını ve ne zaman kullanılacağını üçüncü kişide söyler.
- Sınırlar: Claude Code'da `description` + `when_to_use` 1.536 karakterde kesilir; API ve claude.ai'de `description` en fazla 1.024, `name` en fazla 64 karakter. Taşınabilirlik için 1.024 altında kalınır.
- Yan etkili skill'lerde `disable-model-invocation: true`.
- `SKILL.md` 500 satırın altında; referanslar tek seviye bağlanır; 100 satırı aşan referansın başına içindekiler konur; `scripts/` altındaki betikler çalıştırılır, yalnızca çıktısı bağlama girer.
- Sıkıştırma sonrası her skill'in ilk 5.000 token'ı yeniden eklenir; toplam sınır 25.000 token.
- Maliyet `claude plugin details <ad>` ile ölçülür.

## 6. Subagent kullanımı

Kaynak: [Claude Code subagents](https://code.claude.com/docs/en/sub-agents.md).

- Subagent kendi bağlamında çalışır, yalnızca özet döner; render incelemesi ve uzun G-code kontrolü gibi çok çıktılı işler için uygundur.
- `mcpServers` alanında sunucu satır içi tanımlanırsa tool açıklamaları ana bağlama girmez.
- Dönüş şematik olmalı: karar, ihlaller, kanıt görselleri.
- Kısa, sıkı etkileşimli işler (parametre değiştirip yeniden modelleme) ana bağlamda kalır.

## 7. Prompt caching

Kaynak: [Claude Code prompt caching](https://code.claude.com/docs/en/prompt-caching.md).

- Tool tanımları sistem istemi katmanındadır; değişmeleri tüm önbelleği geçersiz kılar. Tool search açıkken ertelenmiş tool değişimi önbelleği bozmaz.
- Çıplak tool adıyla deny kuralı önbelleği geçersiz kılar; kapsamlı kural kılmaz.
- Oturum ortasında model değiştirmek pahalıdır.
- Sonuç: sunucu koşullu tool kaydı yapmamalı, listeyi deterministik sırada dönmeli.

## 8. Bu projeye özel ilkeler

1. Tool sayısı 10'un altında tutulur.
2. Tool'lar iş akışı başına tasarlanır (toplu kurma, tek çağrıda doğrulama).
3. Kısa ön ekli adlar; tam ad 128 karakteri aşmaz.
4. Yanıt varsayılanı kısa biçim; ayrıntı istek üzerine.
5. İkili içerik yerine tanıtıcı ve özet metrik döner.
6. Sayfalama ve üst sınır; 25.000 token sınırının çok altında kalınır.
7. Görsel isteğe bağlıdır; 2–4 görünüm tek kontak sayfasında.
8. Hatalar düzeltilebilir yazılır: neden, ipucu, örnek.
9. Uzun işler `start → status → result`.
10. Yan etkiler işaretlenir, baskı gönderme her zaman onay ister.
11. Tool listesi oturum boyunca sabittir.
12. Skill açıklamaları 1.024 karakterin altında.
13. `SKILL.md` 500 satırın altında, referanslar tek seviyede, kontroller betik.
14. Doğrulama subagent'a verilir.
15. Her skill için `claude plugin eval` ile değerlendirme yazılır.

## 9. Önerilen skill kümesi

| Skill | Tetikleyici | İçerik | Referanslar |
|---|---|---|---|
| `cadai-pipeline` | Metin veya fotoğraftan basılabilir parçaya uçtan uca akış | Akış, geçiş kapıları, durum kaydı | `handoff-contract.md`, `stage-gates.md` |
| `cadai-spec-intake` | Yeni parça tarifinden boyut, tolerans, malzeme çıkarma; eksikleri sorma | Gereksinim şablonu, belirsizlik kuralları | `spec-template.md`, `ambiguity-questions.md` |
| `cadai-model-part` | Parametrik modeli kurma, sayıları önceden hesaplama | Ön hesap, toplu işlem kuralları, ölçüm kontrolü | `recipes.md`, `known-traps.md` |
| `cadai-render-verify` | Çok görünümlü render ile spesifikasyon karşılaştırması | Görünüm seti, kabul ölçütü | `view-presets.md`, `rubric.md`, `contact_sheet.py` |
| `cadai-printability` | FDM/SLA/SLS basılabilirlik değerlendirmesi | Süreç seçimi, kural özeti, yeniden tasarım | `process-rules.md` |
| `cadai-slice-handoff` | Dilimleme ve yazıcıya devir; açık onay | Devir sözleşmesi, malzeme profili | `material-profiles.md` |

Skill'ler ve MCP sunucusu tek bir Claude Code plugin'inde paketlenir. Mevcut SolidCraft, Creality, `dfam-check` ve `gcode` skill'leri çoğaltılmaz, yönlendirilir.

## 10. Doğrulanamayan konular

- Python (FastMCP / resmi SDK) ile TypeScript SDK kıyası yapılmadı.
- Claude Desktop'ın `structuredContent`, elicitation ve Tasks desteği doğrulanamadı.
- Claude Code'un Tasks desteği ve `structuredContent`'i modele nasıl ilettiği doğrulanamadı.
- 2026-07-28 spesifikasyonunun istemci ve SDK'larda ne zaman destekleneceği doğrulanamadı.
- 10 ve 30–50 tool eşikleri resmi dokümanda sezgisel değerdir.
- 5–8 tool hedefi ve kontak sayfası token hesabı araştırmacının önerisidir; gerçek `usage` ölçümüyle sınanmalı.
- Plugin bileşenleri sayfası açılmadı.

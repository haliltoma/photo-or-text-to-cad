# Paketleme ve yayın

Üç parça: `core/` PyInstaller ile tek ikiliye donar, `app/` electron-builder ile paketlenir ve çekirdeği
`resources/core/` altına gömer, `.github/workflows/release.yml` her platformda bunu üretip duman testinden geçirir.

| Yol | Ne |
|---|---|
| `core/build.sh`, `core/cadai-core.spec`, `core/entry.py` | Çekirdeği dondurur: `cadai-core daemon`, `cadai-core mcp`, `--version` (tek ikili, `--onedir`) |
| `core/apply_core_patches.py` | Dondurulan kopyaya geçici tek satırlık sandbox yaması (aşağıda) |
| `smoke/smoke_core.py` | Dondurulmuş çekirdeğin duman testi (daemon, MCP, gerçek hat, STL ölçüsü) |
| `check-versions.mjs`, `make-release-notes.mjs`, `icon/` | Sürüm tutarlılığı, yayın notları, simge (SVG kaynağı + PNG) |

## Yerelde paket üretme (macOS/Linux; Windows'ta Git Bash)

```sh
bash packaging/core/build.sh                      # packaging/core/dist/cadai-core (yaklaşık 370 MB)
python3 -I packaging/smoke/smoke_core.py packaging/core/dist/cadai-core/cadai-core
cd app && pnpm install && pnpm package --mac dmg zip --arm64    # ya da --win nsis zip --x64 / --linux AppImage deb --x64
node scripts/smoke-packaged.mjs release/mac-arm64/cadai-maker.app/Contents/MacOS/cadai-maker --expect-sandbox yes
```

Çıktı `app/release/` altındadır (git'e girmez). `RELEASE_LABEL` dosya adlarına yazılır (varsayılan: sürüm).

## Yayın çıkarma

1. `app/package.json` ve `core/pyproject.toml` sürümü aynı olmalı (`node packaging/check-versions.mjs vX.Y.Z-etiket`).
2. `git tag v0.1.0-alpha.1 && git push origin v0.1.0-alpha.1`. İş akışı 4 platformu derler ve duman testine sokar.
3. Duman testi geçen platformların paketleri `publish` işiyle tek bir ön sürüme (prerelease) eklenir; geçemeyen
   platform notlarda "yayına konmadı" diye yazılır. Notlar `make-release-notes.mjs` ile üretilir: elle doğrulananı
   o dosyadaki `HAND_VERIFIED` sabitinden düzenleyin.
4. Elle deneme için Actions > Release > Run workflow: paketler yalnızca artifact olur, yayın yapılmaz.

## İmza

Sertifika yok. macOS paketi ad-hoc imzalıdır (`app/scripts/after-pack.cjs`); Gatekeeper ve SmartScreen uyarısı
beklenir, açma adımları yayın notlarında ve kök README'dedir. İş akışında hiçbir sır kullanılmaz.

## Bilinen: çekirdekte bekleyen tek değişiklik

Dondurulmuş sürümde sandbox işçisinin ikilisi (`sys.executable`) `sys.prefix` dışında kalır; macOS seatbelt profili
onu okutmaz ("Could not load PyInstaller's embedded PKG archive"). Düzeltme
`core/src/cadai_core/backends/sandbox.py::_python_read_roots` içindedir (donmuşsa `Path(sys.executable).resolve().parent`
ekle). Çekirdeğe girene kadar `apply_core_patches.py` aynısını dondurulan kopyaya uygular, girince kendiliğinden devre
dışı kalır. `-I -S -c`, `-I <betik>` ve `-m` çağrılarını `entry.py` yorumlar; başka çekirdek değişikliği gerekmedi.

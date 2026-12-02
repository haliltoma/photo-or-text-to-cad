// Release notes (Turkish) from the per-platform status files the build jobs wrote.
//   node packaging/make-release-notes.mjs <tag> <status-dir> <assets-dir>   > notes.md
// A platform is "published" only when its packages are in <assets-dir>; the verification level is stated
// from what the CI job really did, never assumed. Hand verification is a constant below, edit it per release.
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const [tag, statusDir, assetsDir] = process.argv.slice(2)
const REPO = 'https://github.com/haliltoma/photo-or-text-to-cad'

// What a human did by hand for THIS release (nothing is claimed for the platforms not listed).
const HAND_VERIFIED = {
  'macos-arm64': 'Geliştirme makinesinde paketlenmiş uygulama ayrı veri klasörüyle açıldı; gömülü çekirdek, gerçek hat ve model üretimi uçtan uca denendi.'
}
const PLATFORMS = [
  ['macos-arm64', 'macOS, Apple Silicon (arm64)'],
  ['macos-x64', 'macOS, Intel (x64)'],
  ['windows-x64', 'Windows 10/11 (x64)'],
  ['linux-x64', 'Linux (x64)']
]
const FILE_RE = {
  'macos-arm64': /-mac-arm64\./,
  'macos-x64': /-mac-x64\./,
  'windows-x64': /-win-x64/,
  'linux-x64': /-linux-(x64|x86_64|amd64)|_amd64/
}

const statuses = {}
// download-artifact keeps the upload's folder layout, so the files may sit in a subfolder: search the tree.
const walk = (dir) =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]))
if (existsSync(statusDir)) {
  for (const f of walk(statusDir).filter((p) => p.endsWith('.json'))) {
    const s = JSON.parse(readFileSync(f, 'utf8'))
    statuses[s.leg] = s
  }
}
const assets = existsSync(assetsDir) ? readdirSync(assetsDir) : []
const word = (o) => ({ success: 'geçti', failure: 'KALDI', skipped: 'çalışmadı', cancelled: 'iptal' })[o] ?? 'bilinmiyor'

const rows = PLATFORMS.map(([leg, name]) => {
  const s = statuses[leg]
  const files = assets.filter((a) => FILE_RE[leg].test(a) && !a.startsWith('SHA256'))
  const published = files.length > 0
  const ci = s
    ? `CI: çekirdek duman testi ${word(s.core_smoke)}, paketleme ${word(s.package)}, uygulama duman testi ${word(s.app_smoke)}`
    : 'CI sonucu yok'
  const noSandbox = leg.startsWith('windows') || leg.startsWith('linux')
  const caveat = noSandbox
    ? ' Bu çekirdek sürümünde bu platformda güçlü sandbox yok: duman testi model üretimini değil, çekirdeğin bunu açıkça bildirip model kodunu çalıştırmamasını doğruladı.'
    : ''
  const hand = HAND_VERIFIED[leg] ?? 'Gerçek bir makinede elle denenmedi.'
  const state = published ? 'Yayında' : 'YAYINA KONMADI: duman testi geçmedi (deneysel, çalışmıyor)'
  return `| ${name} | ${state} | ${ci}${s?.run_url ? ` ([günlük](${s.run_url}))` : ''}.${caveat} | ${hand} |`
})

console.log(`# cadai-maker ${tag}: ön sürüm (alpha)

Metinden ya da fotoğraftan **doğrulanmış, 3D yazıcıda basılabilir model** üreten masaüstü uygulamasının ilk kurulabilir paketleri.
**Bu bir ön sürümdür.** Yalnızca macOS Apple Silicon üzerinde geliştirildi ve elle denendi; diğer platform paketleri CI'da derlendi ve aşağıdaki düzeyde duman testinden geçti. Hiçbir parça gerçek bir yazıcıda basılarak doğrulanmadı.

## Hangi paket hangi düzeyde doğrulandı

| Platform | Durum | CI doğrulaması | Elle doğrulama |
|---|---|---|---|
${rows.join('\n')}

Duman testi: gömülü çekirdek \`--version\` verir, daemon başlar ve \`/v1/health\` yanıtlar, MCP sunucusu araçlarını listeler, paketli kılavuz okunur, gerçek hat bir L braketi (build123d kaynağı) sandbox'ta üretir ve STL ölçüleri doğrulanır; paketli uygulama ayrı veri klasörüyle açılır ve kapanınca süreç bırakmaz. Güçlü sandbox olmayan sistemde çekirdeğin bunu anlaşılır biçimde bildirmesi beklenir (model kodu çalıştırılmaz).

## Paketler imzasız: nasıl açılır

Apple Developer ID / Windows kod imzalama sertifikası yok. Paketler bu yüzden işletim sisteminden uyarı alır; zararlı oldukları anlamına gelmez, yalnızca "tanınan bir geliştirici" olmadıkları anlamına gelir. Her dosyanın sha256 özeti \`SHA256SUMS.txt\` içindedir.

- **macOS:** dmg'yi açıp uygulamayı Uygulamalar'a sürükleyin. İlk açılışta "geliştirici doğrulanamadı" çıkarsa: uygulamaya sağ tıklayıp **Aç**'ı seçin ve onaylayın; ya da Sistem Ayarları > Gizlilik ve Güvenlik altında "Yine de aç"a basın. Terminalden: \`xattr -dr com.apple.quarantine /Applications/cadai-maker.app\`. Uygulama ad-hoc imzalıdır (Apple Silicon bunu şart koşar). İlk açılışta macOS çekirdeğin yüzlerce dosyasını tarar; bu 10-30 sn sürebilir.
- **Windows:** SmartScreen "Windows bilgisayarınızı korudu" derse **Ek bilgi > Yine de çalıştır**. Taşınabilir zip için klasörü açıp \`cadai-maker.exe\` çalıştırın.
- **Linux:** AppImage için \`chmod +x\` yapıp çalıştırın (FUSE 2 gerekir; yoksa \`--appimage-extract-and-run\`). Debian/Ubuntu: \`sudo apt install ./cadai-maker-*.deb\`.

## Gereksinimler

- Yapay zekâ paneli için kurulu **Claude Code** (başka MCP istemcileri Ayarlar > "Gelişmiş: başka bir programdan bağlan" ile bağlanır; komut gömülü çekirdeği gösterir).
- Dilimleyici (OrcaSlicer) ilk açılışta uygulama tarafından indirilir (yaklaşık 100 MB); internet gerekir.
- Disk: kurulum yaklaşık 0,7 GB.

## Bilinen sınırlar

- **Windows ve Linux:** hiç gerçek makinede denenmedi. Güvenilmeyen model kodunu çalıştıran sandbox yalnızca macOS'ta güçlü kipte çalışır; Windows/Linux'ta çekirdek güvenli olmadığı için model kodunu çalıştırmayı reddedebilir, yani model üretimi çalışmayabilir.
- Intel Mac paketi CI'da derlenir; hiç denenmedi.
- Fotoğraftan doğrudan 3D model üretimi yok; ölçüler kullanıcıdan gelir.
- Köprü, sarkma, çarpılma eşikleri kalibrasyon baskılarıyla doğrulanmadı.
- Otomatik güncelleme yok; yeni sürümü elle indirin.
- Windows arm64 ve Alpine (musl) desteklenmez (geometri çekirdeği için tekerlek yok).

Kaynak ve ayrıntılar: ${REPO}`)

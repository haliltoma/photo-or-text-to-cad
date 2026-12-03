/**
 * Every sentence of the "Yapay zekâ" panel (the AI terminal inside the app). Product names never appear
 * here: the program's own name arrives from the main process (`AiClientStatus.name`) and the connected
 * client's name from the daemon (`/v1/clients`). Only `src/shared/aiClients.ts` may name products.
 */
export const AI_TEXT = {
  title: 'Yapay zekâ',
  topbarLabel: 'Yapay zekâ',
  topbarTitle: 'Yapay zekâ panelini aç ya da küçült',
  topbarRunningSr: ' (çalışıyor)',
  regionLabel: 'Yapay zekâ paneli',
  close: 'Küçült',
  closeLabel: 'Yapay zekâ panelini küçült',

  // ---- before a session
  startHeading: 'Ne yapmak istiyorsun?',
  promptLabel: 'İsteğin',
  promptPlaceholder: 'Örnek: 60 x 40 mm ölçüsünde, iki delikli, 5 mm kalınlığında bir plaka yap.',
  promptHelp: 'Yazdığın istek yapay zekâya ilk mesaj olarak gider. Boş bırakabilirsin.',
  promptLimit: (n: number): string => `En fazla ${n} karakter.`,
  start: 'Başlat',
  starting: 'Başlatılıyor…',
  terminalOnly: 'yalnızca terminali aç',
  clientLegend: 'Yapay zekâ programı',
  statusFound: (version: string | null): string => (version ? `Bulundu, sürüm ${version}` : 'Bulundu'),
  statusMissing: 'Bulunamadı',
  notFound: (name: string): string => `${name} bu bilgisayarda bulunamadı.`,
  notFoundHelp: 'Kurduktan sonra "Yeniden denetle" düğmesine bas.',
  howToInstall: 'Nasıl kurulur?',
  recheck: 'Yeniden denetle',
  checking: 'Bu bilgisayar denetleniyor…',
  statusFailed: 'Durum okunamadı.',
  noneAvailable: 'Başlatılabilecek bir yapay zekâ programı yok.',
  warningsHeading: 'Dikkat',
  customTitle: 'Özel komut',
  customNone: 'Kayıtlı bir özel komut yok.',
  customSaved: (line: string): string => `Kayıtlı komut: ${line}`,
  customLabel: 'Komut',
  customHelp:
    'Başka bir program çalıştırmak için. Komut kabuk olmadan, kelime kelime çalışır; {mcp_config} yazarsan uygulamanın bağlantı dosyasının yolu oraya girer.',
  customSave: 'Komutu kaydet…',
  customSaving: 'Onay bekleniyor…',
  customSavedToast: 'Özel komut kaydedildi.',
  customCancelled: 'Vazgeçildi. Komut kaydedilmedi.',
  others: 'Başka programlar',
  othersHelp:
    'Başka yapay zekâ programlarını bu uygulamanın içinden başlatmak yakında. Şimdilik Ayarlar sekmesindeki "Gelişmiş: başka bir programdan bağlan" bölümünden bağlayabilirsin.',

  // ---- session bar
  running: 'Çalışıyor',
  connecting: 'Hatta bağlanıyor…',
  connected: (name: string | null): string => (name ? `${name} bağlı` : 'Yapay zekâ bağlı'),
  sessionOf: (client: string): string => `Oturum: ${client}`,
  /** Elapsed time of the session and when the program last wrote; no token counts (they cannot be read reliably). */
  activity: (elapsed: string, last: string | null): string =>
    last ? `Süre ${elapsed} · son çıktı ${last}` : `Süre ${elapsed}`,
  stop: 'Durdur',
  stopping: 'Durduruluyor…',
  restart: 'Yeniden başlat',
  ended: {
    user: 'Oturum durduruldu.',
    exit: 'Oturum bitti.',
    crash: (code: number | null, signal: number | null): string =>
      signal
        ? `Beklenmedik şekilde kapandı (sinyal ${signal}).`
        : `Beklenmedik şekilde kapandı (kod ${code ?? '-'}).`,
    appQuit: 'Uygulama kapanırken durduruldu.'
  },
  endedHelp: 'Son çıktı aşağıda duruyor. Yeniden başlatınca yeni bir oturum açılır.',

  // ---- a question on the terminal (permission, "trust this folder"): only the user answers it
  asking: 'Yapay zekâ senden bir onay bekliyor: terminale bak',
  askingHelp: 'Uygulama bu soruya hiçbir şey yazmaz; yanıtı sen terminalde verirsin.',
  askingTrust: (name: string): string =>
    `${name} bu klasöre güvenip güvenmediğini soruyor (uygulamanın kendi çalışma klasörü).`,
  askingTopbar: 'Onay bekliyor',
  askingTopbarSr: ' (yapay zekâ senden onay bekliyor)',
  askingShow: 'Terminali göster',
  /** The program runs without asking (heuristic: footer text); information only. */
  autoModeNote: (name: string): string => `${name} onay sormadan çalışıyor.`,
  /** One plain sentence for Ayarlar and the start guide: what "approve everything" means for this app. */
  autoModeWarning:
    'Yapay zekâ programını "her şeyi kendiliğinden onayla" kipinde çalıştırırsan, bu uygulamanın ona yazdıkları da sorgusuz çalışır.',

  // ---- Ayarlar
  settings: {
    heading: 'Yapay zekâ oturumu',
    autoResume: 'Sıra yapay zekâya gelince kendiliğinden devam ettir',
    autoResumeHelp:
      'Sen bir soruyu yanıtlayınca ya da bir adımı yeniden çalıştırınca, boşta bekleyen yapay zekâya sıranın ona geldiği yazılır.',
    lean: 'Yalın kip (daha az token)',
    leanHelp:
      'Yapay zekâ bu oturumda yalnızca hat araçlarını yükler; diğer bağlantılarını ve becerilerini yüklemez. Yeni oturumda geçerli olur.'
  },

  // ---- terminal
  terminalLabel: 'Yapay zekâ terminali',
  terminalInputLabel: 'Yapay zekâ terminali girişi',
  escapeHint: 'Terminalden çıkmak için F6 ya da Ctrl+Shift+Esc tuşuna bas.',
  quickLabel: 'Yapay zekâya yaz',
  quickPlaceholder: 'Yapay zekâya yaz ve Enter’a bas',
  quickSend: 'Gönder',
  quickDisabled: 'Oturum çalışırken yazabilirsin.',

  // ---- paste and links
  pasteTitle: 'Çok satırlı metin yapıştırılsın mı?',
  pasteBody: (lines: number): string =>
    `Yapıştırdığın metin ${lines} satır. Terminalde her satır ayrı bir komut gibi çalışabilir.`,
  pastePreview: 'İlk satırlar',
  pasteConfirm: 'Yapıştır',
  pasteCancel: 'Vazgeç',
  linkRefused: 'Bu bağlantı açılmadı.',

  // ---- guide / dock links
  dockStart: 'Yapay zekâyı başlat',
  aiRunning: 'Yapay zekâ çalışıyor.',
  aiRunningRest: 'Hatta bağlanınca bu satır kendiliğinden güncellenir.',
  aiShow: 'Yapay zekâ panelini göster'
} as const

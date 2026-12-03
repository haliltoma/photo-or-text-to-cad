/**
 * Every user-visible sentence about "the AI on the other end of the line" lives here, so the UI never
 * names one product. A specific name appears only when the daemon reports it (`/v1/clients` `name`);
 * otherwise the neutral wording is used. Only `src/shared/aiClients.ts` may name products.
 */
const WHO = 'Yapay zekâ'

export const AGENT_TEXT = {
  who: WHO,
  /** Station / run status and announcements. */
  waiting: `${WHO} bekleniyor`,
  waitingFor: (kinds: readonly string[]): string =>
    kinds.length > 0 ? `${WHO} bekleniyor: ${kinds.join(', ')}` : `${WHO} bekleniyor`,
  /** Toast for a live submission. */
  submitted: (kind: string | null): string => (kind ? `${WHO} gönderdi: ${kind}.` : `${WHO} gönderdi.`),
  /** Dock "waiting for the AI". */
  loadingRequest: `${WHO} isteği yükleniyor`,
  working: (name: string | null): string => `${name ?? WHO} çalışıyor…`,
  workingRest: 'İşini bitirince hat kendiliğinden devam eder; senin bir şey yapman gerekmiyor.',
  completesStep: 'Bu adımı yapay zekâ tamamlar.',
  completesStepRest: 'Yapay zekâ çalışmıyor.',
  startHelp: 'Başlatınca bu çalıştırmaya kaldığı yerden devam eder; yeni bir çalıştırma açmaz.',
  /** The three honest states of a live session, and the one where it does not answer. */
  health: {
    working: `${WHO} çalışıyor.`,
    workingRest: 'Terminalde etkinlik var. İşini bitirince hat kendiliğinden devam eder.',
    resuming: 'Yapay zekâ boşta: devam ettiriliyor…',
    resumingRest: 'Ona sıranın geldiği yazıldı. Yanıt vermezse birkaç kez daha denenir.',
    idle: 'Yapay zekâ boşta.',
    idleRest: 'Sıranın ona geldiğini bilmiyor olabilir. "Devam ettir" ona bunu söyler.',
    stuck: 'Yapay zekâ yanıt vermiyor.',
    stuckRest:
      'Hat yapay zekâyı bekliyor ama terminalde etkinlik yok. Devam ettirmeyi dene; olmazsa yeniden başlat.',
    asking: 'Yapay zekâ senden bir onay bekliyor: terminale bak.',
    askingRest: 'Uygulama bu soruya hiçbir şey yazmaz; yanıtı sen terminalde verirsin. Sonra hat devam eder.',
    askingTrust:
      'Yapay zekâ programı bu klasöre güvenip güvenmediğini soruyor (uygulamanın kendi çalışma klasörü).',
    resume: 'Devam ettir',
    resumeSending: 'Gönderiliyor…',
    restart: 'Yapay zekâyı yeniden başlat',
    showTerminal: 'Terminali göster',
    lastActivity: (ago: string): string => `son etkinlik: ${ago}`,
    noActivity: 'son etkinlik: yok'
  },
  connectHint: 'Gelişmiş: başka bir programdan bağlan',
  connectHintHelp: 'Başka bir programı kullanıyorsan Ayarlar sekmesi hazır komutu verir.',
  expectedList: 'Yapay zekâdan beklenenler',
  requestDetail: 'Ayrıntı: yapay zekâya giden istek',
  requestAudience: 'Bu metin yapay zekâya hitap eder; teknik olabilir.',
  /** Report panel and evidence. */
  reportWaiting: 'Bu istasyon yapay zekâdan iş bekliyor',
  submissions: (n: number): string => `Yapay zekânın gönderimleri (${n})`,
  verdictHeading: 'Yapay zekânın hükmü',
  verdictNone: 'Yapay zekâ henüz bir hüküm göndermedi.',
  verdictMissing: 'Yapay zekâ değerlendirmedi',
  verdictUnreadable: 'Yapay zekânın hükmü okunamadı.',
  issues: (n: number): string => `Yapay zekânın bulduğu sorunlar (${n})`,
  briefPreparing: 'Yapay zekâ özeti hazırlıyor',
  /** Banner when the AI starts a run while another one is open. */
  startedRun: 'Yapay zekâ yeni bir çalıştırma başlattı',
  /** Status bar. */
  badge: (name: string | null): string => (name ? `${name} bağlı` : `${WHO} bağlı (MCP)`)
} as const

/** The "Yapay zekâ bağlantıları" screen (Ayarlar). Product names come from `src/shared/aiClients.ts` only. */
export const CONNECT_TEXT = {
  tab: 'Ayarlar',
  title: 'Gelişmiş: başka bir programdan bağlan',
  intro:
    'Yapay zekâyı uygulamanın içinden başlatmak için üstteki "Yapay zekâ" düğmesini kullan; burası başka programlar içindir. ' +
    'Hat, MCP destekleyen herhangi bir yapay zekâ istemcisiyle çalışır; tek bir ürüne bağlı değildir. ' +
    'İstemciniz hatta kendi MCP sunucusu üzerinden bağlanır ve işi o sürer; siz burada izler ve onaylarsınız.',
  statusConnected: 'Bağlı',
  statusNone: 'Bağlı yapay zekâ yok',
  neverSeen: 'Henüz hiçbir istemci bağlanmadı.',
  lastSeen: (ago: string): string => `Son görülme: ${ago}`,
  lastSeenConnected: (ago: string): string => `Son sinyal: ${ago}`,
  waiting: 'Bağlantı bekleniyor…',
  waitingHelp:
    'İstemcinizi aşağıdaki yönergeyle ayarlayıp yeni bir oturum başlatın. Bağlanınca bu durum kendiliğinden "bağlı"ya döner; sayfayı yenilemeniz gerekmez.',
  pickerLegend: 'İstemci',
  stepsHeading: 'Adımlar',
  copy: 'Kopyala',
  copied: 'Kopyalandı',
  copiedStatus: (label: string): string => `Kopyalandı: ${label}`,
  copyFailed: 'Kopyalanamadı. Metni seçip elle kopyalayın.',
  sameCore:
    'Komuttaki veri klasörü uygulamayla aynı olmalı: farklı olursa istemci başka bir çekirdeğe bağlanır ve burada hiçbir şey görünmez.',
  dataDir: (dir: string | null): string =>
    dir ? `Veri klasörü: ${dir}` : 'Veri klasörü: varsayılan (uygulamayla aynı)',
  coreMissing: (dir: string): string =>
    `Çekirdek klasörü bu yolda bulunamadı: ${dir}. Komutu kopyalamadan önce yolu kontrol edin.`,
  launchLoading: 'Bu makinenin yolları okunuyor…',
  launchFailed: 'Bu makinenin yolları okunamadı.',
  retry: 'Yeniden dene',
  source: (host: string, date: string): string => `Kaynak: ${host} · ${date} tarihinde doğrulandı`,
  /** Accessible name: starts with the visible text (label-in-name), then says what it is and where it opens. */
  sourceLabel: (visible: string, title: string): string => `${visible}. ${title}. Dış tarayıcıda açılır.`,
  unverifiedHeading: 'Doğrulanamayanlar',
  notesHeading: 'Notlar',
  readOnly:
    'Bu ekran yalnızca gösterir: bilgisayarınızdaki hiçbir istemci ayarını değiştirmez, hiçbir istemciye kendiliğinden sunucu eklemez.'
} as const

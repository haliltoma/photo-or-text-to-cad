/**
 * Every word of the "Başlangıç rehberi" lives here (one dictionary, ready for translation).
 *
 * Writing rules, enforced by tests/unit/guideText.test.ts:
 *  - every sentence has at most 20 words, in the active voice, with no hedging;
 *  - no jargon ("daemon", "artifact", "istasyon kapısı", "token", "endpoint", "stdio");
 *  - "MCP" appears exactly once, with its explanation.
 * Product names stay out of this file (only src/shared/aiClients.ts may name them).
 */

export const STEP_IDS = ['what', 'connect', 'ask', 'answer', 'halt', 'printer', 'files'] as const
export type StepId = (typeof STEP_IDS)[number]

export interface StepText {
  /** Short name in the step list. */
  title: string
  /** Heading of the explanation (a question or an instruction). */
  heading: string
  /** One-line summary under the title in the list is not used; the heading says it all. */
  lead: string
}

export const GUIDE_TEXT = {
  title: 'Başlangıç rehberi',
  subtitle: 'Sırayla, kısa adımlarla. İşi yaptıkça adımlar kendiliğinden tamamlanır.',
  topbarLabel: 'Rehber',
  topbarTitle: 'Başlangıç rehberini aç ya da küçült',
  topbarProgressSr: ' adım tamamlandı',
  topbarAllDone: ' (hepsi tamamlandı)',
  menuOpen: 'Başlangıç rehberini aç',
  later: 'Şimdi değil',
  minimize: 'Küçült',
  restart: 'Rehberi yeniden başlat',
  restartDone: 'Rehber baştan başladı.',
  stepsLabel: 'Rehber adımları',
  count: (done: number, total: number): string => `${done}/${total} adım`,
  stepName: (n: number, title: string): string => `Adım ${n}: ${title}`,

  status: {
    done: 'Tamamlandı',
    next: 'Sırada',
    todo: 'Yapılacak'
  },

  actions: {
    markRead: 'Okudum',
    markDone: 'Bu adımı elle tamamlandı say',
    undo: 'Geri al',
    goNext: 'Sıradaki adıma geç',
    show: 'Ekranda göster',
    doneLine: 'Bu adım tamamlandı.',
    autoDoneLine: 'Bu adım kendiliğinden tamamlandı.'
  },

  feedback: {
    step: (n: number, title: string): string => `Güzel. ${n}. adım tamamlandı: ${title}.`,
    undone: (title: string): string => `Geri alındı: ${title}.`,
    all: 'Hepsi tamam. İlk parçan hazır.',
    allMore: 'Rehber küçüldü. Üstteki Rehber düğmesiyle istediğin zaman yeniden açabilirsin.',
    spot: (where: string): string => `Vurgulandı: ${where}.`
  },

  steps: {
    what: {
      title: 'Bu uygulama ne yapar?',
      heading: 'Bu uygulama ne yapar?',
      lead: 'Üç cümlede özet.'
    },
    connect: {
      title: 'Yapay zekâyı başlat',
      heading: 'Yapay zekâyı başlat',
      lead: 'Tek düğme yeter.'
    },
    ask: {
      title: 'İsteğini buraya yaz',
      heading: 'İsteğini uygulamanın içinden yaz',
      lead: 'İsteğini yapay zekâ paneline yaz ve Başlat düğmesine bas.'
    },
    answer: {
      title: 'Soruları yanıtla ve özeti onayla',
      heading: 'Soruları yanıtla ve özeti onayla',
      lead: 'Yapay zekâ önce bir tasarım özeti hazırlar.'
    },
    halt: {
      title: 'Hat durursa',
      heading: 'Hat durursa ne yapmalısın?',
      lead: 'Durmak hata değildir. Güvenlik önlemidir.'
    },
    printer: {
      title: 'Yazıcını seç',
      heading: 'Yazıcını ve malzemeni seç',
      lead: 'Bir kez seçersin; hat sonra bunu önerir.'
    },
    files: {
      title: 'Dosyalarını al',
      heading: 'Dosyalarını al',
      lead: 'Hat bitince dosyalar alttaki teslim panelinde görünür.'
    }
  } satisfies Record<StepId, StepText>,

  what: {
    sentences: [
      'Sen ne istediğini bir yapay zekâya yazarsın.',
      'Yapay zekâ parçanın 3B modelini üretir.',
      'Bu uygulama modeli denetler; sen izlersin ve dosyanı alırsın.'
    ],
    flowLabel: 'Hattın dört aşaması',
    flow: ['Sen yazarsın', 'Yapay zekâ modeli üretir', 'Uygulama denetler', 'Sen dosyanı alırsın'],
    stationsNote:
      'Hattın her durağına istasyon denir: kabul, analiz, yol seçimi, üretim, sayısal doğrulama, görsel doğrulama, basılabilirlik, dilimleme, geri besleme ve teslim.',
    honest: 'Fotoğraftan model üretme henüz yok; sonraki sürümde gelecek.'
  },

  connect: {
    startLead: 'Yapay zekâ bu uygulamanın içinde başlar. Kurulum ya da komut gerekmez.',
    startButton: 'Yapay zekâyı başlat',
    running: 'Yapay zekâ çalışıyor. Hatta bağlanması birkaç saniye alır.',
    showPanel: 'Yapay zekâ panelini göster',
    mcpLine:
      'MCP: yapay zekânın bu uygulamayla konuşma yolu. Uygulama bu yolu senin için kendiliğinden kurar.',
    connected: 'Bağlandı ✓',
    connectedLine: 'Yapay zekân bu uygulamaya bağlı. Sıradaki adıma geçebilirsin.',
    waiting: 'Henüz bağlanmadı',
    wasConnected: 'Daha önce bağlandı ✓',
    wasConnectedLine: 'Şu an bağlı değil. Yapay zekâyı yeniden başlatınca burası güncellenir.',
    waitingLine: 'Düğmeye basınca burası kendiliğinden değişir. Sayfayı yenilemen gerekmez.',
    helpHeading: 'Bağlanmadı mı?',
    helpItems: [
      'Yapay zekâ panelindeki yazıları oku. Bir sorun varsa orada görünür.',
      'Panelde Yeniden başlat düğmesine bas.',
      'Başka bir programı kullanıyorsan Ayarlar sekmesindeki Gelişmiş bölümüne bak.'
    ],
    moreDetails: 'Gelişmiş: başka bir programdan bağlan'
  },

  ask: {
    intro: 'Hazır bir örnek var. Tek tıkla yapay zekâ panelindeki kutuya girer.',
    promptLabel: 'Örnek istek',
    prompt:
      '60 x 40 mm ölçüsünde, 5 mm kalınlığında bir plaka yap. Plakada 6 mm çaplı iki delik olsun. ' +
      'Delikler uzun kenar boyunca, uçlardan 10 mm içeride ve genişliğin ortasında olsun. ' +
      'Plakayı bir rafa vidalayacağım. Bunu cadai-maker hattıyla üret.',
    useExample: 'Örneği Başlat kutusuna aktar',
    transferred: 'Örnek isteğin kutuda. Başlat düğmesine basabilirsin.',
    tipsHeading: 'Kendi parçan için ne yazmalısın?',
    tips: [
      'Ölçüleri milimetre olarak ver.',
      'Deliklerin sayısını ve yerini söyle.',
      'Parçanın ne işe yarayacağını yaz.'
    ],
    doneWhen: 'Yapay zekâ hattı başlatınca bu adım kendiliğinden tamamlanır.',
    notYet: 'Yapay zekâ henüz bir çalıştırma başlatmadı.'
  },

  answer: {
    sentences: [
      'Yapay zekâ önce bir tasarım özeti hazırlar.',
      'Eksik bir ölçü varsa uygulama sana soru sorar.',
      'Soru ekranın altındaki karar alanında çıkar. Yanıtını yaz ve Yanıtla düğmesine bas.',
      'Yanıtladıktan sonra yapay zekâ kendiliğinden devam eder.',
      'Özet kartı sağ panelde, Girdi ve özet sekmesinde durur.',
      'Özetteki ölçüleri oku. Yanlış bir ölçü görürsen yapay zekâya söyle.'
    ],
    doneWhen: 'Analiz bitip özet onaylanınca bu adım kendiliğinden tamamlanır.',
    spotDock: 'karar alanı',
    spotSide: 'sağ panel'
  },

  halt: {
    sentences: [
      'Hat durursa bu hata değildir. Güvenlik önlemidir.',
      'Uygulama bir ölçü tutmazsa hattı bilerek durdurur; yanlış parça teslim edilmez.',
      'Kırmızı şerit iki sayı gösterir: beklenen ve ölçülen.',
      'Çoğu durumda yapay zekâ sorunu kendisi düzeltir ve hat devam eder.',
      'Fark senin için önemsizse karar sana aittir: Uyarıyı kabul et düğmesine bas ve nedenini yaz.'
    ]
  },

  printer: {
    sentences: [
      'Dilimleyici, modeli yazıcının anlayacağı komutlara çevirir.',
      'Uygulama onu ilk açılışta kendisi indirir; ilerlemeyi alttaki durum çubuğunda görürsün.',
      'Sonra Ayarlar sekmesinde yazıcını ve filamentini seç.',
      'Varsayılan yazıcım olarak kaydet düğmesine bas.',
      'Hat her çalıştırmada bu kurulumu sana yine onaylatır.'
    ],
    slicerReady: 'Dilimleyici hazır ✓',
    slicerWorking: 'Dilimleyici hazırlanıyor…',
    slicerMissing: 'Dilimleyici henüz hazır değil',
    printerSaved: 'Yazıcın kaydedildi ✓',
    printerMissing: 'Yazıcı henüz seçilmedi',
    openSettings: 'Ayarlar sekmesini aç',
    doneWhen: 'Dilimleyici hazır olup yazıcını kaydedince bu adım kendiliğinden tamamlanır.'
  },

  files: {
    sentences: [
      'Hat bitince dosyaların alttaki teslim panelinde görünür.',
      'Dosyayı klasörde göster ya da Farklı kaydet ile istediğin yere kaydet.'
    ],
    kinds: [
      { name: 'STL', text: 'STL: 3B yazıcıya vereceğin dosya.' },
      { name: 'G-code', text: 'G-code: yazıcının doğrudan okuduğu dosya.' },
      { name: 'STEP', text: 'STEP: başka CAD programlarında açacağın dosya.' },
      {
        name: 'Model kodu',
        text: 'Model kodu: parçayı üreten küçük program. Ölçüyü sonradan değiştirmek için yapay zekâya ver.'
      }
    ],
    doneWhen: 'İlk teslim gelince bu adım kendiliğinden tamamlanır.',
    spotDock: 'teslim paneli'
  },

  next: {
    title: 'Sırada ne var?',
    heading: 'Sırada ne var?',
    sentences: [
      'Fotoğraftan model üretme henüz yok; sonraki sürümde gelecek.',
      'Katman önizlemesi de sonraki sürümde gelecek.',
      'İstersen çalıştırmadan önce Dilimleme yapma, yalnızca model dosyalarını ver seçeneğini açabilirsin.',
      'O zaman hat yazıcı seçmeden modeli teslim eder.'
    ]
  },

  celebrate: {
    heading: 'Rehber bitti',
    text: 'İlk parçanı baştan sona yaptın. Artık kendi parçalarını isteyebilirsin.'
  },

  start: {
    title: 'Başlamak için',
    next: (title: string): string => `Sıradaki adım: ${title}`,
    open: 'Rehberi aç',
    openStep: 'Bu adımı aç'
  }
} as const

export type GuideText = typeof GUIDE_TEXT

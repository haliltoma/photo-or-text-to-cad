/**
 * Words of the print screens, in one place. Plain Turkish for someone who has never touched a slicer:
 * short sentences, no "profil", "override" or "G-code" without saying what it is.
 */
export const PRINT_TEXT = {
  slicer: {
    heading: 'Dilimleyici',
    what: 'Dilimleyici, modeli yazıcının anlayacağı komutlara çevirir. Uygulama onu kendisi kurar; model üretmek için gerekmez.',
    working: 'Dilimleyici hazırlanıyor',
    workingHelp: 'Bu sırada uygulamayı kullanmaya devam edebilirsin.',
    stages: ['İndiriliyor', 'Doğrulanıyor', 'Deneme dilimi', 'Hazır'] as const,
    downloading: (pct: string): string => `İndiriliyor ${pct}`,
    preparing: 'Hazırlanıyor',
    verifying: 'Doğrulanıyor ve deneme dilimi yapılıyor',
    elapsed: (t: string): string => `Geçen süre: ${t}`,
    active: (v: string): string => `Etkin sürüm: ${v}`,
    previous: (v: string): string => `Önceki sürüm: ${v} (yedek olarak duruyor)`,
    lastTest: (ok: boolean, when: string): string =>
      `Son deneme dilimi: ${ok ? 'başarılı' : 'başarısız'}${when ? `, ${when}` : ''}`,
    noTest: 'Henüz deneme dilimi yapılmadı.',
    install: 'Dilimleyiciyi kur',
    retry: 'Yeniden dene',
    checkNow: 'Şimdi denetle',
    checking: 'Denetleniyor…',
    upToDate: 'Dilimleyici güncel.',
    updateFound: (v: string): string => `Yeni sürüm var: ${v}. Güvenli akışla kuruluyor.`,
    rollback: 'Önceki sürüme dön',
    rollbackMissing:
      'Önceki sürüme dönmek için çekirdekte bir uç nokta gerekiyor; şimdilik elle yapılamıyor.',
    auto: 'Dilimleyiciyi kendiliğinden kur ve güncelle',
    autoHelp: 'Kapatırsan hiçbir şey indirilmez. İstediğin zaman “Şimdi denetle”yi kullanabilirsin.',
    detail: 'Ayrıntı',
    missing: 'Dilimleyici kurulu değil. Baskı raporları için gerekir.',
    unavailable: 'Bu çekirdek baskı özelliğini sunmuyor.',
    updated: (v: string): string => `Dilimleyici güncellendi (${v}).`
  },
  printer: {
    heading: 'Yazıcı ve malzeme',
    intro: 'Bir kez seç; her çalıştırmada bu kurulum önerilir. Yine de her seferinde onay istenir.',
    none: 'Henüz varsayılan yazıcı seçilmedi.',
    machineHeading: '1. Yazıcın',
    machineSearch: 'Yazıcı ara (üretici, model)',
    machineHint: 'Yazdıkça liste süzülür.',
    filamentHeading: '2. Filament',
    unknownHeading: 'Uyumluluğu bilinmeyenler',
    unknownHelp: 'Bu yazıcıyla uyumlu olup olmadığını dilimleyici baskı sırasında kontrol eder.',
    processHeading: '3. Kalite',
    plateHeading: '4. Tabla tipi',
    plateAuto: (why: string): string => `Tabla tipi kendiliğinden seçildi: ${why}`,
    platePick: 'Bu filament birden çok tabla tipi tanımlıyor. Tablana uyanı seç.',
    summaryHeading: 'Seçtiğin kurulum',
    save: 'Varsayılan yazıcım olarak kaydet',
    saving: 'Kaydediliyor…',
    saved: 'Kaydedildi.',
    change: 'Değiştir',
    cancel: 'Vazgeç',
    pickFirst: 'Önce bir yazıcı seç.',
    waitSlicer: 'Yazıcı listesi, dilimleyici hazır olunca açılır.',
    loadFailed: 'Liste yüklenemedi.',
    noResult: 'Bu aramayla yazıcı bulunamadı.',
    selfPick: 'Yazıcımı kendim seçeyim',
    selfPickHelp: 'Yapay zekâyı beklemeden yazıcını ve filamentini buradan seçebilirsin.',
    badge: 'Varsayılan yazıcı',
    needAll: 'Kaydetmek için yazıcı, filament, kalite ve tabla tipi gerekir.'
  },
  setupCard: {
    heading: 'Baskı kurulumunu onayla',
    approve: 'Onayla',
    change: 'Değiştir',
    mine: 'Senin kararın',
    warn: 'Uyarı'
  },
  decision: {
    badge: 'Senin kararın',
    help: 'Bu soruyu yalnızca sen, uygulamadan yanıtlayabilirsin.',
    marker: 'Kararın bekleniyor ↑',
    markerHelp: 'Yapay zekâ senden bir karar bekliyor. Soru ekranın altında.',
    settingsHeading: 'Kararlar',
    settingsLabel: 'Karar sorularını yalnızca uygulamadan yanıtla',
    settingsHelp:
      'Onay, kurulum ve geri besleme gibi kararları yapay zekâ senin yerine veremez. Kapatırsan yapay zekâ da yanıtlayabilir.'
  },
  options: {
    label: 'Dilimleme yapma, yalnızca model dosyalarını ver',
    help: 'Açarsan hat modeli üretir ve teslim eder; yazıcı seçimi, basılabilirlik raporu ve G-code olmaz.',
    saved: 'Yalnızca model verilecek.'
  },
  printability: {
    heading: 'Basılabilirlik',
    orientation: 'Baskı yönü',
    candidates: 'Diğer yönler',
    settings: 'Hattın uygulayacağı ayarlar',
    noSettings: 'Profil ayarlarına dokunulmayacak.',
    measured: 'Ölçülen',
    threshold: 'Eşik',
    approx: 'Yaklaşık ölçüm',
    notMeasured: 'Ölçülmeyenler',
    notMeasuredNote:
      'Bu rapor yalnızca ölçülebilenleri söyler. Köprü ve kalibrasyona bağlı değerler genel varsayılanlarla hesaplandıysa raporda yazar.',
    calibrationGeneric: 'Kalibrasyon ölçülmedi: genel varsayılan değerler kullanıldı.',
    showOnModel: 'Modelde göster',
    noRegion: 'Modelde işaretlenecek bir yer yok.',
    unreadable: 'Basılabilirlik raporu okunamadı.'
  },
  slice: {
    heading: 'Dilimleme',
    time: 'Baskı süresi',
    filament: 'Filament',
    layers: 'Katman',
    support: 'Destek',
    nozzle: 'Nozül sıcaklığı',
    bed: 'Tabla sıcaklığı',
    slicer: 'Dilimleyici',
    settings: 'Uygulanan ayarlar',
    verify: 'G-code doğrulaması',
    verifyOk: 'G-code, seçtiğin ayarlarla birebir uyumlu.',
    verifyBad: 'G-code seçilen ayarlarla uyuşmuyor; bu dosya teslim edilmez.',
    expected: 'Beklenen',
    actual: 'Ölçülen',
    unreadable: 'Dilimleme raporu okunamadı.',
    layersSoon: 'Katmanlar: yakında',
    layersSoonHelp: 'Katman önizlemesi sonraki sürümde gelecek.'
  },
  feedback: {
    heading: 'Geri besleme',
    intro: 'Dilimleme bitti. Hat birkaç iyileştirme öneriyor. İstediklerini seç.',
    accept: 'Böyle bas',
    apply: 'Seçilenleri uygula',
    stop: 'Durdur',
    expected: 'Beklenen etki',
    why: 'Neden',
    none: 'Öneri yok.',
    selectOne: 'Uygulamak için en az bir öneri seç.',
    rerunHeading: 'Yeniden çalıştırma gerekiyor',
    rerunWhat: (station: string): string =>
      `Seçtiğin öneriler kaydedildi. Uygulanması için hat ${station} adımından yeniden çalışacak.`,
    rerunButton: (station: string): string => `${station} adımından yeniden çalıştır`,
    rerunInfo: {
      printability: 'Yön değişti; basılabilirlik yeniden denetleniyor.',
      slice: 'Ayar değişti; model yeniden dilimleniyor.',
      build: 'Model değişecek; üretim baştan yapılıyor.',
      analysis: 'Ölçüler gözden geçiriliyor.'
    } as Record<string, string>
  },
  delivery: {
    heading: 'Baskı',
    gcodeHelp: 'G-code: yazıcının doğrudan okuduğu dosya.',
    modelOnly:
      'Bu çalıştırmada dilimleme yapılmadı; bu yüzden G-code yok. Yalnızca model dosyaları teslim edildi.',
    time: 'Süre',
    filament: 'Filament',
    printer: 'Yazıcı',
    material: 'Malzeme',
    quality: 'Kalite'
  }
} as const

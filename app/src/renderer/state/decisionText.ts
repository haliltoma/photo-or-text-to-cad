import type { ConnectionState } from './connection'

export const DECISION_TEXT = {
  bannerRequired:
    'Karar vermek için arka plan hizmetinin yeniden başlatılması gerekiyor. Hizmeti bir yapay zekâ istemcisi başlattığı için ' +
    'özet onayı, uyarı kabulü ve yazıcı kurulumu gibi kararlar şimdilik pasif. Süren iş bitince uygulama hizmeti kendisi yeniden başlatır.',
  bannerOptional:
    'Hizmeti bir yapay zekâ istemcisi başlattı. Kararlar çalışıyor, ama karar anahtarının korumasından yararlanmak için hizmetin ' +
    'yeniden başlatılması gerekiyor. Süren iş bitince uygulama bunu kendisi yapar.',
  restartNow: 'Şimdi yeniden başlat',
  restartWarn: 'Süren iş yarıda kalır; hizmet açılınca kaldığı yerden sürdürülebilir.',
  blockedReason: 'Karar vermek için önce arka plan hizmetinin yeniden başlatılması gerekiyor (üstteki uyarı).'
} as const

/** Why the user's decision buttons are passive right now; `null` when they work. */
export function decisionBlock(c: Pick<ConnectionState, 'keyless'>): string | null {
  return c.keyless === 'required' ? DECISION_TEXT.blockedReason : null
}

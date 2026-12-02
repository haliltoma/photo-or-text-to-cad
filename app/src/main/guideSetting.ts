/**
 * Explicit "start guide off" setting: `CADAI_GUIDE=off` adds `?guide=off` to the page address.
 * The renderer then never opens the guide by itself (it can still be opened by hand). Tests use it so
 * the guide does not cover the empty start state they check; users do not need it.
 */
export function withGuideSetting(url: string, env: Record<string, string | undefined>): string {
  if (env.CADAI_GUIDE?.trim().toLowerCase() !== 'off') return url
  const u = new URL(url)
  u.searchParams.set('guide', 'off')
  return u.toString()
}

/**
 * Explicit "no automatic slicer set-up" setting: `CADAI_SLICER_AUTO=off` adds `?slicer=off`. The renderer then
 * neither installs nor updates the slicer by itself (it can still be done by hand in Ayarlar). Tests use it so a
 * daemon without a slicer does not download 100 MB; users do not need it.
 */
export function withSlicerSetting(url: string, env: Record<string, string | undefined>): string {
  if (env.CADAI_SLICER_AUTO?.trim().toLowerCase() !== 'off') return url
  const u = new URL(url)
  u.searchParams.set('slicer', 'off')
  return u.toString()
}

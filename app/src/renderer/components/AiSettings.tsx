import { useEffect, useState } from 'react'
import type { AiSettings as Settings } from '../../shared/aiNudge'
import type { CadaiBridge } from '../../shared/bridge'
import { AI_TEXT } from '../state/aiText'

export type AiSettingsBridge = Pick<CadaiBridge, 'aiGetSettings' | 'aiSetSettings'>

/** Ayarlar: the two switches of the AI session inside the app. Both are on by default. */
export function AiSettings({ bridge }: { bridge: AiSettingsBridge }) {
  const [settings, setSettings] = useState<Settings | null>(null)

  useEffect(() => {
    let cancelled = false
    bridge
      .aiGetSettings()
      .then((s) => !cancelled && setSettings(s))
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [bridge])

  const change = (patch: Partial<Settings>): void => {
    setSettings((s) => (s ? { ...s, ...patch } : s))
    void bridge
      .aiSetSettings(patch)
      .then(setSettings)
      .catch(() => {})
  }

  return (
    <section className="cn-sec" aria-labelledby="ais-title" data-testid="ai-settings">
      <h3 id="ais-title">{AI_TEXT.settings.heading}</h3>
      <p className="help" data-testid="ai-auto-warning">
        {AI_TEXT.autoModeWarning}
      </p>
      <label className="sl-auto">
        <input
          type="checkbox"
          checked={settings?.autoResume ?? true}
          disabled={settings === null}
          data-testid="ai-auto-resume"
          onChange={(e) => change({ autoResume: e.target.checked })}
        />
        <span>
          {AI_TEXT.settings.autoResume}
          <span className="help sl-auto-help">{AI_TEXT.settings.autoResumeHelp}</span>
        </span>
      </label>
      <label className="sl-auto">
        <input
          type="checkbox"
          checked={settings?.lean ?? true}
          disabled={settings === null}
          data-testid="ai-lean"
          onChange={(e) => change({ lean: e.target.checked })}
        />
        <span>
          {AI_TEXT.settings.lean}
          <span className="help sl-auto-help">{AI_TEXT.settings.leanHelp}</span>
        </span>
      </label>
    </section>
  )
}

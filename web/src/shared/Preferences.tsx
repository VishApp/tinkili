import { deviceTrial } from './SpeechEngine'
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { LanguagePicker } from './LanguagePicker'
import { locales, type Locale } from './languages'
import { useWords } from './ui'

const Settings = createContext<{
  speech: string
  device: boolean
  setDevice: (value: boolean) => void
  setSpeech: (id: string) => void
  display: (id: string) => void
}>(null!)
export const useSettings = () => useContext(Settings)
export function LanguageSettings({
  language,
  switchLanguage,
  children,
}: {
  language: Locale
  switchLanguage: (language: Locale) => void
  children: ReactNode
}) {
  const [device, setDevice] = useState(() => {
    try {
      return deviceTrial && localStorage.getItem('tinkili-stt') === 'device'
    } catch {
      return false
    }
  })
  const [speech, setSpeech] = useState(() => {
    try {
      const id = localStorage.getItem('tinkili-speech')
      if (id && Object.hasOwn(locales, id)) return id
    } catch {}
    return 'auto'
  })
  useEffect(() => {
    document.documentElement.lang = language.id + '-IN'
    document.documentElement.dir = language.rtl ? 'rtl' : 'ltr'
    try {
      localStorage.setItem('tinkili-display', language.id)
      localStorage.setItem('tinkili-speech', speech)
      localStorage.setItem('tinkili-stt', device ? 'device' : 'sarvam')
    } catch {}
  }, [language, speech, device])
  return (
    <Settings.Provider
      value={{ speech, setSpeech, device, setDevice, display: (id) => switchLanguage(locales[id]) }}
    >
      {children}
    </Settings.Provider>
  )
}
export function Preferences({
  disabled,
  onDisplay,
  voiceConfigured,
}: {
  disabled?: boolean
  voiceConfigured?: boolean
  onDisplay?: (id: string) => void
}) {
  const { locale } = useWords()
  const { speech, setSpeech, device, setDevice, display } = useSettings()
  return (
    <LanguagePicker
      display={locale.id}
      speech={speech}
      onDisplay={onDisplay ?? display}
      onSpeech={setSpeech}
      device={device}
      onDevice={setDevice}
      counter={Boolean(onDisplay)}
      voiceConfigured={voiceConfigured}
      disabled={disabled}
    />
  )
}

import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { LanguagePicker } from './LanguagePicker'
import { locales, type Locale } from './languages'
import { useWords } from './ui'

const Settings = createContext<{
  speech: string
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
    } catch {}
  }, [language, speech])
  return (
    <Settings.Provider value={{ speech, setSpeech, display: (id) => switchLanguage(locales[id]) }}>
      {children}
    </Settings.Provider>
  )
}
export function Preferences({
  disabled,
  onDisplay,
}: {
  disabled?: boolean
  onDisplay?: (id: string) => void
}) {
  const { locale } = useWords()
  const { speech, setSpeech, display } = useSettings()
  return (
    <LanguagePicker
      display={locale.id}
      speech={speech}
      onDisplay={onDisplay ?? display}
      onSpeech={setSpeech}
      counter={Boolean(onDisplay)}
      disabled={disabled}
    />
  )
}

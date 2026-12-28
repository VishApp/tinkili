import { useId, useRef, useState, type KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { shopText } from './shopText'
import { Icon } from './Art'
import { spokenLanguages } from './api'
import { deviceTrial, SpeechEngine } from './SpeechEngine'
import { locales, localeOptions } from './languages'
import './language-picker.css'

type Props = {
  display: string
  speech: string
  onDisplay: (id: string) => void
  onSpeech: (id: string) => void
  device: boolean
  onDevice: (enabled: boolean) => void
  disabled?: boolean
  counter?: boolean
  voiceConfigured?: boolean
}
type Mode = 'Display' | 'Speech'
const recentKey = 'tinkili-recent-languages'
const automatic = { id: 'auto', native: 'Automatic', en: 'Automatic' }
const normalize = (text: string) => text.normalize('NFC').toLocaleLowerCase().trim()

function recentLanguages(): string[] {
  try {
    const data = JSON.parse(localStorage.getItem(recentKey) || '[]')
    if (Array.isArray(data))
      return data.filter((id) => typeof id === 'string' && Object.hasOwn(locales, id)).slice(0, 3)
  } catch {}
  return []
}

export function replyCode(display: string, speech: string) {
  const id = speech === 'auto' ? display : speech
  return id === 'or' ? 'od' : id
}

export function LanguagePicker({
  display, speech, onDisplay, onSpeech, device, onDevice, disabled, counter, voiceConfigured,
}: Props) {
  const popup = useRef<HTMLDialogElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const firstTab = useRef<HTMLButtonElement>(null)
  const search = useRef<HTMLInputElement>(null)
  const results = useRef<HTMLDivElement>(null)
  const uid = useId()
  const [mode, setMode] = useState<Mode>('Display')
  const [query, filter] = useState('')
  const [recent, setRecent] = useState(recentLanguages)
  const visual = locales[display] || locales.en
  const t = shopText(visual.id)
  const spoken = locales[speech] || automatic
  const selected = mode === 'Display' ? visual : spoken
  const language = (speech === 'auto' ? visual : spoken).native
  const available = spokenLanguages.has(replyCode(display, speech))
  const reply = visual.id === 'ml'
    ? available ? 'അടുത്ത മറുപടി · കേൾക്കുക അമർത്തിയാൽ അപർണ വായിക്കും · ' + language : 'ഈ ഭാഷയിൽ മറുപടി എഴുത്തിൽ മാത്രം.'
    : visual.id === 'hi'
      ? available ? 'अगला जवाब · अपर्णा की आवाज़ के लिए सुनें दबाएँ · ' + language : 'इस भाषा में जवाब सिर्फ़ लिखकर मिलेगा।'
      : available ? 'Next reply · Tap Listen to hear Aparna in ' + language : 'Replies are text only in this language.'
  const term = normalize(query)
  const preferred = [...new Set([selected.id, ...recent])].filter((id) => id !== 'auto')
  const leading: (typeof automatic)[] = preferred.map((id) => locales[id])
  if (mode === 'Speech') leading.unshift(automatic)
  const all = localeOptions.filter((locale) => !preferred.includes(locale.id))
  const choices = [...leading, ...all].filter(({ native, en, id }) =>
    [native, en, id].some((value) => normalize(value).includes(term)),
  )
  function reset(next: Mode) {
    setMode(next)
    filter('')
    results.current?.scrollTo(0, 0)
  }
  function open() {
    reset('Display')
    setRecent(recentLanguages())
    popup.current?.showModal()
    firstTab.current?.focus({ preventScroll: true })
  }
  function choose(id: string) {
    if (id !== 'auto') {
      const history = [id, ...recent.filter((old) => old !== id)].slice(0, 3)
      setRecent(history)
      try {
        localStorage.setItem(recentKey, JSON.stringify(history))
      } catch {}
    }
    if (mode === 'Display') onDisplay(id)
    else onSpeech(id)
    reset(mode)
  }
  function keyboard(e: KeyboardEvent<HTMLDialogElement>) {
    e.stopPropagation()
    if (e.key === 'Escape') {
      e.preventDefault()
      popup.current?.close()
      return
    }
    if (e.nativeEvent.isComposing) return
    const options = Array.from(results.current?.querySelectorAll<HTMLButtonElement>('button') || [])
    const focused = options.indexOf(e.target as HTMLButtonElement)
    if (e.target === search.current && e.key === 'Enter' && choices.length === 1) {
      e.preventDefault()
      choose(choices[0].id)
      return
    }
    if (!options.length || (focused < 0 && e.target !== search.current)) return
    let index: number
    if (e.key === 'ArrowDown') index = (focused + 1) % options.length
    else if (e.key === 'ArrowUp') index = focused < 1 ? options.length - 1 : focused - 1
    else if (focused >= 0 && e.key === 'Home') index = 0
    else if (focused >= 0 && e.key === 'End') index = options.length - 1
    else return
    e.preventDefault()
    options[index].focus()
  }

  return (
    <>
      <button
        type="button"
        ref={trigger}
        className="tk-language-trigger"
        disabled={disabled}
        dir="ltr"
        aria-label={t('Language settings')}
        aria-haspopup="dialog"
        aria-controls={uid}
        title={t('Display language') + ': ' + visual.en + ' · ' + t('Speech language') + ': ' + spoken.en}
        onClick={open}
      >
        <Icon name="globe" size={18} />
        <bdi lang={visual.id}>{visual.native}</bdi>
        <Icon name="down" size={15} />
      </button>
      {createPortal(
        <dialog
          className="tk-language-modal"
          ref={popup}
          id={uid}
          lang="en"
          dir="ltr"
          aria-labelledby={uid + '-heading'}
          onKeyDown={keyboard}
          onClose={() => {
            setMode('Display')
            trigger.current?.focus({ preventScroll: true })
          }}
          onClick={(e) => {
            e.stopPropagation()
            if (e.target === e.currentTarget) e.currentTarget.close()
          }}
        >
          <section className="tk-language-shell">
            <header>
              <div className="tk-language-title">
                <span>
                  <Icon name="globe" size={22} />
                </span>
                <h2 id={uid + '-heading'}>{t('Language settings')}</h2>
                <button
                  type="button"
                  aria-label={t('Close language settings')}
                  onClick={() => popup.current?.close()}
                >
                  <Icon name="x" size={20} />
                </button>
              </div>
              <div className="tk-language-modes">
                {(['Display', 'Speech'] as const).map((tab) => {
                  const locale = tab === 'Display' ? visual : spoken
                  return (
                    <button
                      key={tab}
                      type="button"
                      ref={tab === 'Display' ? firstTab : undefined}
                      aria-label={t(tab + ' language')}
                      aria-pressed={mode === tab}
                      onClick={() => reset(tab)}
                    >
                      <span>{t(tab + ' language')}</span>
                      <bdi lang={locale.id === 'auto' ? 'en' : locale.id}>
                        {locale.id === 'auto' ? t('Automatic') : locale.native}
                      </bdi>
                    </button>
                  )
                })}
              </div>
              {counter && (
                <div className="reply-settings">
                  <small aria-live="polite" dir="auto">
                    {available && voiceConfigured === false
                      ? t('Voice is off for this counter. Listen shows supported languages.')
                      : reply}
                  </small>
                </div>
              )}
              {deviceTrial && mode === 'Speech' && (
                <SpeechEngine key={speech} speech={speech} device={device} onDevice={onDevice} />
              )}
              <div className="tk-language-search">
                <svg
                  width="19"
                  height="19"
                  viewBox="0 0 24 24"
                  aria-hidden="true"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.9"
                  strokeLinecap="round"
                >
                  <circle cx="10.5" cy="10.5" r="7.4" />
                  <path d="m16 16 5 5" />
                </svg>
                <input
                  type="search"
                  ref={search}
                  aria-label={t('Search languages')}
                  placeholder={t('Search languages')}
                  autoComplete="off"
                  spellCheck="false"
                  dir="auto"
                  value={query}
                  onChange={(event) => {
                    filter(event.target.value)
                    results.current?.scrollTo(0, 0)
                  }}
                />
                {query && (
                  <button
                    type="button"
                    aria-label={t('Clear search')}
                    onClick={() => {
                      filter('')
                      search.current?.focus()
                    }}
                  >
                    <Icon name="x" size={17} />
                  </button>
                )}
              </div>
            </header>
            <div
              className="tk-language-options"
              role="group"
              aria-label={t(mode + ' language choices')}
              ref={results}
            >
              {!choices.length && (
                <p className="tk-no-languages" role="status">
                  {t('No languages found')}
                </p>
              )}
              {choices.map(({ id, native, en }, index) => {
                const checked = selected.id === id
                const canListen = spokenLanguages.has(replyCode(display, id))
                const label = term
                  ? index === 0
                    ? 'Search results'
                    : ''
                  : index === 0
                    ? 'Selected & recent'
                    : index === leading.length
                      ? 'More languages'
                      : ''
                return (
                  <div key={id}>
                    {label && <h3>{t(label)}</h3>}
                    <button
                      type="button"
                      className="tk-language-choice"
                      aria-pressed={checked}
                      aria-label={t(mode + ' language') + ': ' + en}
                      aria-description={counter && mode === 'Speech'
                        ? t(canListen ? 'Listen' : 'Text only') : undefined}
                      onClick={() => choose(id)}
                    >
                      <bdi lang={id === 'auto' ? 'en' : id}>
                        {id === 'auto' ? t('Automatic') : native}
                      </bdi>
                      {id === 'auto' ? (
                        <small>{t('Detect as I speak')}</small>
                      ) : (
                        en !== native && <small>{en}</small>
                      )}
                      {counter && mode === 'Speech' && (
                        <small className="reply-format" data-reply={canListen ? 'audio' : 'text'}>
                          {canListen ? <><Icon name="audio" size={15} /> {t('Listen')}</> : t('Text only')}
                        </small>
                      )}
                      {checked && (
                        <span>
                          <Icon name="tick" size={15} weight={2.6} />
                        </span>
                      )}
                    </button>
                  </div>
                )
              })}
            </div>
            <footer>
              <button type="button" aria-label={t('Done')} onClick={() => popup.current?.close()}>
                {t('Done')}
              </button>
            </footer>
          </section>
        </dialog>,
        document.body,
      )}
    </>
  )
}

import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Bird, Icon, silk } from '../shared/Art'
import { Preferences, useSettings } from '../shared/Preferences'
import { StoreChoice } from '../shared/StoreChoice'
import { listen, type SpeechInput } from '../shared/deviceSpeech'
import { setMicActive } from './Spoken'
import { useCounter, useWords, type Screen } from '../shared/ui'
import type { SwitchView } from '../Storefront'
import type { Draft } from '../shared/model'

const copy: Record<string, { opening: string; sending: string; pause: string }> = {
  en: { opening: 'Opening mic…', sending: 'Transcribing…', pause: 'Pause to send' },
  ml: { opening: 'മൈക്ക് തുറക്കുന്നു…', sending: 'എഴുതുന്നു…', pause: 'നിർത്തിയാൽ അയയ്ക്കും' },
  hi: { opening: 'माइक खुल रहा है…', sending: 'लिख रही हूँ…', pause: 'रुकें तो भेजें' },
}

type Props = {
  forget: () => void
  go: SwitchView
  home: boolean
  blocked: boolean
  page: Screen
  turn: number
  value: string
  recording: (active: boolean) => void
  language: (id: string) => void
  input: (value: string) => void
  submit: () => void
  voice: (data: SpeechInput, draft: Draft) => Promise<void>
  problem: (error: unknown) => void
  listening: boolean
  transcribing: boolean
}
export function Voice({
  forget,
  go,
  home,
  blocked,
  page,
  turn,
  value,
  recording,
  language,
  input,
  submit,
  voice,
  problem,
  listening,
  transcribing,
}: Props) {
  const { open, shop, draft, busy } = useCounter(),
    { t, locale } = useWords()
  const [phase, setPhase] = useState<'ready' | 'opening' | 'on'>('ready')
  const [elapsed, count] = useState(0)
  const [typing, type] = useState(false)
  const field = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (typing) field.current?.focus()
  }, [typing])
  useEffect(() => {
    type(false)
  }, [draft.id, page])
  const { speech, device } = useSettings()
  const words = copy[locale.id] ?? {
    opening: t('Loading…'),
    sending: t('Sending…'),
    pause: t('Pause') + ' → ' + t('Sending…'),
  }
  const stop = useRef<ReturnType<typeof listen> | undefined>(undefined)

  function cancel() {
    stop.current?.()
    stop.current = undefined
    setMicActive(false)
    recording(false)
    setPhase('ready')
  }
  useLayoutEffect(cancel, [draft.id, shop.shopId, locale.id, speech, device, blocked, page, turn])
  useEffect(() => {
    if (phase !== 'on') return
    const start = Date.now()
    const timer = setInterval(() => count(Math.floor((Date.now() - start) / 1000)), 250)
    return () => clearInterval(timer)
  }, [phase])
  useEffect(() => {
    const leave = () => {
      forget()
      cancel()
    }
    const hide = () => {
      if (document.hidden) leave()
    }
    const focus = (event: FocusEvent) => {
      if (event.target instanceof Element && event.target.matches('input, select, textarea'))
        cancel()
    }
    document.addEventListener('visibilitychange', hide)
    window.addEventListener('pagehide', leave)
    window.addEventListener('offline', cancel)
    document.addEventListener('focusin', focus)
    return () => {
      cancel()
      document.removeEventListener('visibilitychange', hide)
      window.removeEventListener('pagehide', leave)
      window.removeEventListener('offline', cancel)
      document.removeEventListener('focusin', focus)
    }
  }, [])

  function begin() {
    if (document.hidden || blocked || busy || listening) return
    if (!device && !shop.voice) {
      type(true)
      problem(new Error('Voice isn’t configured. Type your command below.'))
      return
    }
    type(false)
    setMicActive(true)
    recording(true)
    setPhase('opening')
    count(0)
    stop.current = listen(
      device,
      speech,
      () => setPhase('on'),
      (data) => {
        cancel()
        void voice(data, draft)
      },
      (error) => {
        cancel()
        problem(error)
      },
    )
  }

  function tap() {
    if (phase === 'on') stop.current?.(true)
    else if (phase === 'opening') cancel()
    else begin()
  }
  const active = phase !== 'ready'
  const showType = !active && (typing || Boolean(value))
  const label =
    phase === 'on'
      ? t('Listening…')
      : phase === 'opening'
        ? words.opening
        : transcribing
          ? words.sending
          : t('Tap to speak')
  return (
    <header inert={blocked} className={'voice-pane' + (active ? ' recording' : '')}>
      <div className="brandbar">
        <div className="voice-context">
          <button
            className="brand"
            aria-label={t('Tinkili home')}
            onClick={() => go('start')}
            disabled={busy || listening || active}
          >
            <Bird />
            <span>Tinkili</span>
          </button>
          {shop.storeName && (
            <StoreChoice name={shop.storeName} disabled={busy || listening || active || blocked} />
          )}
        </div>
        <div className="controls">
          <Preferences voiceConfigured={shop.voice} onDisplay={language} disabled={active || busy || listening} />
          <button
            className="round history"
            aria-label={t('History')}
            onClick={() => open('activity')}
          >
            <Icon name="history" />
          </button>
        </div>
      </div>
      <div className={'ask' + (showType ? ' typing' : '')}>
        {home && !active && !showType && !transcribing && !busy && (
          <h1 className="voice-greeting">{t('How can I help?')}</h1>
        )}
        <div className="voice-rail">
          <button
            className={'speak ' + (active ? 'hear' : '')}
            aria-label={active ? t('Done') : label}
            onClick={tap}
            disabled={!active && (busy || listening)}
          >
            {silk}
            <span className="mic-space">
              <span className="orb">
                <Icon name={active ? 'stop' : 'mic'} size={44} weight={1.8} />
              </span>
            </span>
            <span className="speak-label" aria-live="polite">
              {label}
            </span>
          </button>
          {active && (
            <div className="record-actions">
              <button type="button" className="link" onClick={() => cancel()}>
                {t('Cancel')}
              </button>
              <span className="small recording-time">
                {phase === 'on' && words.pause}
                <span>{elapsed}s / 30s</span>
              </span>
              <button className="link" disabled={phase !== 'on'} onClick={tap}>
                {t('Done')}
              </button>
            </div>
          )}
          {!active && !(home && showType) && (
            <button
              type="button"
              className="type-toggle"
              aria-label={t('Or type here…')}
              aria-expanded={showType}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                if (typing) field.current?.blur()
                else type(true)
              }}
            >
              <Icon name="keyboard" size={22} />
              {home && !showType && <span>{t('Or type here…')}</span>}
            </button>
          )}
        </div>
        <form
          hidden={!showType}
          className="typebar"
          onSubmit={(e) => {
            e.preventDefault()
            cancel()
            e.currentTarget.querySelector('input')?.blur()
            type(false)
            submit()
          }}
        >
          <input
            ref={field}
            onBlur={() => type(false)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.stopPropagation()
                field.current?.blur()
              }
            }}
            type="text"
            dir="auto"
            name="message"
            placeholder={t('Or type here…')}
            aria-label={t('Or type here…')}
            value={value}
            onChange={(e) => {
              cancel()
              input(e.target.value)
            }}
            autoComplete="off"
            maxLength={2000}
            enterKeyHint="send"
          />
          <button type="submit" aria-label={t('Send')} disabled={!value.trim() || busy}>
            <Icon name="send" weight={2.3} />
          </button>
        </form>
      </div>
      <div className="desktop-foot" hidden={home}>
        <span className="small">
          {t('Bill')} {draft.id}
        </span>
        <button className="link" onClick={() => open('waiting')}>
          {t('Open bills')} <Icon name="go" size={15} />
        </button>
      </div>
    </header>
  )
}

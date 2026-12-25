import { useEffect, useRef, useState } from 'react'
import { Bird, Icon, silk } from './Art'
import { localeOptions } from './languages'
import { capture } from './speech'
import { useCounter, useWords, type Screen } from './ui'
import type { Draft } from './model'

type Props = {
  blocked: boolean
  page: Screen
  language: (id: string) => void
  input: (value: string) => void
  submit: () => void
  voice: (data: Blob, draft: Draft) => void
  problem: (error: unknown) => void
  listening: boolean
  transcribing: boolean
}
export function Voice({
  blocked,
  page,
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
  const stop = useRef<ReturnType<typeof capture> | undefined>(undefined)
  function cancel() {
    stop.current?.()
    stop.current = undefined
    setPhase('ready')
  }
  useEffect(() => {
    cancel()
  }, [page, draft.id, locale.id, blocked])
  useEffect(() => {
    if (phase !== 'on') return
    const start = Date.now()
    const timer = setInterval(() => count(Math.floor((Date.now() - start) / 1000)), 250)
    return () => clearInterval(timer)
  }, [phase])
  useEffect(() => {
    const hide = () => {
      if (document.hidden) cancel()
    }
    const focus = (event: FocusEvent) => {
      if (event.target instanceof HTMLInputElement || event.target instanceof HTMLSelectElement) cancel()
    }
    document.addEventListener('visibilitychange', hide)
    window.addEventListener('pagehide', cancel)
    document.addEventListener('focusin', focus)
    return () => {
      stop.current?.()
      document.removeEventListener('visibilitychange', hide)
      window.removeEventListener('pagehide', cancel)
      document.removeEventListener('focusin', focus)
    }
  }, [])
  function tap() {
    if (phase !== 'ready') {
      stop.current?.(phase === 'on')
      cancel()
      return
    }
    if (!shop.voice) {
      problem(new Error('Voice isn’t configured. Type your command below.'))
      return
    }
    setPhase('opening')
    count(0)
    stop.current = capture(
      () => setPhase('on'),
      (blob) => {
        cancel()
        voice(blob, draft)
      },
      (error) => {
        cancel()
        problem(error)
      },
    )
  }
  const active = phase !== 'ready'
  const label =
    phase === 'on'
      ? t('Listening…')
      : phase === 'opening'
        ? 'Opening mic…'
        : transcribing
          ? 'Transcribing…'
          : t('Tap to speak')
  return (
    <header inert={blocked} className={'voice-pane' + (active ? ' recording' : '')}>
      <div className="brandbar">
        <button className="brand" aria-label="Tinkili home" onClick={() => open('home')}>
          <Bird />
          <span>Tinkili{shop.demo && <small className="sample">Sample shop</small>}</span>
        </button>
        <div className="controls">
          <label className="locale" dir="ltr">
            <Icon name="globe" size={17} />
            <span dir="auto">{locale.native}</span>
            <Icon name="down" size={14} />
            <select
              name="language"
              aria-label={'Language · ' + locale.native}
              value={locale.id}
              onChange={(e) => language(e.target.value)}
            >
              {localeOptions.map((option) => (
                <option key={option.id} value={option.id} lang={option.id}>
                  {option.native}
                  {option.id === 'en' ? '' : ' · ' + option.en}
                </option>
              ))}
            </select>
          </label>
          <button className="round history" aria-label={t('History')} onClick={() => open('activity')}>
            <Icon name="history" />
          </button>
        </div>
      </div>
      <div className="ask">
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
            <button type="button" className="link" onClick={cancel}>
              {t('Cancel')}
            </button>
            <span className="small">{elapsed}s / 30s</span>
            <button className="link" disabled={phase !== 'on'} onClick={tap}>
              {t('Done')}
            </button>
          </div>
        )}
        <form
          className="typebar"
          onSubmit={(e) => {
            e.preventDefault()
            cancel()
            e.currentTarget.querySelector('input')?.blur()
            submit()
          }}
        >
          <Icon name="keyboard" />
          <input
            type="text"
            dir="auto"
            name="message"
            placeholder={t('Or type here…')}
            aria-label={t('Or type here…')}
            value={draft.text}
            onChange={(e) => {
              cancel()
              input(e.target.value)
            }}
            autoComplete="off"
            maxLength={2000}
            enterKeyHint="send"
          />
          <button type="submit" aria-label="Send" disabled={!draft.text.trim() || busy}>
            <Icon name="send" weight={2.3} />
          </button>
        </form>
      </div>
      <div className="desktop-foot">
        <span className="small">
          {shop.demo ? 'Sample shop' : 'My shop'} · {t('Bill')} {draft.id}
        </span>
        <button className="link" onClick={() => open('waiting')}>
          Open bills <Icon name="go" size={15} />
        </button>
      </div>
    </header>
  )
}

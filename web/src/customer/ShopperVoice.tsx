import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Icon } from '../shared/Art'
import { CounterError, hear, message, request as fetchData } from '../shared/api'
import type { Comparison } from './market'
import { useWords } from '../shared/ui'
import { useSettings } from '../shared/Preferences'
import { listen } from '../shared/deviceSpeech'
import { comparisonText, listRequest } from './discovery'
import type { OrderControl } from '../orders/orders'
import type { Goods, Line } from '../shared/model'
import './shopper-voice.css'

export type Search = { text: string; lang?: string; manual?: boolean }
export function ShopperVoice({
  products,
  list,
  busy = false,
  add,
  query,
  search,
  submit,
  basket,
  onComparison,
  dock,
}: {
  products: Goods[]
  dock: { left: ReactNode; right: ReactNode }
  onComparison?: (response: Comparison) => void
  list?: OrderControl['list']
  busy?: boolean
  add?: (lines: Line[], existing: Line[], wording?: string) => void
  query: Search
  search: (query: Search) => void
  submit?: (query: Search) => void
  basket?: Line[]
}) {
  const { t, locale } = useWords()
  const { speech, device } = useSettings()
  const [note, notify] = useState('')
  const [phase, set] = useState<'idle' | 'opening' | 'listening' | 'working'>('idle')
  const stop = useRef<ReturnType<typeof listen> | undefined>(undefined)
  const generation = useRef(0)
  const pendingVoice = useRef<AbortController | null>(null)
  const submitted = useRef<string | undefined>(undefined)
  const field = useRef<HTMLTextAreaElement>(null)
  const latestAdd = useRef(add)
  latestAdd.current = add
  useEffect(() => {
    if (submitted.current !== undefined && submitted.current !== query.text) cancel()
    if (!query.text && !busy) notify('')
  }, [query.text, busy])
  function cancel() {
    generation.current++
    pendingVoice.current?.abort()
    pendingVoice.current = null
    submitted.current = undefined
    stop.current?.()
    stop.current = undefined
    set('idle')
  }
  useLayoutEffect(cancel, [device, speech])
  useEffect(() => {
    const hide = () => {
      if (document.hidden) cancel()
    }
    document.addEventListener('visibilitychange', hide)
    return () => {
      document.removeEventListener('visibilitychange', hide)
      generation.current++
      pendingVoice.current?.abort()
      stop.current?.()
    }
  }, [])
  useLayoutEffect(() => {
    if (field.current) {
      field.current.style.height = 'auto'
      field.current.style.height = Math.min(120, field.current.scrollHeight) + 'px'
    }
  }, [query.text])
  async function process(input: Blob | Search, seq: number) {
    set('working')
    notify('')
    let comparison: Search | undefined
    try {
      const controller = new AbortController()
      pendingVoice.current = controller
      const { text, lang } = input instanceof Blob
        ? await hear(input, speech, controller.signal)
        : input
      if (seq !== generation.current) return
      const request = { text: text.trim(), lang: lang || locale.id + '-IN' }
      submitted.current = request.text
      search(request)
      const shopping = onComparison && comparisonText(text, products)
      if (onComparison && shopping) {
        comparison = request
        const result = await fetchData<Comparison>('stores/list', { ...request, text: shopping }, controller.signal)
        if (seq !== generation.current) return
        onComparison(result)
      } else if (list && listRequest(text, products)) {
        const data = await list(request.text, request.lang, controller.signal)
        if (seq !== generation.current) return
        latestAdd.current?.(data.items, basket ?? [], data.wording)
        search({ text: '' })
      } else submit?.(request)
    } catch (e) {
      if (seq !== generation.current) return
      if (comparison && e instanceof CounterError && (e.aiLimited || e.status === 422))
        search({ ...comparison, manual: true })
      notify(message(e))
    } finally {
      if (seq === generation.current) {
        pendingVoice.current = null
        submitted.current = undefined
        set('idle')
      }
    }
  }
  function start() {
    if (phase === 'listening') {
      stop.current?.(true)
      return
    }
    if (busy || phase !== 'idle') return
    const seq = ++generation.current
    set('opening')
    notify('')
    stop.current = listen(
      device,
      speech,
      () => set('listening'),
      (data) => {
        if (seq === generation.current) void process(data, seq)
      },
      (e) => {
        if (seq === generation.current) {
          set('idle')
          notify(message(e))
        }
      },
    )
  }
  const active = phase !== 'idle'
  const placeholder = t(list ? 'Search or type your list' : 'Find a store or item')
  function send() {
    if (query.text.trim() && !busy && !active) void process(query, ++generation.current)
  }
  return (
    <section className="shop-talk" aria-busy={active}>
      <form
        id={onComparison ? 'market-query' : undefined}
        onSubmit={(e) => {
          e.preventDefault()
          send()
        }}
      >
        <div className="talk-field">
          <Icon name="search" size={20} />
          <textarea
            rows={1}
            ref={field}
            name="groceries"
            dir="auto"
            enterKeyHint="search"
            aria-label={list ? t('Type your shopping list') : placeholder}
            value={query.text}
            maxLength={480}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                send()
              }
            }}
            onChange={(e) => {
              notify('')
              search({ text: e.target.value })
            }}
            disabled={active || busy}
            placeholder={phase === 'listening' ? t('Listening…') : placeholder}
          />
          {query.text && !active && (
            <button
              className="clear-query"
              type="button"
              aria-label={t('Clear')}
              onClick={() => {
                notify('')
                search({ text: '' })
                field.current?.focus()
              }}
            >
              <Icon name="x" size={18} />
            </button>
          )}
          {!active && query.text.trim() && (
            <button
              type="submit"
              className="send-query"
              disabled={busy}
              aria-label={t(list ? 'Add shopping list' : 'Search')}
            >
              <Icon name="arr" size={20} />
            </button>
          )}
        </div>
        <div className="talk-row">
          {!active && dock.left}
          <button
            type="button"
            className="shop-mic"
            onClick={start}
            disabled={busy || phase === 'opening' || phase === 'working'}
            aria-pressed={phase === 'listening'}
          >
            <Icon name={phase === 'listening' ? 'stop' : 'mic'} size={21} />
            {phase === 'listening' ? t('Finish') : active ? t('Checking…') : t('Tap to speak')}
          </button>
          {active ? (
            <button type="button" className="link" onClick={cancel}>
              {t('Cancel')}
            </button>
          ) : (
            dock.right
          )}
        </div>
      </form>
      {note && <p role="alert">{note}</p>}
    </section>
  )
}

export function Nearby() {
  const { t } = useWords()
  return (
    <div className="nearby" role="status">
      <div>
        <strong>{t('Nearby stores')}</strong>
        <p>{t('See ratings, opening hours and directions on Google Maps.')}</p>
      </div>
      <a
        href="https://www.google.com/maps/search/?api=1&query=top%20rated%20grocery%20stores%20near%20me"
        target="_blank"
        rel="noopener noreferrer"
      >
        {t('Open Google Maps')} ↗
      </a>
    </div>
  )
}

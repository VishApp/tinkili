import { useState, useEffect, useLayoutEffect, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/noto-sans-meetei-mayek/meetei-mayek-400.css'
import '@fontsource/noto-sans-ol-chiki/ol-chiki-400.css'
import './design.css'
import './counter.css'
import { locales } from './languages'
import {
  account,
  openShop,
  propose,
  hear,
  confirmPlan,
  message,
  refresh,
  CounterError,
  inCloud,
} from './api'
import { Bird, Icon, type SymbolName } from './Art'
import {
  active,
  fresh,
  next,
  update,
  visible,
  type Draft,
  type Drawer,
  type Shop,
  type Sale,
  type Action,
  type Plan,
  type Tab,
} from './model'
import { type Route, type Screen, CounterContext, Language, useWords } from './ui'
import { Voice } from './Voice'
import { Bill, Waiting } from './Bills'
import { Home, Inventory } from './Inventory'
import { Credit, Reports, History } from './Records'

const tabs: [Tab, SymbolName, string][] = [
  ['bill', 'receipt', 'Bill'],
  ['stock', 'box', 'Stock'],
  ['credit', 'book', 'Credit'],
  ['today', 'chart', 'Today'],
]
function section(page: Screen): Tab | undefined {
  switch (page) {
    case 'home':
    case 'activity':
      return
    case 'bill':
    case 'add':
    case 'waiting':
    case 'discard':
      return 'bill'
    case 'credit':
    case 'creditRequest':
    case 'pay':
    case 'suppliers':
    case 'promise':
      return 'credit'
    case 'today':
    case 'request':
    case 'requests':
    case 'insights':
      return 'today'
    default:
      return 'stock'
  }
}
function panel(route: Route) {
  if (route.page === 'waiting') return <Waiting />
  if (route.page === 'activity') return <History />
  switch (section(route.page)) {
    case 'bill':
      return <Bill adding={route.page === 'add'} />
    case 'stock':
      return <Inventory route={route} />
    case 'credit':
      return <Credit route={route} />
    case 'today':
      return <Reports route={route} />
    default:
      return <Home />
  }
}
function restore(key: string): Drawer {
  try {
    const stored = sessionStorage.getItem(key)
    if (stored) return JSON.parse(stored)
  } catch {}
  return fresh()
}
function unfinished(key: string): Plan | null {
  try {
    return JSON.parse(sessionStorage.getItem(key) || 'null')
  } catch {
    return null
  }
}
function readLanguage() {
  try {
    return locales[localStorage.getItem('tinkili-language') || 'en'] || locales.en
  } catch {
    return locales.en
  }
}
function Counter({
  initial,
  switchLanguage,
}: {
  initial: Shop
  switchLanguage: (language: typeof locales.en) => void
}) {
  const [shop, setShop] = useState(initial)
  const key = 'tinkili-bills-1-' + shop.shopId
  const receiptKey = key + '-confirming'
  const [drawer, setDrawer] = useState(() => restore(key))
  const [route, navigate] = useState<Route>({ page: 'home' })
  const [result, display] = useState<(Plan & { text?: string; saved?: boolean }) | null>(() =>
    unfinished(receiptKey),
  )
  const [retry, hold] = useState(Boolean(result?.token))
  const [updateReady, ready] = useState(false)
  const [notice, warn] = useState('')
  const [lost, savingError] = useState(false)
  const [hidden, hide] = useState(!initial.demo)
  const [busy, pending] = useState(false)
  const lock = useRef(false)
  const [transcribing, voiceBill] = useState<number>()
  const [online, connect] = useState(navigator.onLine)
  const { t, english, locale } = useWords()
  const body = useRef<HTMLElement>(null)
  const current = useRef(drawer)
  const draft = active(drawer)
  const waiting = drawer.drafts.filter(
    (bill) => bill.id !== draft.id && (visible(bill) || bill.id === transcribing),
  )
  const count = waiting.length + Number(visible(draft))
  const language = locale
  const page = route.page
  const at = useRef(0)
  const latestRevision = useRef(shop.revision)
  latestRevision.current = shop.revision
  function save(value: Drawer) {
    current.current = value
    setDrawer(value)
    try {
      sessionStorage.setItem(key, JSON.stringify(value))
      savingError(false)
    } catch {
      savingError(true)
    }
  }
  function open(page: Screen, id?: string, period?: Route['period']) {
    at.current++
    navigate({ page, id, period })
    display(null)
    warn('')
  }
  function problem(error: unknown) {
    warn(message(error))
  }
  function mutate(change: Partial<Draft>, base: Draft = active(current.current)) {
    save(update(current.current, { ...base, ...change, version: base.version + 1 }))
  }
  function edit(sale: Sale) {
    mutate({ sale })
    display(null)
    warn('')
  }
  function nextCustomer(remove = false) {
    if (remove || visible(active(current.current)) || transcribing === draft.id)
      save(next(current.current, remove))
    open('bill')
  }
  function choose(id?: number) {
    if (id !== undefined)
      save({
        ...current.current,
        active: id,
        drafts: current.current.drafts.filter(
          (d) => d.id !== draft.id || visible(d) || d.id === transcribing || d.id === id,
        ),
      })
    open('bill')
  }
  function enqueue(origin: Draft, text: string) {
    const old = current.current.drafts.find((d) => d.id === origin.id)
    if (!old) return
    mutate({ pendingText: text }, old)
    warn('Bill ' + old.id + ' has a new transcript. Review it before adding items.')
  }
  async function failure(error: unknown) {
    if (error instanceof CounterError && error.status === 409) {
      display(null)
      try {
        setShop(await refresh())
      } catch (e) {
        problem(e)
        return
      }
    }
    problem(error)
  }
  async function review(
    input: string | Action,
    origin: Draft = active(current.current),
    spoken = false,
  ) {
    if (lock.current) return
    lock.current = true
    const visit = at.current
    const selected = typeof input === 'string' && origin.sale.items.length ? origin.sale : undefined
    pending(true)
    warn('')
    display(null)
    try {
      const plan = await propose(input, locale.id, latestRevision.current, selected)
      const old = current.current.drafts.find((d) => d.id === origin.id)
      if (!old) return
      if (old.version !== origin.version || visit !== at.current || old.id !== current.current.active) {
        if (spoken && typeof input === 'string') enqueue(origin, input)
        return
      }
      if (plan.kind === 'clarify') {
        if (spoken && typeof input === 'string') mutate({ text: input })
        warn(plan.lines.join(' ') || plan.title)
        return
      }
      const sale = plan.action?.type === 'sale' ? { ...plan.action } : undefined
      if (sale?.customer)
        sale.customer =
          shop.accounts.find((a) => a.kind === 'customer' && a.id === sale.customer)?.name ??
          sale.customer
      if (sale || typeof input === 'string')
        mutate({ ...(sale && { sale }), ...(typeof input === 'string' && !spoken && { text: '' }) })
      if (sale) navigate({ page: 'bill' })
      display({ ...plan, text: typeof input === 'string' ? input : undefined })
    } catch (error) {
      if (spoken && typeof input === 'string') enqueue(origin, input)
      await failure(error)
    } finally {
      pending(false)
      lock.current = false
    }
  }
  async function record(data: Blob, origin: Draft) {
    voiceBill(origin.id)
    warn('')
    const visit = at.current
    try {
      const text = await hear(data, locale.id)
      if (
        current.current.active !== origin.id ||
        active(current.current).version !== origin.version ||
        lock.current ||
        visit !== at.current
      )
        enqueue(origin, text)
      else await review(text, origin, true)
    } catch (error) {
      problem(error)
    } finally {
      voiceBill(undefined)
    }
  }
  async function confirm() {
    if (!result?.token || lock.current) return
    lock.current = true
    pending(true)
    warn('')
    hold(true)
    try {
      sessionStorage.setItem(receiptKey, JSON.stringify(result))
    } catch {
      savingError(true)
    }
    function resolved() {
      hold(false)
      try {
        sessionStorage.removeItem(receiptKey)
      } catch {
        savingError(true)
      }
    }
    try {
      const changed = await confirmPlan(result.token)
      setShop(changed)
      const type = result.action?.type
      if (type === 'sale') save(next(current.current, true))
      if (type === 'reset') save(fresh())
      resolved()
      navigate({ page: 'home' })
      display({ ...result, token: undefined, kind: 'answer', saved: true })
    } catch (error) {
      if (error instanceof CounterError && error.status >= 400 && error.status < 500) resolved()
      await failure(error)
    } finally {
      pending(false)
      lock.current = false
    }
  }
  useLayoutEffect(() => {
    body.current?.scrollTo(0, 0)
  }, [route, result, notice])
  useEffect(() => {
    const network = () => connect(navigator.onLine)
    const service = navigator.serviceWorker
    let worker = service?.controller
    const changed = () => {
      if (worker) ready(true)
      worker = service?.controller
    }
    service?.addEventListener('controllerchange', changed)
    window.addEventListener('online', network)
    window.addEventListener('offline', network)
    return () => {
      service?.removeEventListener('controllerchange', changed)
      window.removeEventListener('online', network)
      window.removeEventListener('offline', network)
    }
  }, [])
  useEffect(() => {
    document.documentElement.lang = language.id + '-IN'
    document.documentElement.dir = language.rtl ? 'rtl' : 'ltr'
    try {
      localStorage.setItem('tinkili-language', language.id)
    } catch {}
  }, [language])
  const ctx = {
    shop,
    draft,
    open,
    review,
    edit,
    waiting,
    choose,
    nextCustomer,
    hide: hidden,
    privacy: () => hide(!hidden),
    busy,
    account: (login: boolean) => account(login).catch(problem),
  }
  const isHome = !result && page === 'home'
  const isReview = result?.kind === 'review'
  const undoable = result?.saved && shop.canUndo
  const jump = result?.tab
  return (
    <CounterContext.Provider value={ctx}>
      <div
        className={'counter ' + (isHome ? 'welcome' : 'compact')}
        dir={locale.rtl ? 'rtl' : 'ltr'}
        lang={locale.id}
        onKeyDown={(e) => {
          if (!busy && !retry && e.key === 'Escape') {
            if (result) display(null)
            else open('home')
          }
        }}
      >
        <Voice
          blocked={retry}
          page={page}
          language={(id) => {
            switchLanguage(locales[id])
            at.current++
          }}
          input={(text) => {
            mutate({ text })
            if (isReview) display(null)
            warn('')
          }}
          submit={() => {
            if (draft.text.trim()) void review(draft.text.trim())
          }}
          voice={record}
          listening={transcribing !== undefined}
          transcribing={transcribing === draft.id}
          problem={problem}
        />
        <main ref={body} className={'work' + (result ? ' response' : '')} aria-label="Shop counter">
          {updateReady && !retry && (
            <button className="link" onClick={() => location.reload()}>
              Update ready · Reload Tinkili
            </button>
          )}
          {retry && !busy && (
            <p className="noterow warn">
              Save status unknown. Retry this confirmation to check or finish it once.
            </p>
          )}
          {!online && (
            <p className="noterow warn">Offline · keep editing here and retry when connected.</p>
          )}
          {lost && <p className="error">This browser couldn’t save drafts. Keep this tab open.</p>}
          {notice && (
            <div role="alert" className="alert">
              <p className="grow">{notice}</p>
              <button className="round" aria-label="Dismiss" onClick={() => warn('')}>
                <Icon name="x" size={18} />
              </button>
            </div>
          )}
          {busy && (
            <div className="loading" role="status">
              Working…
            </div>
          )}
          {draft.pendingText && !retry && (
            <div className="noterow">
              <p>
                Bill {draft.id} · “{draft.pendingText}”
              </p>
              <div className="row">
                <button className="link" onClick={() => mutate({ pendingText: undefined })}>
                  {t('Cancel')}
                </button>
                <button
                  className="link"
                  onClick={() => mutate({ text: draft.pendingText || '', pendingText: undefined })}
                >
                  Use transcript
                </button>
              </div>
            </div>
          )}
          <div className="stack content" hidden={Boolean(result)} key={page + '-' + (route.id ?? '')}>
            {page === 'discard' ? (
              <>
                <h2>Discard bill {draft.id}?</h2>
                <p className="small">This removes this draft from the phone.</p>
                <div className="actionrow">
                  <button className="alt" onClick={() => open('bill')}>
                    {t('Cancel')}
                  </button>
                  <button className="action" onClick={() => nextCustomer(true)}>
                    Discard bill
                  </button>
                </div>
              </>
            ) : (
              panel(route)
            )}
          </div>
          {result && (
            <div className="stack content" aria-live="polite">
              <div className="row">
                <span className={'label ' + (result.saved ? 'positive' : '')}>
                  <Icon name={result.saved ? 'tick' : isReview ? 'receipt' : 'magic'} size={18} />
                  {result.saved
                    ? t('Saved')
                    : isReview
                      ? english
                        ? 'Check before saving'
                        : t('Save')
                      : 'Tinkili'}
                  {result.action?.type === 'sale' && !result.saved && ' · ' + t('Bill') + ' ' + draft.id}
                </span>
                {!result.saved && !retry && (
                  <button
                    className="link"
                    disabled={busy}
                    onClick={() => {
                      display(null)
                      warn('')
                    }}
                  >
                    {isReview ? t('Cancel') : t('Back')}
                  </button>
                )}
                {undoable && (
                  <button className="link" disabled={busy} onClick={() => review({ type: 'undo' })}>
                    <Icon name="undo" size={17} />
                    {t('Undo')}
                  </button>
                )}
              </div>
              {result.text && !result.saved && (
                <p className="small" dir="auto">
                  “{result.text}”
                </p>
              )}
              <h1 dir="auto">{result.title}</h1>
              <div>
                {result.lines.map((line, index) => (
                  <p key={index} dir="auto" className="review-line">
                    {line}
                  </p>
                ))}
              </div>
              {result.original && (
                <details className="activity">
                  <summary>English</summary>
                  <p className="original" dir="ltr">
                    {result.original}
                  </p>
                </details>
              )}
            </div>
          )}
        </main>
        {result && (
          <div className="actionrow decision">
            {isReview ? (
              <>
                {!retry && (
                  <button
                    className="alt"
                    disabled={busy}
                    onClick={() => {
                      display(null)
                      if (result.text && result.action?.type !== 'sale') mutate({ text: result.text })
                    }}
                  >
                    {t('Edit')}
                  </button>
                )}
                <button className="action" disabled={busy} onClick={confirm}>
                  <Icon name="tick" size={18} />
                  {retry ? (busy ? 'Saving…' : 'Retry save') : english ? 'Confirm' : t('Save')}
                </button>
              </>
            ) : (
              <>
                <button
                  className="action"
                  onClick={() => open(result.saved && result.action?.type === 'sale' ? 'bill' : page)}
                >
                  {result.saved && result.action?.type === 'sale' ? t('Next customer') : t('Done')}
                </button>
                {jump ? (
                  <button className="alt" onClick={() => open(jump, undefined, result.period)}>
                    {t(tabs.find(([id]) => id === jump)![2])}
                  </button>
                ) : (
                  result.saved && (
                    <button className="alt" onClick={() => open('activity')}>
                      {t('History')}
                    </button>
                  )
                )}
              </>
            )}
          </div>
        )}
        <nav inert={retry} className="nav" aria-label="Shop">
          {tabs.map(([id, icon, text]) => (
            <button
              key={id}
              aria-current={section(page) === id ? 'page' : undefined}
              onClick={() => open(id)}
            >
              <span className="navmark">
                <Icon name={icon} size={23} />
                {id === 'bill' && count > 0 && <b>{count}</b>}
              </span>
              {t(text)}
            </button>
          ))}
        </nav>
      </div>
    </CounterContext.Provider>
  )
}

function App() {
  const [language, switchLanguage] = useState(readLanguage)
  const [shop, set] = useState<Shop>()
  const [error, failed] = useState('')
  useEffect(() => {
    openShop()
      .then(set)
      .catch((e) => failed(message(e)))
  }, [])
  if (!shop)
    return (
      <main className="startup">
        <Bird />
        <h2>Tinkili</h2>
        {error ? (
          <>
            <p className="small">{error}</p>
            <button className="action" onClick={() => location.reload()}>
              Try again
            </button>
            {inCloud() && (
              <button className="link" onClick={() => account(false)}>
                Sign out
              </button>
            )}
          </>
        ) : (
          <p className="small">Opening your shop…</p>
        )}
      </main>
    )
  return (
    <Language.Provider value={language}>
      <Counter initial={shop} switchLanguage={switchLanguage} />
    </Language.Provider>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
if (import.meta.env.PROD && 'serviceWorker' in navigator)
  void navigator.serviceWorker.register('/sw.js').catch(() => {})

import { useState, useEffect, useLayoutEffect, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/noto-sans-meetei-mayek/meetei-mayek-400.css'
import '@fontsource/noto-sans-ol-chiki/ol-chiki-400.css'
import './design.css'
import './counter.css'
import './market.css'
import { Landing, type SwitchView, type View } from './Storefront'
import { ProductPhoto } from './ProductPhoto'
import { Customer } from './Customer'
import { OrderList } from './OrderProgress'
import { useOrders } from './orders'
import { joinCustomer } from './Invite'
import { locales } from './languages'
import { LanguageSettings, useSettings } from './Preferences'
import { replyCode } from './LanguagePicker'
import {
  account,
  initIdentity,
  paired,
  leaveDemo,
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
  money,
  total,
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
import { type Route, type Screen, CounterContext, Entry, Language, useWords } from './ui'
import { Voice } from './Voice'
import { Spoken } from './Spoken'
import { ReportChart, RememberReport } from './ReportTools'
import { InventoryTable, ReportVisual } from './ReportVisual'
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
    case 'orders':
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
    case 'outreach':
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
    const saved = localStorage.getItem('tinkili-display') || 'en'
    return Object.hasOwn(locales, saved) ? locales[saved] : locales.en
  } catch {
    return locales.en
  }
}
function Counter({
  initial,
  switchLanguage,
  go,
  inbox,
}: {
  initial: Shop
  go: SwitchView
  inbox: boolean
  switchLanguage: (language: typeof locales.en) => void
}) {
  const [shop, setShop] = useState(initial)
  const key = 'tinkili-bills-1-' + shop.shopId
  const receiptKey = key + '-confirming'
  const [drawer, setDrawer] = useState(() => restore(key))
  const [route, navigate] = useState<Route>({ page: inbox && initial.demo ? 'orders' : 'home' })
  const [result, display] = useState<(Plan & { text?: string; question?: string; inputLang?: string | null; saved?: boolean; byVoice?: boolean; resume?: Plan }) | null>(() =>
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
  const { speech } = useSettings()
  const page = route.page
  const prior = useRef<{ value: Plan['context'] | Plan['insight']; until: number } | null>(null)
  function forget() {
    prior.current = null
  }
  useLayoutEffect(forget, [draft.id, shop.shopId, locale.id, speech])
  useLayoutEffect(() => {
    if (!result) return
    if (result.kind === 'clarify' && !result.context && result.tab !== 'credit') return
    const value = result.context ?? result.insight
    prior.current = value && !result.saved && !result.action && !result.token
      ? { value, until: Date.now() + 3 * 60_000 }
      : null
  }, [result])
  const visitingOrders = shop.demo && page === 'orders'
  const [watchOrders, watch] = useState(Boolean(initial.hasBuyers))
  useEffect(() => {
    if (visitingOrders || shop.hasBuyers) watch(true)
  }, [visitingOrders, shop.hasBuyers])
  const orders = useOrders(
    'merchant',
    visitingOrders || watchOrders,
    (board) => {
      if (board.revision !== latestRevision.current)
        void refresh()
          .then((updated) =>
            setShop((existing) => (updated.revision >= existing.revision ? updated : existing)),
          )
          .catch(problem)
    },
    visitingOrders || watchOrders,
    visitingOrders ? 6000 : 15000,
  )
  const incoming = orders.board?.orders.filter((o) => o.status === 'requested').length ?? 0
  useEffect(() => {
    if (shop.demo) history.replaceState(null, '', visitingOrders ? '#orders' : '#shopkeeper')
  }, [visitingOrders, shop.demo])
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
  function open(page: Screen, id?: string, period?: Route['period'], keepReport = false) {
    at.current++
    if (!keepReport) forget()
    navigate({ page, id, period })
    display(null)
    warn('')
  }
  function editGuidedProduct(product: Plan['guide']) {
    at.current++
    navigate({ page: 'new', id: product?.name, product })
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
  function voiceProblem(error: unknown) {
    if ((result?.kind === 'answer' && !result.saved) || (!result && page === 'today')) {
      warn('')
      display({ kind: 'clarify', title: t('Try again'), lines: [message(error)] })
    } else problem(error)
  }
  async function review(
    input: string | Action,
    origin: Draft = active(current.current),
    spoken = false,
    inputLang?: string | null,
    reconsider = false,
  ) {
    if (lock.current) return
    lock.current = true
    const visit = at.current
    const selected = typeof input === 'string' && origin.sale.items.length ? origin.sale : undefined
    pending(true)
    warn('')
    display(null)
    try {
      const plan = await propose(
        input, locale.id, latestRevision.current, selected, inputLang,
        prior.current && prior.current.until > Date.now() ? prior.current.value : undefined,
        reconsider,
        result?.guide ?? (
          result?.resume?.guide?.name && typeof input === 'string' && /[\p{Nd}₹]/u.test(input)
            && prior.current?.value?.kind !== 'credit' && (prior.current?.until ?? 0) > Date.now()
            ? result.resume.guide : undefined
        ),
        speech,
      )
      const old = current.current.drafts.find((d) => d.id === origin.id)
      if (!old) return
      if (
        old.version !== origin.version ||
        visit !== at.current ||
        old.id !== current.current.active
      ) {
        if (spoken && typeof input === 'string') enqueue(origin, input)
        return
      }
      if (plan.kind === 'clarify') {
        if (plan.tab === 'credit') {
          if (!spoken && typeof input === 'string') mutate({ text: '' })
          display({ ...plan, byVoice: spoken, resume: result?.kind === 'guide' ? result : result?.resume, inputLang })
          return
        }
        if (spoken && typeof input === 'string') {
          if (origin.text) enqueue(origin, input)
          else mutate({ text: input })
        }
        if (typeof input === 'string' && (spoken || result?.kind === 'answer' || page === 'today')) {
          display({ ...plan, text: input })
        } else warn(plan.lines.join(' ') || plan.title)
        return
      }
      const sale = plan.action?.type === 'sale' ? { ...plan.action } : undefined
      if (sale?.customer)
        sale.customer =
          shop.accounts.find((a) => a.kind === 'customer' && a.id === sale.customer)?.name ??
          sale.customer
      if (sale || typeof input === 'string') {
        const clear = !spoken || (result?.kind === 'clarify' && origin.text === result.text)
        mutate({ ...(sale && { sale }), ...(typeof input === 'string' && clear && { text: '' }) })
      }
      if (sale) navigate({ page: 'bill' })
      display({
        ...plan,
        byVoice: spoken,
        resume: plan.kind === 'answer' && !plan.cancelled
          ? (result?.kind === 'guide' ? result : result?.resume)
          : undefined,
        question: plan.kind === 'answer' && typeof input === 'string' ? input : undefined,
        inputLang,
        text:
          typeof input === 'string' &&
          (!spoken || !inputLang || inputLang.split('-')[0] === locale.id)
            ? input
            : undefined,
      })
    } catch (error) {
      if (spoken && typeof input === 'string') {
        const bill = active(current.current)
        if (
          error instanceof CounterError &&
          error.aiLimited &&
          visit === at.current &&
          bill.id === origin.id &&
          bill.version === origin.version &&
          !bill.text
        )
          mutate({ text: input })
        else enqueue(origin, input)
      }
      await failure(error)
      if (typeof input === 'string' && visit === at.current &&
          (result?.kind === 'answer' || page === 'today')) {
        warn('')
        display({ kind: 'clarify', text: input, title: t('Try again'), lines: [message(error)] })
      }
    } finally {
      pending(false)
      lock.current = false
    }
  }
  async function record(data: Blob, origin: Draft) {
    voiceBill(origin.id)
    if (result?.kind === 'answer' && !result.saved) display(null)
    warn('')
    const visit = at.current
    try {
      const { text, lang } = await hear(data, speech)
      if (
        current.current.active !== origin.id ||
        active(current.current).version !== origin.version ||
        lock.current ||
        visit !== at.current
      ) {
        enqueue(origin, text)
      } else await review(text, origin, true, lang)
    } catch (error) {
      if (visit === at.current && active(current.current).version === origin.version)
        voiceProblem(error)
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
  const singleBalance = result?.context?.kind === 'credit' && result.context.account &&
    result.kind === 'answer' && result.lines.length === 1
  const undoable = result?.saved && shop.canUndo
  const savedAction = result?.saved && result.action?.type
  const jump =
    savedAction === 'shared' || savedAction === 'request'
      ? 'requests'
      : savedAction === 'pickup'
        ? 'today'
        : result?.tab
  return (
    <CounterContext.Provider value={ctx}>
      <div
        className={'counter ' + (isHome ? 'welcome' : 'compact')}
        dir={locale.rtl ? 'rtl' : 'ltr'}
        lang={locale.id}
        onKeyDown={(e) => {
          if (!busy && !retry && e.key === 'Escape') {
            if (result) {
              forget()
              display(null)
            } else open('home')
          }
        }}
      >
        <Voice
          go={go}
          blocked={retry}
          forget={forget}
          page={page}
          language={(id) => {
            if (id !== locale.id && !retry && !result?.token) display(null)
            switchLanguage(locales[id])
            at.current++
          }}
          input={(text) => {
            mutate({ text })
            if (isReview || result?.choices) display(null)
            warn('')
          }}
          submit={() => {
            if (draft.text.trim()) void review(draft.text.trim())
          }}
          voice={record}
          listening={transcribing !== undefined}
          transcribing={transcribing === draft.id}
          problem={voiceProblem}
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
          <div
            className="stack content"
            hidden={Boolean(result) || (page === 'today' && (busy || transcribing === draft.id))}
            key={page + '-' + (route.id ?? '') + (route.product ? JSON.stringify(route.product) : '')}
          >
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
            ) : visitingOrders ? (
              <OrderList control={orders} merchant />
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
                  {result.action?.type === 'sale' &&
                    !result.saved &&
                    ' · ' + t('Bill') + ' ' + draft.id}
                </span>
                {!result.saved && !retry && (
                  <button
                    className="link"
                    disabled={busy}
                    onClick={() => {
                      forget()
                      display(null)
                      warn('')
                    }}
                  >
                    {isReview || result.kind === 'guide' ? t('Cancel') : t('Back')}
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
              {singleBalance && <span className="small" dir="auto">{result.title}</span>}
              <h1 dir="auto">{singleBalance ? result.lines[0] : result.title}</h1>
              {result.action?.type === 'product' && result.action.photo && (
                <ProductPhoto
                  name={result.action.name ?? t('Item')}
                  photo={result.action.photo}
                  hero
                />
              )}
              {!busy && !retry && !result.saved && result.speech &&
                result.speech.lang === replyCode(locale.id, speech) + '-IN' && (
                <Spoken key={result.speech.signature} speech={result.speech} />
              )}
              {result.guide && (
                <div className="guide-progress">
                  {(['name', 'price', 'qty', 'unit'] as const).map((field) => (
                    <div key={field} className={result.guide?.[field] != null ? 'filled' : field === result.field ? 'current' : ''}>
                      <small>{t({ name: 'Name', price: 'Price', qty: 'Stock', unit: 'Pack / unit' }[field])}</small>
                      <bdi>{result.guide?.[field] == null ? '—' : field === 'price'
                        ? money(result.guide.price!) : t(String(result.guide[field]))}</bdi>
                    </div>
                  ))}
                </div>
              )}
              {result.insight && <ReportVisual insight={result.insight} />}
              <div role={result.kind === 'clarify' ? 'alert' : undefined}>
                {!singleBalance && result.lines.map((line, index) => {
                  const choice = result.choices?.[index]
                  if (result.insight?.kind === 'sales' && result.period === 'day' && index === 2)
                    return null
                  if (!choice)
                    return (
                      <p key={index} dir="auto" className="review-line">
                        {line}
                      </p>
                    )
                  const method = choice.method === 'upi' ? 'UPI' : t('Cash')
                  const details: string[] = []
                  if (choice.type === 'payment') {
                    const person = shop.accounts.find(
                      (a) =>
                        a.kind === 'customer' &&
                        (a.id === choice.customer || a.name === choice.customer),
                    )
                    if (person)
                      details.push(person.name, t('Balance') + ' ' + money(person.balance))
                    details.push(method + ' ' + money(choice.amount))
                  } else {
                    for (const { item, qty } of choice.items)
                      details.push(
                        qty + ' × ' + t(shop.products.find((p) => p.id === item)?.name || item),
                      )
                    if (choice.paid != null) {
                      details.push(method + ' ' + money(choice.paid))
                      const due = total(choice, shop.products) - choice.paid
                      if (due > 0) details.push(t('Credit') + ' ' + money(due))
                    } else details.push(choice.method === 'credit' ? t('Credit') : method)
                  }
                  return (
                    <Entry
                      key={index}
                      icon={choice.type === 'sale' ? 'receipt' : 'book'}
                      title={line}
                      description={details.join(' · ')}
                      onClick={() => review(choice)}
                    />
                  )
                })}
              </div>
              {result.guide && (
                <button className="link" disabled={busy} onClick={() => editGuidedProduct(result.guide)}>
                  {t('Edit')} · {t('New item')}
                </button>
              )}
              {result.resume && (
                <button className="alt" disabled={busy} onClick={() => display(result.resume!)}>
                  {t('Back')} · {result.resume.title}
                </button>
              )}
              {result.chart && <ReportChart chart={result.chart} />}
              {result.stockRows && <InventoryTable rows={result.stockRows} />}
              {result.context && ['inventory', 'restock', 'stock'].includes(result.context.kind) && (
                <div className="report-actions">
                  {(['day', 'week', 'month'] as const).map((period) => (
                    <button
                      key={period}
                      aria-pressed={result.context?.kind !== 'stock' && period === result.period}
                      disabled={busy || (result.context?.kind !== 'stock' && period === result.period)}
                      onClick={() => review({
                        type: 'query', topic: 'inventory', period,
                        ...(result.context?.item ? { item: result.context.item } : {}),
                      })}
                    >
                      {t('Buy')} · {period === 'day' ? '2' : period === 'week' ? '7' : '30'} {t('days')}
                    </button>
                  ))}
                </div>
              )}
              {((result.insight && result.insight.kind !== 'restock') ||
                (result.context && ['profit', 'items_sold', 'top', 'slow', 'unsold', 'bills', 'average_bill', 'margin', 'units_total', 'collected'].includes(result.context.kind))) && (
                <div className="report-actions">
                  {(['day', 'week', 'month'] as const).map((period) => (
                    <button
                      key={period}
                      aria-pressed={result.period === period}
                      disabled={busy || result.period === period}
                      onClick={() => review({ day: 'Today', week: 'Last 7 days', month: 'Last 30 days' }[period])}
                    >
                      {period === 'day' ? t('Today') : (period === 'week' ? '7' : '30') + ' ' + t('days')}
                    </button>
                  ))}
                  <button disabled={busy} onClick={() => review('What should I restock for the next 30 days?')}>
                    <Icon name="box" size={16} /> {t('Plan restock')}
                  </button>
                </div>
              )}
              {result.suggestion && (
                <RememberReport key={result.suggestion} id={result.suggestion} />
              )}
              {result.question && (result.route === 'local' || result.route === 'remembered') && (
                <button className="link rethink" disabled={busy} onClick={() =>
                  review(result.question!, active(current.current), result.byVoice, result.inputLang, true)
                }>
                  {t('Try a different answer')}
                </button>
              )}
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
        {result && !result.choices && result.kind !== 'guide' && (
          <div className="actionrow decision">
            {isReview ? (
              <>
                {!retry && (
                  <button
                    className="alt"
                    disabled={busy}
                    onClick={() => {
                      if (result.guided && result.action?.type === 'product') {
                        editGuidedProduct(result.action)
                        return
                      }
                      display(null)
                      if (result.text && result.action?.type !== 'sale')
                        mutate({ text: result.text })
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
                  onClick={() =>
                    open(result.saved && result.action?.type === 'sale' ? 'bill' : page)
                  }
                >
                  {result.saved && result.action?.type === 'sale' ? t('Next customer') : t('Done')}
                </button>
                {jump ? (
                  <button className="alt" onClick={() => open(jump, undefined, result.period)}>
                    {jump === 'requests'
                      ? t('Missing items')
                      : t(tabs.find(([id]) => id === jump)![2])}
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
              onClick={() => open(id, undefined, undefined, true)}
            >
              <span className="navmark">
                <Icon name={icon} size={23} />
                {id === 'bill' && count > 0 && <b>{count}</b>}
              </span>
              {t(text)}
            </button>
          ))}
          {shop.demo && (
            <button
              className="order-tab"
              aria-label="Orders"
              title={incoming ? incoming + ' awaiting acceptance' : 'Orders'}
              aria-current={visitingOrders ? 'page' : undefined}
              onClick={() => open('orders')}
            >
              <span className="navmark">
                <Icon name="basket" size={23} />
                {incoming > 0 && (
                  <b
                    role="status"
                    aria-label={incoming === 1 ? '1 new order' : incoming + ' new orders'}
                  >
                    {incoming}
                  </b>
                )}
              </span>
              {t('Orders')}
            </button>
          )}
        </nav>
      </div>
    </CounterContext.Provider>
  )
}

function destination(): View | 'join' {
  const hash = location.hash.slice(1)
  if (hash.startsWith('join=')) return 'join'
  if (paired() || hash.startsWith('customer/')) return 'customer'
  if (hash === 'shopkeeper' || hash === 'customer' || hash === 'orders') return hash
  return 'start'
}
function App() {
  const [language, switchLanguage] = useState(readLanguage)
  return (
    <Language.Provider value={language}>
      <LanguageSettings language={language} switchLanguage={switchLanguage}>
        <Routes switchLanguage={switchLanguage} />
      </LanguageSettings>
    </Language.Provider>
  )
}
function Routes({ switchLanguage }: { switchLanguage: (language: typeof locales.en) => void }) {
  const [view, setView] = useState(destination)
  const [shop, set] = useState<Shop>()
  const [ready, setReady] = useState(false)
  const [error, failed] = useState('')
  function go(next: View) {
    const role = paired() ? 'customer' : next
    history.pushState(null, '', role === 'start' ? '/' : '/#' + role)
    setView(role)
  }
  function change() {
    setView(destination())
  }
  useEffect(() => {
    window.addEventListener('hashchange', change)
    window.addEventListener('popstate', change)
    return () => {
      window.removeEventListener('hashchange', change)
      window.removeEventListener('popstate', change)
    }
  }, [])
  useEffect(() => {
    let live = true
    set(undefined)
    setReady(false)
    failed('')
    document.title =
      view === 'customer'
        ? 'Tinkili · Shop groceries'
        : view === 'start'
          ? 'Tinkili'
          : 'Tinkili · Counter'
    if (view === 'start') return
    async function load() {
      if (view === 'join') {
        const token = location.hash.slice('#join='.length)
        history.replaceState(null, '', '/#customer')
        await initIdentity()
        if (!live) return
        await joinCustomer(token)
        if (live) setView('customer')
        return
      }
      await initIdentity()
      if (!live) return
      if (view === 'customer') setReady(true)
      else if (paired()) setView('customer')
      else {
        const next = await refresh()
        if (live) set(next)
      }
    }
    load().catch((e) => {
      if (live) failed(message(e))
    })
    return () => {
      live = false
    }
  }, [view])
  if (view === 'start') return <Landing go={go} />
  if (view === 'customer' && ready) return <Customer go={go} linked={paired()} />
  if (view !== 'join' && view !== 'customer' && shop)
    return (
      <Counter initial={shop} switchLanguage={switchLanguage} go={go} inbox={view === 'orders'} />
    )
  return (
    <main className="startup">
      <Bird />
      <h2>Tinkili</h2>
      {error ? (
        <>
          <p className="small">{error}</p>
          {view !== 'join' && (
            <button className="action" onClick={() => location.reload()}>
              Try again
            </button>
          )}
          {paired() ? (
            <button
              className="link"
              onClick={() =>
                leaveDemo()
                  .then(() => location.replace('/'))
                  .catch((e) => failed(message(e)))
              }
            >
              Leave store
            </button>
          ) : (
            <button className="link" onClick={() => go('start')}>
              Back to home
            </button>
          )}
          {inCloud() && !paired() && view !== 'join' && (
            <button className="link" onClick={() => account(false)}>
              Sign out
            </button>
          )}
        </>
      ) : (
        <p className="small">{view === 'join' ? 'Connecting to the store…' : 'Opening Tinkili…'}</p>
      )}
    </main>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
if (import.meta.env.PROD && 'serviceWorker' in navigator)
  void navigator.serviceWorker.register('/sw.js').catch(() => {})

import { useState, useEffect, useLayoutEffect, useRef } from 'react'
import { fill } from '../shared/shopText'
import { type SwitchView } from '../Storefront'
import { ProductPhoto } from '../shared/ProductPhoto'
import { OrderList } from '../orders/OrderProgress'
import { useOrders } from '../orders/orders'
import { locales, tabLabels } from '../shared/languages'
import { useSettings } from '../shared/Preferences'
import type { SpeechInput } from '../shared/deviceSpeech'
import { replyCode } from '../shared/LanguagePicker'
import {
  account,
  propose,
  hear,
  confirmPlan,
  discardPlan,
  message,
  refresh,
  CounterError,
} from '../shared/api'
import { Icon, type SymbolName } from '../shared/Art'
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
} from '../shared/model'
import { type Route, type Screen, CounterContext, Entry, useWords } from '../shared/ui'
import { TurnForm } from './TurnForm'
import { Voice } from './Voice'
import { OfflineNotes } from './Offline'
import { Spoken } from './Spoken'
import { ReportChart, RememberReport } from './ReportTools'
import { InventoryTable, ReportVisual } from './ReportVisual'
import { Bill, Waiting } from './Bills'
import { Inventory, type InventoryRoute } from './Inventory'
import { Credit, Reports, History } from './Records'
import { NavLabel } from './NavLabel'

const tabs: [Exclude<Tab, 'credit'> | 'home', SymbolName, string][] = [
  ['home', 'home', 'Home'],
  ['bill', 'receipt', 'Bill'],
  ['stock', 'box', 'Stock'],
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
function panel(route: InventoryRoute) {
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
      return null
  }
}
function afterSave(route: InventoryRoute, action?: Action): InventoryRoute {
  if (action?.type === 'reset') return { page: 'home' }
  switch (route.page) {
    case 'new':
    case 'edit':
    case 'receive':
      return { page: 'stock' }
    case 'pay':
    case 'promise':
    case 'creditRequest':
      return { page: action?.type === 'payment' && action.supplier ? 'suppliers' : 'credit' }
    case 'request':
    case 'outreach':
      return { page: 'requests' }
    default:
      return route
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
export function Counter({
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
  const [route, navigate] = useState<InventoryRoute>({ page: inbox ? 'orders' : 'home' })
  const [result, display] = useState<(Plan & { text?: string; editText?: string; question?: string; inputLang?: string | null; saved?: boolean; confirmedRevision?: number; queued?: boolean; byVoice?: boolean; resume?: Plan }) | null>(() =>
    unfinished(receiptKey),
  )
  const [retry, hold] = useState(Boolean(result?.token))
  const [updateReady, ready] = useState(false)
  const [notice, warn] = useState('')
  const [saved, showSaved] = useState<{ revision: number; title: string; detail?: string }>()
  useEffect(() => {
    if (!saved) return
    const timer = window.setTimeout(() => showSaved(undefined), 8000)
    return () => window.clearTimeout(timer)
  }, [saved])
  const [lost, savingError] = useState(false)
  const [hidden, hide] = useState(!initial.demo)
  const [busy, pending] = useState(false)
  const lock = useRef(false)
  const [recording, setRecording] = useState(false)
  const [transcribing, voiceBill] = useState<number>()
  const transcription = useRef<AbortController | null>(null)
  function leaveVoice() {
    forget()
    transcription.current?.abort()
  }
  useEffect(() => () => transcription.current?.abort(), [])
  const [online, connect] = useState(navigator.onLine)
  const { t, locale } = useWords()
  const body = useRef<HTMLElement>(null)
  const current = useRef(drawer)
  const draft = active(drawer)
  const waiting = drawer.drafts.filter(
    (bill) => bill.id !== draft.id && (visible(bill) || bill.id === transcribing),
  )
  const count = waiting.length + Number(visible(draft))
  const { speech } = useSettings()
  const page = route.page
  const memoryKey = ['tk-context', shop.shopId, draft.id, locale.id, speech].join('/')
  type Reference = NonNullable<Plan['context'] | Plan['insight']>
  const prior = useRef<{value: Reference; history: object[]; until: number} | null>(null)
  function forget() {
    prior.current = null
    try { sessionStorage.removeItem(memoryKey) } catch {}
  }
  useLayoutEffect(() => {
    prior.current = null
    try {
      const saved = JSON.parse(sessionStorage.getItem(memoryKey) || 'null')
      if (saved?.until > Date.now() && Array.isArray(saved.history)) prior.current = saved
      else forget()
    } catch { forget() }
  }, [memoryKey])
  useLayoutEffect(() => {
    if (!result) return
    const value = result.context ?? result.insight
    if (result.saved || result.action || result.token || result.cancelled) return forget()
    if (!value || !('period' in value)) {
      if (result.kind === 'clarify' && !result.unresolved) forget()
      return
    }
    const reference = Object.fromEntries(Object.entries(value).filter(([k]) =>
      ['kind','period','scope','item','metric','view','horizon','revision','account'].includes(k)))
    const previous = prior.current && prior.current.until > Date.now() ? prior.current.history : []
    const next = { value: reference as Reference, history: [...previous, reference].slice(-4), until: Date.now() + 30 * 60_000 }
    prior.current = next
    try { sessionStorage.setItem(memoryKey, JSON.stringify(next)) } catch {}
  }, [result])
  const visitingOrders = page === 'orders'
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
    history.replaceState(null, '', visitingOrders ? '#orders' : '#shopkeeper')
  }, [visitingOrders])
  const at = useRef(0)
  const latestRevision = useRef(shop.revision)
  latestRevision.current = shop.revision
  function save(value: Drawer) {
    current.current = value
    setDrawer(value)
    try {
      sessionStorage.setItem(key, JSON.stringify(value))
      savingError(false)
      return true
    } catch {
      savingError(true)
      return false
    }
  }
  function dismiss(keepReport = false) {
    showSaved(undefined)
    at.current++
    if (!keepReport) forget()
    display(null)
    warn('')
  }
  function cancelReview() {
    if (result?.resume?.receipt && result.kind !== 'guide' && !result.token) {
      at.current++
      leaveVoice()
      warn('')
      display(result.resume)
      return
    }
    const token = result?.receipt ?? result?.token
    dismiss()
    if (!token || result?.saved) return
    const visit = at.current
    void discardPlan(token).catch((error) => {
      if (visit === at.current) problem(error)
    })
  }
  function open(page: Screen, id?: string, period?: Route['period'], keepReport = false) {
    dismiss(keepReport)
    navigate({ page, id, period })
  }
  function editGuidedProduct(product: Plan['guide']) {
    dismiss()
    navigate({ page: 'new', id: product?.name, product })
  }
  function problem(error: unknown) {
    warn(message(error))
  }
  function mutate(change: Partial<Draft>, base: Draft = active(current.current)) {
    return save(update(current.current, { ...base, ...change, version: base.version + 1 }))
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
  function isCurrent(origin: Draft, visit: number) {
    const bill = active(current.current)
    return visit === at.current && origin.id === bill.id && origin.version === bill.version
  }
  function parkLateSpeech(origin: Draft, text: string, sale = false) {
    if (origin.id === current.current.active || result?.receipt || result?.guide) return
    if (!sale && (page !== 'bill' || result)) return
    const old = current.current.drafts.find((d) => d.id === origin.id)
    if (old && !old.pendingText) mutate({ pendingText: text }, old)
  }
  async function failure(error: unknown) {
    if (error instanceof CounterError && error.status === 409) {
      dismiss()
      const visit = at.current
      try {
        const updated = await refresh()
        setShop((shop) => updated.revision >= shop.revision ? updated : shop)
      } catch (e) {
        if (visit === at.current) problem(e)
        return
      }
      if (visit !== at.current) return
    }
    problem(error)
  }
  function voiceProblem(error: unknown) {
    if (result?.receipt) return problem(error)
    if ((result && !result.saved && result.kind !== 'guide') || (!result && page === 'today')) {
      warn('')
      display({ kind: 'clarify', title: t('Try again'), lines: [message(error)], receipt: result?.receipt })
    } else problem(error)
  }
  async function review(
    input: string | Action,
    origin: Draft = active(current.current),
    spoken = false,
    inputLang?: string | null,
    reconsider = false,
    answerField?: Plan['field'],
    pick?: { ticket: string; item: string },
  ) {
    if (lock.current) return
    lock.current = true
    const visit = ++at.current
    const voiceSignal = spoken ? transcription.current?.signal : undefined
    const receipt = typeof input === 'string' && !result?.saved && !reconsider
      ? result?.receipt : undefined
    const selected = typeof input === 'string' && origin.sale.items.length ? origin.sale : undefined
    pending(true)
    showSaved(undefined)
    warn('')
    display(null)
    try {
      const plan = await propose(
        input, locale.id, latestRevision.current, selected, inputLang,
        prior.current && prior.current.until > Date.now() ? prior.current.value : undefined,
        reconsider,
        receipt ? undefined : result?.guide ?? (
          result?.resume?.guide?.name && typeof input === 'string' && /[\p{Nd}₹]/u.test(input)
            && prior.current?.value?.kind !== 'credit' && (prior.current?.until ?? 0) > Date.now()
            ? result.resume.guide : undefined
        ),
        speech,
        receipt,
        voiceSignal,
        prior.current && prior.current.until > Date.now() ? prior.current.history : undefined,
        answerField,
        pick,
      )
      if (voiceSignal?.aborted) return
      if (!isCurrent(origin, visit)) {
        if (spoken && typeof input === 'string' && plan.action?.type === 'sale')
          parkLateSpeech(origin, input, true)
        return
      }
      if (plan.destination === 'orders') {
        if (origin.text === input) mutate({ text: '' })
        forget()
        navigate({ page: 'orders' })
        return
      }
      if (plan.kind === 'clarify' && typeof input !== 'string') {
        warn(plan.lines.join(' ') || plan.title)
        return
      }
      const sale = plan.action?.type === 'sale' ? { ...plan.action } : undefined
      if (sale?.customer)
        sale.customer =
          shop.accounts.find((a) => a.kind === 'customer' && a.id === sale.customer)?.name ??
          sale.customer
      const typed = typeof input === 'string' && !spoken && !reconsider &&
        (origin.text.trim() === input || result?.editText === input)
      const clear = typed && result?.editText == null && origin.text
      if (sale || clear) mutate({ ...(sale && { sale }), ...(clear && { text: '' }) })
      if (sale) navigate({ page: 'bill' })
      const reading = !plan.cancelled && (plan.kind === 'answer' || plan.kind === 'clarify')
      const delivery = result?.resume?.receipt ? result.resume : result?.receipt ? result : undefined
      display({
        ...plan,
        receipt: plan.receipt ?? (reading ? delivery?.receipt : undefined),
        editText: typed && plan.kind === 'clarify' && !plan.context && !receipt ? input : undefined,
        byVoice: spoken,
        resume: reading
          ? delivery ?? (result?.kind === 'guide' ? result : result?.resume)
          : undefined,
        question: plan.kind === 'answer' && typeof input === 'string' ? input : undefined,
        choiceText: plan.kind === 'choose' && typeof input === 'string' ? input : undefined,
        inputLang,
        text:
          typeof input === 'string' &&
          plan.tab !== 'credit' &&
          (!spoken || !inputLang || inputLang.split('-')[0] === locale.id)
            ? input
            : undefined,
      })
    } catch (error) {
      if (voiceSignal?.aborted || !isCurrent(origin, visit)) return
      if (typeof input !== 'string' || (error instanceof CounterError && error.status === 409))
        await failure(error)
      else display({
        kind: 'clarify', title: t('Try again'), lines: [message(error)], text: input,
        editText: !origin.text || result?.editText != null ? input : undefined,
        guide: result?.guide, receipt,
        resume: receipt ? result?.resume ?? result ?? undefined : undefined,
      })
    } finally {
      if (voiceSignal?.aborted && receipt && isCurrent(origin, visit)) display(result)
      pending(false)
      lock.current = false
    }
  }
  async function record(data: SpeechInput, origin: Draft) {
    const request = new AbortController()
    transcription.current = request
    voiceBill(origin.id)
    if (result?.kind === 'answer' && !result.saved && !result.receipt) display(null)
    warn('')
    const visit = at.current
    try {
      const { text, lang } = data instanceof Blob ? await hear(data, speech, request.signal) : data
      if (request.signal.aborted) return
      if (!isCurrent(origin, visit) || lock.current) parkLateSpeech(origin, text)
      else await review(text, origin, true, lang)
    } catch (error) {
      if (!request.signal.aborted && isCurrent(origin, visit)) voiceProblem(error)
    } finally {
      if (transcription.current === request) {
        transcription.current = null
        voiceBill(undefined)
      }
    }
  }
  async function confirm() {
    if (!result?.token || lock.current || recording || transcribing !== undefined) return
    if (!navigator.onLine) {
      try {
        if (retry) return
        const queued = { ...result, queued: true, confirmedRevision: latestRevision.current + 1 }
        sessionStorage.setItem(receiptKey, JSON.stringify(queued))
        display(queued)
        hold(true)
        warn('')
      } catch { savingError(true) }
      return
    }
    lock.current = true
    pending(true)
    warn('')
    hold(true)
    const confirmedRevision = retry ? result.confirmedRevision : latestRevision.current + 1
    const confirmation = { ...result, queued: false, confirmedRevision }
    display(confirmation)
    try {
      sessionStorage.setItem(receiptKey, JSON.stringify(confirmation))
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
      if (changed.revision !== confirmedRevision) {
        dismiss()
        navigate({ page: 'activity' })
        showSaved({ revision: changed.revision, title: result.title })
      } else if (type === 'sale') {
        navigate({ page: 'home' })
        display({ ...confirmation, token: undefined, receipt: undefined, kind: 'answer', saved: true })
      } else {
        dismiss()
        navigate(afterSave(route, result.action))
        const action = result.action
        const item = action?.type === 'receive' && changed.products.find(p => p.id === action.item)
        showSaved({
          revision: changed.revision,
          title: item && action?.type === 'receive' ? t(item.name) + ' +' + action.qty : result.title,
          detail: type === 'receive' ? result.lines[0] : undefined,
        })
      }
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
  const currentSection = section(page)
  const selectedTab = currentSection === 'credit' ? 'today' : currentSection ?? page
  const isReview = result?.kind === 'review'
  const editor = result?.editText ?? draft.text
  const singleBalance = result?.context?.kind === 'credit' && result.context.account &&
    result.kind === 'answer' && result.lines.length === 1
  const undoable = result?.saved && shop.canUndo && result.confirmedRevision === shop.revision
  const shortcut = result?.context?.kind.startsWith('order_')
    ? 'orders' : result?.tab === 'requests' ? 'requests' : undefined
  const decision = isReview || result?.saved || result?.resume?.receipt || shortcut
  return (
    <CounterContext.Provider value={ctx}>
      <div
        className={'counter ' + (isHome ? 'welcome' : 'compact')}
        dir={locale.rtl ? 'rtl' : 'ltr'}
        lang={locale.id}
        onKeyDown={(e) => {
          if (!busy && !retry && e.key === 'Escape') {
            if (result?.token || result?.receipt || result?.guide || result?.resume?.receipt || e.defaultPrevented) return
            if (result) cancelReview()
            else open('home')
          }
        }}
      >
        <Voice
          go={go}
          home={isHome}
          blocked={retry}
          forget={() => transcription.current?.abort()}
          page={page}
          turn={at.current}
          value={editor}
          recording={setRecording}
          language={(id) => {
            if (id !== locale.id && !retry && !result?.token && !result?.receipt) display(null)
            showSaved(undefined)
            switchLanguage(locales[id])
            at.current++
          }}
          input={(text) => {
            showSaved(undefined)
            warn('')
            if (result?.receipt) {
              at.current++
              display(isReview
                ? { kind: 'guide', title: result.title, lines: result.lines, receipt: result.receipt, editText: text, resume: result }
                : { ...result, editText: text })
              return
            }
            mutate({ text })
            if (result?.editText && result.guide) display({ ...result, editText: undefined })
            else if (isReview || result?.choices || result?.editText) display(null)
          }}
          submit={() => {
            if (editor.trim()) void review(editor.trim())
          }}
          voice={record}
          listening={transcribing !== undefined}
          transcribing={transcribing === draft.id}
          problem={voiceProblem}
        />
        <main ref={body} className={'work' + (result ? ' response' : '')} aria-label={t('Shop counter')}>
          {online && !result && !busy && !draft.text && !draft.sale.items.length && page === 'home' &&
            <OfflineNotes shop={shop.shopId} onUse={text => mutate({text})} />}
          {updateReady && !retry && (
            <button className="link" onClick={() => location.reload()}>
              {t('Update ready · Reload Tinkili')}
            </button>
          )}
          {retry && !busy && (
            <p className="noterow warn">
              {t(
                result?.queued
                  ? 'Queued in this tab. No changes yet. Retry save when connected.'
                  : 'Save status unknown. Retry this confirmation to check or finish it once.',
              )}
            </p>
          )}
          {!online && !retry && (page === 'home' && !result && !draft.text && !draft.sale.items.length
            ? <OfflineNotes shop={shop.shopId} />
            : <p className="noterow warn">{t('Offline · keep editing here and retry when connected.')}</p>)}
          {lost && <p className="error">{t('This browser couldn’t save drafts. Keep this tab open.')}</p>}
          {notice && (
            <div role="alert" className="alert">
              <p className="grow">{t(notice)}</p>
              <button className="round" aria-label={t('Dismiss')} onClick={() => warn('')}>
                <Icon name="x" size={18} />
              </button>
            </div>
          )}
          {busy && (
            <div className="loading" role="status">
              {t('Working…')}
            </div>
          )}
          {saved && saved.revision === shop.revision && !result && !busy && (
            <div className="save-notice">
              <Icon name="tick" size={19} />
              <div className="grow" role="status">
                <span>{t('Saved')}</span> · <bdi>{saved.title}</bdi>
                {saved.detail && <p dir="auto">{saved.detail}</p>}
              </div>
              {shop.canUndo && page !== 'activity' && (
                <button className="link" onClick={() => review({ type: 'undo' })}>
                  <Icon name="undo" size={17} />{t('Undo')}
                </button>
              )}
            </div>
          )}
          {page === 'bill' && draft.pendingText && !retry && !result && !busy && (
            <div className="noterow">
              <p>
                {t('Bill')} {draft.id} · “{draft.pendingText}”
              </p>
              <div className="row">
                <button className="link" onClick={() => mutate({ pendingText: undefined })}>
                  {t('Cancel')}
                </button>
                <button
                  className="link"
                  onClick={() => mutate({ text: draft.pendingText || '', pendingText: undefined })}
                >
                  {t('Use transcript')}
                </button>
              </div>
            </div>
          )}
          <div
            className="stack content"
            hidden={page === 'home' || Boolean(result) || (page === 'today' && (busy || transcribing === draft.id))}
            key={page + '-' + (route.id ?? '') + JSON.stringify(route.product ?? route.received ?? null)}
          >
            {page === 'discard' ? (
              <>
                <h2>{fill(t('Discard bill {id}?'), { id: draft.id })}</h2>
                <p className="small">{t('This removes this draft from the phone.')}</p>
                <div className="actionrow">
                  <button className="alt" onClick={() => open('bill')}>
                    {t('Cancel')}
                  </button>
                  <button className="action" onClick={() => nextCustomer(true)}>
                    {t('Discard bill')}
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
                      ? t('Check before saving')
                      : 'Tinkili'}
                  {result.action?.type === 'sale' &&
                    !result.saved &&
                    ' · ' + t('Bill') + ' ' + draft.id}
                </span>
                {!result.saved && !retry && (
                  <button
                    className="link"
                    disabled={busy}
                    onClick={cancelReview}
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
              <div className="answer-heading">
                <h1 dir="auto">{singleBalance ? result.lines[0] : result.title}</h1>
                {!busy && !retry && !result.saved && transcribing === undefined && result.speech &&
                  result.speech.lang === replyCode(locale.id, speech) + '-IN' && (
                    <Spoken key={result.speech.signature} speech={result.speech} />
                  )}
              </div>
              {result.action?.type === 'product' && result.action.photo && (
                <ProductPhoto
                  name={result.action.name ?? t('Item')}
                  photo={result.action.photo}
                  hero
                />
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
              {result.window && (
                <p className="small">
                  {result.window.start} – {result.window.end} · {t('IST')}
                  {result.window.includesToday && <> · {t('Includes today so far')}</>}
                  {result.window.recorded < result.window.days && (
                    <> · {t('Recorded days')} {result.window.recorded}/{result.window.days}</>
                  )}
                </p>
              )}
              {result.insight && <ReportVisual insight={result.insight} />}
              <div role={result.kind === 'clarify' ? 'alert' : undefined}>
                {result.form && <TurnForm key={result.receipt ?? result.field} form={result.form} busy={busy} send={value => void review(value, active(current.current), false, null, false, result.field)} />}
                {!singleBalance && !result.form && result.lines.map((line, index) => {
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
              {result.kind === 'choose' && result.ticket && result.choiceText && (
                <div className="choose-product" role="group" aria-label={t('Which product?')}>
                  {result.options?.map((option) => (
                    <Entry
                      key={option.id}
                      icon="receipt"
                      title={t(option.name)}
                      description={t(option.unit)}
                      onClick={() => review(result.choiceText!, active(current.current), false,
                        result.inputLang, false, undefined, { ticket: result.ticket!, item: option.id })}
                    />
                  ))}
                </div>
              )}
              {result.guide && (
                <button className="link" disabled={busy} onClick={() => editGuidedProduct(result.guide)}>
                  {t('Edit')} · {t('New item')}
                </button>
              )}
              {result.resume && !result.resume.receipt && (
                <button className="alt" disabled={busy} onClick={() => display(result.resume!)}>
                  {t('Back')} · {result.resume.title}
                </button>
              )}
              {result.chart && <ReportChart chart={result.chart} />}
              {result.stockRows && <InventoryTable rows={result.stockRows} explainOnly={result.context?.kind === 'restock'} />}
              {result.context && ['inventory', 'restock', 'stock'].includes(result.context.kind) && (
                <div className="report-actions">
                  {(['day', 'week', 'month'] as const).map((period) => (
                    <button
                      key={period}
                      aria-pressed={!result.context?.horizon && result.context?.kind !== 'stock' && period === result.period}
                      disabled={busy || (!result.context?.horizon && result.context?.kind !== 'stock' && period === result.period)}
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
              {result.question && !result.receipt && (result.route === 'local' || result.route === 'remembered') && (
                <button className="link rethink" disabled={busy} onClick={() =>
                  review(result.question!, active(current.current), result.byVoice, result.inputLang, true)
                }>
                  {t('Try a different answer')}
                </button>
              )}
              {result.translationFallback && <p className="noterow warn">{t('Translation unavailable · Showing English')}</p>}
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
        {result && decision && !result.choices && result.kind !== 'guide' && (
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
                      dismiss()
                      if (result.action?.type === 'receive') {
                        navigate({ page: 'receive', id: result.action.item, received: result.action })
                        return
                      }
                      if (result.text && result.action?.type !== 'sale')
                        mutate({ text: result.text })
                    }}
                  >
                    {t('Edit')}
                  </button>
                )}
                <button className="action" disabled={busy || recording || transcribing !== undefined || (retry && !online)} onClick={confirm}>
                  <Icon name="tick" size={18} />
                  {t(retry ? (busy ? 'Saving…' : 'Retry save') : 'Confirm')}
                </button>
              </>
            ) : result.resume?.receipt ? (
              <button className="action" onClick={cancelReview}>
                {t('Back')} · {result.resume.title}
              </button>
            ) : result.saved ? (
              <>
                <button className="action" onClick={() => open('bill')}>
                  {t('Next customer')}
                </button>
                <button className="alt" onClick={() => open('activity')}>
                  {t('History')}
                </button>
              </>
            ) : shortcut && (
              <button className="action" onClick={() => open(shortcut, undefined, result.period === 'week' || result.period === 'month' ? result.period : undefined)}>
                {t(shortcut === 'orders' ? 'Orders' : 'Missing items')}
              </button>
            )}
          </div>
        )}
        <nav inert={retry} className="nav" aria-label={t('Shop')}>
          {tabs.map(([id, icon, text]) => (
            <button
              key={id}
              aria-label={t(text)}
              aria-describedby={id === 'bill' && count ? 'open-bill-count' : undefined}
              aria-current={selectedTab === id ? 'page' : undefined}
              onClick={() => open(id, undefined, undefined, true)}
            >
              <span className="navmark">
                <Icon name={icon} size={23} />
                {id === 'bill' && count > 0 && <b id="open-bill-count">{count}</b>}
              </span>
              <NavLabel>{t(text)}</NavLabel>
            </button>
          ))}
          <button
            className="order-tab"
            aria-label={t('Orders')}
            title={incoming ? fill(t('{count} awaiting acceptance'), { count: incoming }) : t('Orders')}
            aria-current={visitingOrders ? 'page' : undefined}
            onClick={() => open('orders')}
          >
            <span className="navmark">
              <Icon name="basket" size={23} />
              {incoming > 0 && (
                <b
                  role="status"
                  aria-label={fill(t(incoming === 1 ? '{count} new order' : '{count} new orders'), { count: incoming })}
                >
                  {incoming}
                </b>
              )}
            </span>
            <NavLabel>{tabLabels[locale.id]?.Orders ?? t('Orders')}</NavLabel>
          </button>
        </nav>
      </div>
    </CounterContext.Provider>
  )
}

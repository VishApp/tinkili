import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { Bird, Icon } from '../shared/Art'
import { ApiHealth, ProviderDetails, type Call, type RequestRow } from './ApiHealth'
import { Rules, type RuleList } from './Rules'
import './studio.css'
import { Usage, type UsageData, type UsageView } from './Usage'

type Shop = {
  id: string
  name: string
  demo: boolean
  suspended: boolean
  version: number
  revision: number
  productCount: number
  openOrders: number
  expiresAt: string | null
  lastActivity: string | null
  audit: { at: string; actor: string; reason: string; suspended: boolean }[]
}
const outcomes = {
  answer: 'Answered',
  guide: 'Guided step',
  review: 'For review',
  choice: 'Choice offered',
  clarify: 'Clarification',
  error: 'Failed',
  limited: 'Rate limited',
  success: 'Succeeded',
}
const stages = {
  plan: 'Interpretation',
  voice: 'Transcription',
  listen: 'Speech playback',
  confirm: 'Confirmation',
  basket: 'Basket',
}
const routes = {
  model: 'Sarvam 105B',
  local: 'Matched locally',
  remembered: 'Confirmed wording',
}
type Outcome = keyof typeof outcomes
type EventRow = {
  id: string
  at: string
  shop: string
  stage: keyof typeof stages
  outcome: Outcome
  intent: string | null
  context: string | null
  source: string | null
  route?: keyof typeof routes
  language: string | null
  ms: number
  status: number
  estimatedPaise: number
  calls: number
  providers?: Call[]
  endpoint?: string
  check?: string
}
type Filter = 'all' | 'issues' | Outcome
type Scope = { shop: string; filter: Filter }
type Page = { shops: Shop[]; nextCursor: string | null }

async function api<T>(path: string, signal?: AbortSignal, body?: object): Promise<T> {
  const res = await fetch('/api/studio/' + path, {
    cache: 'no-store',
    credentials: 'same-origin',
    redirect: 'error',
    headers: { 'X-Tinkili-Studio': '1', ...(body && { 'Content-Type': 'application/json' }) },
    method: body ? 'POST' : 'GET',
    body: body && JSON.stringify(body),
    signal: AbortSignal.any([AbortSignal.timeout(30000), ...(signal ? [signal] : [])]),
  })
  const data = await res.json().catch(() => null)
  if (res.status === 401 || res.status === 403)
    throw new Error('Open Studio with an authorised administrator account.')
  if (!res.ok || !data)
    throw new Error(
      typeof data?.detail === 'string' ? data.detail : 'Studio could not load this request.',
    )
  return data
}

async function directory(signal: AbortSignal) {
  const rows: Shop[] = []
  let cursor: string | null = null
  do {
    const page: Page = await api(
      'shops' + (cursor ? '?cursor=' + encodeURIComponent(cursor) : ''),
      signal,
    )
    rows.push(...page.shops)
    cursor = page.nextCursor
  } while (cursor)
  return rows
}

const timestamp = (iso: string | null, seconds = false) =>
  iso
    ? new Date(iso).toLocaleString('en-IN', {
        timeZone: 'Asia/Kolkata',
        day: 'numeric',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
        ...(seconds && { second: '2-digit' }),
        hour12: false,
      })
    : '—'
const code = (id: string) => id.slice(-8).toUpperCase()
const ms = (n: number) => (n >= 1000 ? (n / 1000).toFixed(2) + ' s' : n + ' ms')
const title = (text: string | null) =>
  text ? text.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase()) : '—'
const issue = (e: EventRow) => ['error', 'limited', 'clarify'].includes(e.outcome)
const failure = (err: unknown) =>
  err instanceof Error ? err.message : 'Connection lost. Try again.'
const labels = {
  abuse: 'Suspected abuse',
  support: 'Support request',
  maintenance: 'Maintenance',
  resolved: 'Issue resolved',
}

function useData<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>, poll = false) {
  const [state, set] = useState<{ key: string | null; data?: T; error?: string; at?: string }>({
    key,
  })
  useEffect(() => {
    if (key === null) {
      set({ key })
      return
    }
    const controller = new AbortController()
    const signal = controller.signal
    let busy = false
    async function refresh() {
      if (signal.aborted || busy) return
      busy = true
      try {
        const data = await load(signal)
        if (!signal.aborted) set({ key, data, at: new Date().toISOString() })
      } catch (err) {
        if (!signal.aborted) set({ key, error: failure(err) })
      } finally {
        busy = false
      }
    }
    void refresh()
    const pollVisible = () => {
      if (!document.hidden && !document.querySelector('dialog[open], .reset-confirm'))
        void refresh()
    }
    const timer = poll ? window.setInterval(pollVisible, 30000) : undefined
    if (poll) document.addEventListener('visibilitychange', pollVisible)
    return () => {
      controller.abort()
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', pollVisible)
    }
  }, [key, poll])
  return state.key === key ? state : { key }
}

function Notice({ children, error = false }: { children: ReactNode; error?: boolean }) {
  return (
    <p className={'notice' + (error ? ' error' : '')} role={error ? 'alert' : 'status'}>
      {children}
    </p>
  )
}

function Status({ shop }: { shop: Shop }) {
  return (
    <span className={'pill ' + (shop.suspended ? 'limited' : 'success')}>
      {shop.suspended ? 'Suspended' : 'Active'}
    </span>
  )
}

function ShopName({ shop }: { shop: Shop }) {
  return (
    <span className="name">
      <span className="shop-icon">
        <Icon name="store" size={20} />
      </span>
      <span>
        <strong>{shop.name}</strong>
        <small>
          {shop.demo ? 'Demo' : 'Owner'} · <code>{code(shop.id)}</code>
        </small>
      </span>
    </span>
  )
}

function Pager({
  page,
  count,
  size,
  onPage,
}: {
  page: number
  count: number
  size: number
  onPage: (n: number) => void
}) {
  if (!count) return null
  return (
    <div className="pager">
      <span>
        {page * size + 1}–{Math.min((page + 1) * size, count)} of {count}
      </span>
      <button aria-label="Previous page" disabled={!page} onClick={() => onPage(page - 1)}>
        <Icon name="back" size={17} />
      </button>
      <button
        aria-label="Next page"
        disabled={(page + 1) * size >= count}
        onClick={() => onPage(page + 1)}
      >
        <Icon name="arr" size={17} />
      </button>
    </div>
  )
}

function Metrics({ events, go }: { events: EventRow[]; go: (filter: Filter) => void }) {
  const durations = events.map((e) => e.ms).sort((a, b) => a - b)
  const cost = events.reduce((total, e) => total + e.estimatedPaise, 0) / 100
  const count = (outcome: Outcome) => events.filter((e) => e.outcome === outcome).length
  const checks = new Map<string, number>()
  for (const e of events)
    if (e.outcome === 'clarify' && e.check) checks.set(e.check, (checks.get(e.check) ?? 0) + 1)
  const [top, times] = [...checks].sort((a, b) => b[1] - a[1])[0] ?? []
  return (
    <div className="metrics">
      <button onClick={() => go('all')}>
        <span>Agent events</span>
        <b>{events.length}</b>
      </button>
      <button onClick={() => go('answer')}>
        <span>Answered</span>
        <b className="good">{count('answer')}</b>
      </button>
      <button onClick={() => go('clarify')}>
        <span>Clarifications</span>
        <b className="amber">{count('clarify')}</b>
      </button>
      <button onClick={() => go('error')}>
        <span>Failed</span>
        <b className="bad">{count('error')}</b>
      </button>
      <div title="The check that asked shopkeepers to clarify most often in this sample.">
        <span>Top clarify check</span>
        <b className="amber">{top ? <code>{top}</code> : '—'}</b>
        {top && <small>{times} of {count('clarify')}</small>}
      </div>
      <div title="95% of the events in this sample took this long or less.">
        <span>p95 latency</span>
        <b>{durations.length ? ms(durations[Math.ceil(durations.length * 0.95) - 1]) : '—'}</b>
      </div>
      <div title="Estimated AI use for this event sample. Provider billing may differ.">
        <span>Sample cost</span>
        <b>₹{cost.toFixed(2)}</b>
      </div>
    </div>
  )
}

function Shops({ rows, open }: { rows: Shop[]; open: (s: Shop) => void }) {
  const [search, find] = useState('')
  const [filter, select] = useState('All')
  const [page, move] = useState(0)
  const size = 10
  const matches = rows.filter(
    (s) =>
      (s.name + ' ' + s.id).toLowerCase().includes(search.trim().toLowerCase()) &&
      (filter === 'All' || (filter === 'Suspended') === s.suspended),
  )
  return (
    <section className="panel">
      <div className="tools">
        <label className="search">
          <Icon name="search" size={18} />
          <input
            aria-label="Search shops"
            type="search"
            placeholder="Search by shop or ID"
            value={search}
            onChange={(e) => {
              find(e.target.value)
              move(0)
            }}
          />
        </label>
        <div className="segmented">
          {['All', 'Active', 'Suspended'].map((f) => (
            <button
              key={f}
              aria-pressed={filter === f}
              onClick={() => {
                select(f)
                move(0)
              }}
            >
              {f}{' '}
              <small>
                {f === 'All'
                  ? rows.length
                  : rows.filter((s) => s.suspended === (f === 'Suspended')).length}
              </small>
            </button>
          ))}
        </div>
      </div>
      <div aria-hidden="true" className="row directory header">
        <span>Shop</span>
        <span>Status</span>
        <span>Products</span>
        <span>Open orders</span>
        <span>Last activity · IST</span>
        <span />
      </div>
      {matches.slice(page * size, (page + 1) * size).map((s) => (
        <button key={s.id} className="row directory" onClick={() => open(s)}>
          <ShopName shop={s} />
          <Status shop={s} />
          <span>
            <small>Products </small>
            {s.productCount}
          </span>
          <span>
            <small>Open orders </small>
            {s.openOrders}
          </span>
          <span className="time">{timestamp(s.lastActivity)}</span>
          <Icon name="go" size={17} />
        </button>
      ))}
      {!matches.length && (
        <Notice>{rows.length ? 'No shops match these filters.' : 'No shops to display.'}</Notice>
      )}
      <Pager page={page} count={matches.length} size={size} onPage={move} />
    </section>
  )
}
function Activity({
  events,
  rows,
  scope,
  change,
}: {
  events: EventRow[]
  rows: Shop[]
  scope: Scope
  change: (s: Scope) => void
}) {
  const [stage, select] = useState('')
  const [page, move] = useState(0)
  useEffect(() => move(0), [scope.filter])
  const size = 12
  const scoped = events.filter(
    (e) =>
      (!stage || e.stage === stage) &&
      (scope.filter === 'all' ||
        (scope.filter === 'issues' ? issue(e) : e.outcome === scope.filter)),
  )
  const shops = new Map(rows.map((s) => [s.id, s]))
  return (
    <section className="panel">
      <div className="tools filters">
        <select
          aria-label="Filter by shop"
          value={scope.shop}
          onChange={(e) => change({ ...scope, shop: e.target.value })}
        >
          <option value="">All shops</option>
          {rows.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} · {code(s.id)}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by stage"
          value={stage}
          onChange={(e) => {
            select(e.target.value)
            move(0)
          }}
        >
          <option value="">All stages</option>
          {Object.entries(stages).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by outcome"
          value={scope.filter}
          onChange={(e) => {
            change({ ...scope, filter: e.target.value as Filter })
            move(0)
          }}
        >
          <option value="all">All outcomes</option>
          <option value="issues">Issues only</option>
          {Object.entries(outcomes).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
        <button
          className="text"
          onClick={() => {
            change({ shop: '', filter: 'all' })
            select('')
            move(0)
          }}
        >
          Clear filters
        </button>
      </div>
      <div className="row event header" aria-hidden="true">
        <span>Time · IST</span>
        <span>Shop</span>
        <span>Stage</span>
        <span>Intent</span>
        <span>Outcome</span>
        <span>Latency</span>
        <span />
      </div>
      {scoped.slice(page * size, (page + 1) * size).map((e) => {
        const shop = shops.get(e.shop)
        return (
          <details key={e.id}>
            <summary className="row event">
              <span className="time">{timestamp(e.at, true)}</span>
              <span className="event-shop">
                <strong>{shop?.name ?? (e.shop ? 'Shop' : 'Unassigned')}</strong>
                {e.shop && <code>{code(e.shop)}</code>}
              </span>
              <span>{stages[e.stage]}</span>
              <span>{title(e.intent)}</span>
              <span className={'pill ' + e.outcome}>{outcomes[e.outcome] ?? title(e.outcome)}</span>
              <span>{ms(e.ms)}</span>
              <Icon name="down" size={17} />
            </summary>
            <dl className="event-detail">
              {e.check && (
                <div>
                  <dt>Clarify check</dt>
                  <dd>
                    <code>{e.check}</code>
                  </dd>
                </div>
              )}
              <div>
                <dt>Prior context</dt>
                <dd>{title(e.context)}</dd>
              </div>
              <div>
                <dt>Source</dt>
                <dd>{title(e.source)}</dd>
              </div>
              <div>
                <dt>Language</dt>
                <dd>{e.language || '—'}</dd>
              </div>
              <div>
                <dt>HTTP status</dt>
                <dd>{e.status}</dd>
              </div>
              <div>
                <dt>Provider calls</dt>
                <dd>{e.calls}</dd>
              </div>
              <div>
                <dt>Estimated use</dt>
                <dd>₹{(e.estimatedPaise / 100).toFixed(2)}</dd>
              </div>
              {e.route && (
                <div className="event-route">
                  <dt>Question routing</dt>
                  <dd>{routes[e.route]}</dd>
                </div>
              )}
              <div className="event-id">
                <dt>Event ID</dt>
                <dd>
                  <code>{e.id}</code>
                </dd>
                {e.endpoint && (
                  <dd>
                    <code>{e.endpoint}</code>
                  </dd>
                )}
              </div>
              {e.providers?.length ? (
                <div className="event-id">
                  <dt>Provider measurements</dt>
                  <dd>
                    <ProviderDetails calls={e.providers} />
                  </dd>
                </div>
              ) : null}
            </dl>
          </details>
        )
      })}
      {!scoped.length && (
        <Notice>
          {events.length
            ? 'No events match these filters.'
            : 'No agent activity recorded in the last 24 hours.'}
        </Notice>
      )}
      <Pager page={page} count={scoped.length} size={size} onPage={move} />
    </section>
  )
}

function ShopRules({ id }: { id: string }) {
  const [version, reload] = useState(0)
  const rules = useData<RuleList>(id + '|' + version, (signal) =>
    api('rules?shop=' + encodeURIComponent(id), signal),
  )
  return (
    <Rules
      data={rules.data}
      error={rules.error}
      refresh={() => reload((v) => v + 1)}
      save={(change) => api('rules', undefined, { shop: id, ...change })}
      time={timestamp}
    />
  )
}

type LearningSummary = {
  skus: number
  relatedPairs: number
  activeExamples: { receive: number; sale: number; buy: number }
}

function ShopLearning({ id }: { id: string }) {
  const [version, refresh] = useState(0)
  const { data, error } = useData<LearningSummary>(id + '|' + version, (signal) =>
    api('learning?shop=' + encodeURIComponent(id), signal),
  )
  return (
    <section aria-label="Product graph and learning" className="shop-learning">
      <div className="rules-heading">
        <h3>Product graph &amp; learning</h3>
        <button
          className="text"
          onClick={() => refresh((v) => v + 1)}
          aria-label="Refresh learning"
        >
          <Icon name="history" size={15} /> Refresh
        </button>
      </div>
      {data ? (
        <>
          <dl className="learning-grid">
            <div>
              <dt>Product SKUs</dt>
              <dd>{data.skus}</dd>
            </div>
            <div>
              <dt>Related pairs</dt>
              <dd>{data.relatedPairs}</dd>
            </div>
          </dl>
          <small>Pairs come from products bought together in retained, completed pickups.</small>
          <h4>Active examples by intent</h4>
          <dl className="learning-grid examples">
            <div>
              <dt>Stock received</dt>
              <dd>{data.activeExamples.receive}</dd>
            </div>
            <div>
              <dt>Sales</dt>
              <dd>{data.activeExamples.sale}</dd>
            </div>
            <div>
              <dt>Buying list</dt>
              <dd>{data.activeExamples.buy}</dd>
            </div>
          </dl>
          <small>Only unexpired examples from confirmed actions in this shop count.</small>
        </>
      ) : (
        <Notice error={!!error}>{error || 'Loading learning data…'}</Notice>
      )}
    </section>
  )
}

function Detail({
  shop,
  close,
  activity,
  saved,
}: {
  shop: Shop
  close: () => void
  activity: (filter: Filter) => void
  saved: (shop: Shop) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [confirm, setConfirm] = useState(false)
  const [reason, setReason] = useState(shop.suspended ? 'resolved' : '')
  const [error, warn] = useState('')
  const [busy, lock] = useState(false)
  const action = shop.suspended ? 'Restore shop' : 'Suspend shop'
  const events = useData(shop.id, (signal) => eventLog(shop.id, signal))
  useEffect(() => {
    const node = dialog.current!
    node.showModal()
    return () => node.close()
  }, [])
  async function apply() {
    if (busy || !reason || error) return
    lock(true)
    warn('')
    try {
      saved(
        await api<Shop>('status', undefined, {
          id: shop.id,
          suspended: !shop.suspended,
          version: shop.version,
          reason,
        }),
      )
    } catch (err) {
      warn(failure(err) + ' Close and refresh to check the current status.')
      lock(false)
    }
  }
  return (
    <dialog
      ref={dialog}
      aria-labelledby="shop-title"
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) close()
      }}
    >
      <div className="drawer">
        <div className="drawer-top">
          <h2 id="shop-title">{confirm ? action + '?' : 'Shop details'}</h2>
          <button
            className="square"
            disabled={busy}
            aria-label="Close shop details"
            onClick={close}
          >
            <Icon name="x" />
          </button>
        </div>
        <div className="drawer-scroll" key={String(confirm)}>
          <div className="identity">
            <ShopName shop={shop} />
            <Status shop={shop} />
          </div>
          {confirm ? (
            <>
              <p>
                {shop.suspended
                  ? 'This shop will be accessible again.'
                  : 'This will block access for the shopkeeper and customers. The shop records will be kept.'}
              </p>
              <label className="reason">
                Reason
                {shop.suspended ? (
                  <strong>{labels.resolved}</strong>
                ) : (
                  <select
                    disabled={busy}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  >
                    <option value="">Choose a reason</option>
                    {Object.entries(labels)
                      .filter(([value]) => value !== 'resolved')
                      .map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                  </select>
                )}
              </label>
              <p className="muted">This change will appear in the shop’s audit history.</p>
              {error && <Notice error>{error}</Notice>}
            </>
          ) : (
            <>
              <dl className="shop-data">
                <div>
                  <dt>Products</dt>
                  <dd>{shop.productCount}</dd>
                </div>
                <div>
                  <dt>Open orders</dt>
                  <dd>{shop.openOrders}</dd>
                </div>
                <div>
                  <dt>Revision</dt>
                  <dd>{shop.revision}</dd>
                </div>
                <div>
                  <dt>Last activity · IST</dt>
                  <dd>{timestamp(shop.lastActivity)}</dd>
                </div>
                {shop.expiresAt && (
                  <div>
                    <dt>Expires · IST</dt>
                    <dd>{timestamp(shop.expiresAt)}</dd>
                  </div>
                )}
              </dl>
              <h3>Agent activity</h3>
              {events.data ? (
                <>
                  <p className="muted">{sampleLabel(events.data.length)}</p>
                  <Metrics events={events.data} go={activity} />
                  <button className="text" onClick={() => activity('all')}>
                    View events <Icon name="arr" size={16} />
                  </button>
                </>
              ) : (
                <Notice error={!!events.error}>{events.error || 'Loading activity…'}</Notice>
              )}
              <ShopLearning id={shop.id} />
              <ShopRules id={shop.id} />
              <h3>Audit history</h3>
              {shop.audit.length ? (
                shop.audit.map((a, i) => (
                  <div key={i} className="audit">
                    <strong>{a.suspended ? 'Suspended' : 'Restored'}</strong>
                    <span>{labels[a.reason as keyof typeof labels] || title(a.reason)}</span>
                    <small>
                      {timestamp(a.at, true)} IST · {a.actor}
                    </small>
                  </div>
                ))
              ) : (
                <p className="muted">No changes to shop access.</p>
              )}
            </>
          )}
        </div>
        <footer>
          {!confirm && !shop.suspended && shop.openOrders > 0 && (
            <p className="muted">Finish open orders before suspending this shop.</p>
          )}
          {confirm && (
            <button disabled={busy} onClick={() => setConfirm(false)}>
              Cancel
            </button>
          )}
          <button
            key={String(confirm)}
            className={shop.suspended ? 'primary' : 'danger'}
            disabled={
              busy || (confirm && (!reason || !!error)) || (!shop.suspended && shop.openOrders > 0)
            }
            onClick={() => (confirm ? void apply() : setConfirm(true))}
          >
            {busy
              ? 'Saving…'
              : confirm
                ? shop.suspended
                  ? 'Confirm restore'
                  : 'Confirm suspension'
                : action}
          </button>
        </footer>
      </div>
    </dialog>
  )
}

async function eventLog(shop: string, signal: AbortSignal) {
  const result = await api<{ events: EventRow[] }>(
    'activity' + (shop ? '?shop=' + encodeURIComponent(shop) : ''),
    signal,
  )
  return result.events
}
const sampleLabel = (n: number) =>
  (n >= 200 ? 'Latest 200 events' : n + (n === 1 ? ' event' : ' events')) + ' · Past 24 hours'

function Studio() {
  const [view, setView] = useState<UsageView | 'requests' | null>(null)
  const [days, setDays] = useState(1)
  const [scope, select] = useState<Scope | null>(null)
  const [selected, open] = useState<Shop | null>(null)
  const [revision, reload] = useState(0)
  const [feedback, note] = useState('')
  const [requestDays, setRequestDays] = useState(1)
  const [cursors, setCursors] = useState<string[]>([])
  const health = view === 'requests'
  const shops = useData(health ? null : String(revision), directory, true)
  const shop = scope?.shop || ''
  const events = useData(
    view ? null : shop + '|' + revision,
    (signal) => eventLog(shop, signal),
    true,
  )
  const usage = useData<UsageData>(
    view && !health ? days + '|' + revision : null,
    (signal) => api('usage?days=' + days, signal),
    true,
  )
  const query = new URLSearchParams({days: String(requestDays)})
  const cursor = cursors.at(-1)
  if (cursor) query.set('cursor', cursor)
  const requests = useData<{ requests: RequestRow[]; nextCursor?: string }>(
    health ? String(revision) + '|' + query : null,
    (signal) => api('requests?' + query, signal),
    !cursor,
  )
  const nextCursor = requests.data?.nextCursor
  const rows = shops.data ?? []
  const current = health ? requests : view ? usage : events
  const loaded = (health || shops.data) && current.data
  const activity = (filter: Filter, id = shop) => {
    setView(null)
    select({ shop: id, filter })
    open(null)
    note('')
  }
  const updated = [shops.at, events.at].filter(Boolean).sort().at(-1)
  return (
    <>
      <header>
        <div className="frame top">
          <div className="brand">
            <Bird /> Tinkili <span>Studio</span>
          </div>
          <nav aria-label="Administration">
            <button
              aria-pressed={!scope && !view}
              onClick={() => {
                setView(null)
                select(null)
                note('')
              }}
            >
              <Icon name="store" size={19} />
              Shops
            </button>
            <button aria-pressed={!!scope && !view} onClick={() => activity('all', '')}>
              <Icon name="chart" size={19} />
              Agent activity
            </button>
            <button aria-pressed={health} onClick={() => setView('requests')}>
              <Icon name="list" size={19} />
              API health
            </button>
            <button aria-pressed={view === 'usage'} onClick={() => setView('usage')}>
              <Icon name="receipt" size={19} />
              Cost &amp; usage
            </button>
            <button aria-pressed={view === 'users'} onClick={() => setView('users')}>
              <Icon name="user" size={19} />
              Users
            </button>
          </nav>
          <button
            className="refresh"
            onClick={() => {
              reload(revision + 1)
              note('')
            }}
            disabled={!loaded && !shops.error && !current.error}
          >
            <Icon name="history" size={17} />
            Refresh
          </button>
        </div>
      </header>
      {view === 'requests' ? (
        <main className="frame">
          <div className="banner">
            <div>
              <h1>API health</h1>
              <p>Expand an endpoint to inspect request outcomes and provider timings.</p>
            </div>
            {requests.at && (
              <small>Updated {timestamp(requests.at, true)} IST{!cursor && ' · Refreshes every 30 s'}</small>
            )}
          </div>
          <div className="request-pagination">
            <div className="segmented" role="group" aria-label="Request window">
              {[1, 7, 30].map((n) => (
                <button key={n} aria-pressed={requestDays === n}
                  onClick={() => { setRequestDays(n); setCursors([]) }}>
                  {n === 1 ? '24 hours' : n + ' days'}
                </button>
              ))}
            </div>
            <div className="rule-actions">
              {cursor && <button onClick={() => setCursors([])}>Latest</button>}
              {cursor && <button onClick={() => setCursors(cursors.slice(0, -1))}>Newer</button>}
              {nextCursor && <button onClick={() => setCursors([...cursors, nextCursor])}>Older</button>}
            </div>
          </div>
          {requests.data ? (
            <ApiHealth rows={requests.data.requests} time={timestamp} />
          ) : (
            <Notice error={!!requests.error}>{requests.error || 'Loading requests…'}</Notice>
          )}
        </main>
      ) : view ? (
        <main className="frame">
          <div className="banner usage-banner">
            <div>
              <h1>{view === 'usage' ? 'Cost & usage' : 'Users'}</h1>
              {usage.data && (
                <small>Updated {timestamp(usage.data.asOf, true)} IST · Refreshes every 30 s</small>
              )}
            </div>
            <div className="segmented" role="group" aria-label="Reporting period">
              {[1, 7, 30].map((n) => (
                <button key={n} aria-pressed={days === n} onClick={() => setDays(n)}>
                  {n === 1 ? 'Today' : n + ' days'}
                </button>
              ))}
            </div>
          </div>
          {shops.error && <Notice error>{shops.error}</Notice>}
          {usage.data ? (
            <Usage
              key={days}
              view={view}
              data={usage.data}
              directory={rows}
              time={timestamp}
              showUsers={() => setView('users')}
              reset={(id, { day, calls, paise, resets }) =>
                api('usage/reset', undefined, { id, day, calls, paise, resets })
              }
            />
          ) : (
            <Notice error={!!usage.error}>{usage.error || 'Loading usage…'}</Notice>
          )}
        </main>
      ) : (
        <main className="frame">
          <div className="banner">
            <div>
              <h1>{scope ? 'Agent activity' : 'Shop directory'}</h1>
              <p>
                {scope
                  ? shop
                    ? rows.find((s) => s.id === shop)?.name || code(shop)
                    : 'All shops'
                  : 'Manage access and review agent performance.'}
              </p>
            </div>
            {updated && (
              <small>Updated {timestamp(updated, true)} IST · Refreshes every 30 s</small>
            )}
          </div>
          {feedback && <Notice>{feedback}</Notice>}
          {events.data ? (
            <section className="panel snapshot">
              <div className="title">
                <h2>{scope ? 'Event summary' : 'Agent activity'}</h2>
                <span>{sampleLabel(events.data.length)}</span>
                <button className="text" onClick={() => activity('issues')}>
                  View issues <Icon name="arr" size={16} />
                </button>
              </div>
              <Metrics events={events.data} go={(filter) => activity(filter)} />
            </section>
          ) : (
            <Notice error={!!events.error}>{events.error || 'Loading agent activity…'}</Notice>
          )}
          {shops.error && <Notice error>{shops.error}</Notice>}
          {!scope ? (
            shops.data ? (
              <Shops rows={rows} open={open} />
            ) : (
              !shops.error && <Notice>Loading shops…</Notice>
            )
          ) : (
            events.data && (
              <Activity
                key={scope.shop}
                events={events.data}
                rows={rows}
                scope={scope}
                change={select}
              />
            )
          )}
        </main>
      )}
      {selected && (
        <Detail
          key={selected.id}
          shop={selected}
          close={() => open(null)}
          activity={(filter) => activity(filter, selected.id)}
          saved={(s) => {
            open(null)
            note(s.name + ' · ' + code(s.id) + (s.suspended ? ' suspended.' : ' restored.'))
            reload(revision + 1)
          }}
        />
      )}
    </>
  )
}

createRoot(document.getElementById('root')!).render(<Studio />)

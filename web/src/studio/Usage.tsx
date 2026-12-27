import { useEffect, useState } from 'react'
import { Icon } from '../shared/Art'
import './usage.css'

type Stats = {
  estimatedPaise: number
  calls: number
  failed: number
  pending: number
  audioSeconds: number
  characters: number
  inputTokens: number
  outputTokens: number
  tokenReports: number
}
type Day = Stats & { date: string; coverage: 'metered' | 'partial' | 'unknown' }
export type Allowance = {
  day: string
  calls: number
  paise: number
  resets: number
  lastResetBy: string | null
  lastResetAt: string | null
}
type Account = Stats & {
  id: string
  shops: number
  shopIds: string[]
  lastSeen: string
  allowance?: Allowance
}
type Location = Stats & { id: string; users: number }
type Model = Stats & { model: string }
export type UsageView = 'usage' | 'users'
export type UsageData = {
  asOf: string
  days: number
  budget: {
    dailyPaise: number
    usedPaise: number
    remainingPaise: number
    accountCount: number
    accountPaise: number
    accountCalls: number
    shopPaise?: number
    networkPaise: number
    networkCalls: number
  }
  totals: Stats
  daily: Day[]
  models: Model[]
  users: Account[]
  shops: Location[]
  unattributed: { estimatedPaise: number; calls: number }
  projectedMonthlyPaise: number | null
  observedDays: number
  meteringSince: string | null
}
type Props = {
  data: UsageData
  view: UsageView
  directory: { id: string; name: string }[]
  time: (iso: string) => string
  showUsers: () => void
  reset: (id: string, current: Allowance) => Promise<Allowance>
}
const formatMoney = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })
const money = (paise: number) => formatMoney.format(paise / 100)
const num = (n: number) => n.toLocaleString('en-IN')
const count = (n: number, word: string) => num(n) + ' ' + word + (n === 1 ? '' : 's')
const shortId = (id: string) => id.slice(-8).toUpperCase()
const dateLabel = (day: Day) =>
  new Date(day.date + 'T00:00:00Z').toLocaleDateString('en-IN', {
    timeZone: 'UTC',
    day: 'numeric',
    month: 'short',
  })
const modelLabels = new Map([
  ['saaras:v4', 'Speech recognition'],
  ['bulbul:v4-flash', 'Speech synthesis'],
  ['sarvam-translate:v1', 'Translation'],
  ['sarvam-105b', 'Language model'],
  ['unknown', 'Other model'],
])

function Budget({ budget: b }: { budget: UsageData['budget'] }) {
  const used = (100 * b.usedPaise) / b.dailyPaise
  return (
    <section className="panel usage-box">
      <h2>Today’s platform budget</h2>
      <p className="usage-balance">
        <b>{money(b.remainingPaise)}</b> left
      </p>
      <progress
        className={used >= 80 ? 'near-limit' : ''}
        aria-label="Platform budget used today"
        value={b.usedPaise}
        max={b.dailyPaise}
      />
      <small>
        {money(b.usedPaise)} of {money(b.dailyPaise)} used · {num(Math.round(100 * used) / 100)}%
      </small>
      <dl className="usage-limits">
        <div>
          <dt>Per account</dt>
          <dd>
            {money(b.accountPaise)} or {count(b.accountCalls, 'call')}
          </dd>
        </div>
        {b.shopPaise !== undefined && (
          <div>
            <dt>Per shop</dt>
            <dd>{money(b.shopPaise)}</dd>
          </div>
        )}
        <div>
          <dt>Per network</dt>
          <dd>
            {money(b.networkPaise)} or {count(b.networkCalls, 'call')}
          </dd>
        </div>
      </dl>
      <small>All limits reset at midnight IST.</small>
    </section>
  )
}

function Daily({ days }: { days: Day[] }) {
  const [active, setActive] = useState(days.length - 1)
  const max = Math.max(1, ...days.map((d) => d.estimatedPaise))
  const info = (d: Day) =>
    dateLabel(d) +
    ' · ' +
    (d.coverage === 'unknown'
      ? 'No records'
      : money(d.estimatedPaise) +
        ' · ' +
        count(d.calls, 'call') +
        (d.coverage === 'partial' ? ' · Partial' : ''))
  return (
    <section className="panel usage-box">
      <div className="usage-heading">
        <h2>Daily estimates</h2>
        <span aria-live="polite">{info(days[active])}</span>
      </div>
      <div className="usage-bars">
        {days.map((day, i) => (
          <button
            key={day.date}
            className={day.coverage}
            aria-label={info(day)}
            aria-pressed={active === i}
            onClick={() => setActive(i)}
            onFocus={() => setActive(i)}
            onMouseEnter={() => setActive(i)}
          >
            <span style={{ height: (100 * day.estimatedPaise) / max + '%' }} />
          </button>
        ))}
      </div>
      <div className="usage-axis">
        <small>{dateLabel(days[0])}</small>
        {days.some((d) => d.coverage === 'unknown') && <small>Striped days have no records</small>}
        <small>Today</small>
      </div>
    </section>
  )
}

function units(s: Stats) {
  return [
    s.audioSeconds > 0 && num(Math.round(s.audioSeconds * 100) / 100) + ' s audio',
    s.characters > 0 && count(s.characters, 'character'),
    s.tokenReports > 0 &&
      num(s.inputTokens) +
        ' in / ' +
        num(s.outputTokens) +
        ' out tokens from ' +
        count(s.tokenReports, 'call'),
  ]
    .filter(Boolean)
    .join(' · ')
}

function Models({ models }: { models: Model[] }) {
  return (
    <section className="panel usage-models">
      <h2>Recorded model usage</h2>
      {!models.length ? (
        <p className="usage-empty">No calls with model details in this period.</p>
      ) : (
        <>
          <div className="usage-model usage-labels">
            <span>Model and volume</span>
            <span>Calls</span>
            <span>Failed</span>
            <span>Pending</span>
            <span>Est. cost</span>
          </div>
          {[...models]
            .sort((a, b) => b.estimatedPaise - a.estimatedPaise)
            .map((m) => (
              <div className="usage-model" key={m.model}>
                <span>
                  <strong>{modelLabels.get(m.model) ?? 'Other model'}</strong>
                  <small>
                    {m.model}
                    {units(m) && ' · ' + units(m)}
                  </small>
                </span>
                <span>
                  {num(m.calls)}
                  <small> {m.calls === 1 ? 'call' : 'calls'}</small>
                </span>
                <span className={m.failed ? 'bad' : ''}>
                  {num(m.failed)}
                  <small> failed</small>
                </span>
                <span>
                  {num(m.pending)}
                  <small> pending</small>
                </span>
                <b>{money(m.estimatedPaise)}</b>
              </div>
            ))}
        </>
      )}
    </section>
  )
}

function ResetLimit({ id, allowance, budget, time, reset }: {
  id: string
  allowance: Allowance
  budget: UsageData['budget']
  time: Props['time']
  reset: Props['reset']
}) {
  const [confirming, confirm] = useState(false)
  const [pending, wait] = useState(false)
  const [error, warn] = useState('')
  const calls = Math.max(0, budget.accountCalls - allowance.calls)
  const remaining = Math.max(0, budget.accountPaise - allowance.paise)
  const full = allowance.calls === 0 && allowance.paise === 0
  async function submit() {
    if (pending) return
    wait(true)
    warn('')
    try {
      await reset(id, allowance)
      confirm(false)
    } catch (err) {
      warn(err instanceof Error ? err.message : 'Refresh Studio to check the current allowance.')
    } finally {
      wait(false)
    }
  }
  return (
    <section className="allowance" aria-label="Today's AI allowance">
      <div>
        <strong>{confirming ? 'Reset today’s AI limit for ' + id + '?' : 'AI allowance left today'}</strong>
        {confirming ? (
          <p>Restore {num(budget.accountCalls)} calls and {money(budget.accountPaise)} until midnight IST.
            Recorded costs and shared limits stay unchanged.</p>
        ) : (
          <p>{count(calls, 'call')} · {money(remaining)} remaining · Resets at midnight IST</p>
        )}
        {!confirming && allowance.lastResetAt && (
          <small role="status">Limit reset {time(allowance.lastResetAt)} IST by {allowance.lastResetBy}
            {' · '}{count(allowance.resets, 'reset')} today</small>
        )}
        {error && <p role="alert" className="bad">{error}</p>}
      </div>
      {confirming ? (
        <div className="reset-actions">
          <button disabled={pending} onClick={() => { confirm(false); warn('') }}>Cancel</button>
          <button className="reset-confirm" disabled={pending || !!error} onClick={submit}>
            {pending ? 'Resetting…' : 'Confirm reset'}
          </button>
        </div>
      ) : (
        <button className="reset-limit" disabled={full} onClick={() => confirm(true)}>
          <Icon name="history" size={16} />{full ? 'Full allowance' : 'Reset AI limit'}
        </button>
      )}
    </section>
  )
}

function Breakdown({ view, data, directory, time, reset }: Omit<Props, 'showUsers'>) {
  const users = view === 'users'
  const [search, find] = useState('')
  const [sort, orderBy] = useState('estimatedPaise')
  const [limit, show] = useState(10)
  const [active, expand] = useState<string | null>(null)
  const shops = new Map(directory.map((s) => [s.id, s.name]))
  const shopName = (id: string) => shops.get(id) ?? 'Shop ' + shortId(id)
  const source: (Account | Location)[] = users ? data.users : data.shops
  const term = search.trim().toLowerCase()
  const matches = source
    .filter(
      (row) =>
        !term ||
        row.id.toLowerCase().includes(term) ||
        ('shopIds' in row ? row.shopIds : [row.id]).some(
          (id) => id.toLowerCase().includes(term) || shopName(id).toLowerCase().includes(term),
        ),
    )
    .sort((a, b) => {
      if (sort === 'lastSeen' && 'lastSeen' in a && 'lastSeen' in b)
        return Date.parse(b.lastSeen) - Date.parse(a.lastSeen)
      if (sort === 'calls' || sort === 'failed') return b[sort] - a[sort]
      return b.estimatedPaise - a.estimatedPaise
    })
  const searchLabel = users ? 'Find a user ID or shop' : 'Find a shop or ID'
  return (
    <section className="panel usage-list">
      <div className="tools">
        <h2>
          {users ? 'Account activity' : 'By shop'} <small>{num(matches.length)}</small>
        </h2>
        <label className="search">
          <Icon name="search" size={17} />
          <input
            aria-label={searchLabel}
            type="search"
            placeholder={searchLabel}
            value={search}
            onChange={(e) => {
              find(e.target.value)
              show(10)
            }}
          />
        </label>
        <select
          aria-label="Sort by"
          value={sort}
          onChange={(e) => {
            orderBy(e.target.value)
            show(10)
          }}
        >
          <option value="estimatedPaise">Highest cost</option>
          <option value="calls">Most calls</option>
          <option value="failed">Most failures</option>
          {users && <option value="lastSeen">Last active</option>}
        </select>
      </div>
      {matches.length > 0 && (
        <div className="usage-row usage-labels">
          <span>{users ? 'Account' : 'Shop'}</span>
          <span>{users ? 'Last active · IST' : 'Accounts'}</span>
          <span>Calls</span>
          <span>Failed</span>
          <span>Pending</span>
          <span>Est. cost</span>
        </div>
      )}
      {matches.slice(0, limit).map((row) => (
        <div className="usage-entry" key={row.id}>
          <button
            className="usage-row"
            aria-expanded={active === row.id}
            onClick={() => expand(row.id === active ? null : row.id)}
          >
            <span className="usage-id">
              <span className="shop-icon">
                <Icon name={users ? 'user' : 'store'} size={18} />
              </span>
              {'shopIds' in row ? (
                <span>
                  <strong>{row.id}</strong>
                  <small>
                    {count(row.shops, 'shop')}
                    {row.allowance && (row.allowance.calls >= data.budget.accountCalls ||
                      row.allowance.paise >= data.budget.accountPaise) &&
                      <span className="limit-reached">Limit reached</span>}
                  </small>
                </span>
              ) : (
                <span>
                  <strong>{shopName(row.id)}</strong>
                  {shops.has(row.id) && <small>{shortId(row.id)}</small>}
                </span>
              )}
            </span>
            <span>{'lastSeen' in row ? time(row.lastSeen) : count(row.users, 'account')}</span>
            <span>
              {num(row.calls)}
              <small> {row.calls === 1 ? 'call' : 'calls'}</small>
            </span>
            <span className={row.failed ? 'bad' : ''}>
              {num(row.failed)}
              <small> failed</small>
            </span>
            <span>
              {num(row.pending)}
              <small> pending</small>
            </span>
            <b>{money(row.estimatedPaise)}</b>
            <Icon name="down" size={16} />
          </button>
          {row.id === active && (
            <div className="usage-detail">
              <p>{units(row) || 'No volume details reported.'}</p>
              {'shopIds' in row && row.shopIds.length > 0 && (
                <p>
                  {row.shopIds
                    .map((id) =>
                      shops.has(id) ? shopName(id) + ' (' + shortId(id) + ')' : shopName(id),
                    )
                    .join(' · ')}
                </p>
              )}
              {row.calls > 0 && <p>{money(row.estimatedPaise / row.calls)} per call on average</p>}
              {'shopIds' in row && (row.allowance ? (
                <ResetLimit id={row.id} allowance={row.allowance} budget={data.budget} time={time}
                  reset={reset} />
              ) : <p>No AI usage to reset today.</p>)}
            </div>
          )}
        </div>
      ))}
      {matches.length === 0 && (
        <p className="usage-empty">
          {term
            ? 'No matches. Try a different name or ID.'
            : 'No detailed activity in this period.'}
        </p>
      )}
      {matches.length > limit && (
        <div className="pager">
          <span>
            {num(limit)} of {num(matches.length)}
          </span>
          <button onClick={() => show(limit + 10)}>Show more</button>
        </div>
      )}
    </section>
  )
}

export function Usage({ view, data, directory, time, showUsers, reset }: Props) {
  const [accounts, setAccounts] = useState(data.users)
  useEffect(() => setAccounts(data.users), [data.users])
  async function resetAccount(id: string, current: Allowance) {
    const allowance = await reset(id, current)
    setAccounts((rows) => rows.map((row) => row.id === id ? { ...row, allowance } : row))
    return allowance
  }
  const { budget, totals, projectedMonthlyPaise, observedDays, unattributed } = data
  const users = view === 'users'
  const unknown = data.daily.filter((d) => d.coverage === 'unknown').length
  const legacy = unattributed.calls > 0 || unattributed.estimatedPaise > 0
  const today = data.days === 1
  const available = unknown < data.days
  return (
    <div className="usage">
      {users ? (
        <div className="usage-context">
          <p>
            Search for the account ID shown in the AI limit message. Expand the account to check or reset today’s allowance.
          </p>
          <p>
            Totals cover all shops and stay visible after a reset. Times are in IST.
            {legacy && ' Allowances also count calls made before detailed tracking began.'}
          </p>
        </div>
      ) : (
        <>
          <div className="panel usage-kpis">
            <div>
              <span>Estimated AI cost</span>
              <b>{available ? money(totals.estimatedPaise) : '—'}</b>
              <small>
                {data.days === 1
                  ? 'Today since midnight IST'
                  : 'Last ' + data.days + ' days including today'}
              </small>
            </div>
            <div>
              <span>Provider calls</span>
              <b>{available ? num(totals.calls) : '—'}</b>
              <small>
                {totals.calls
                  ? money(totals.estimatedPaise / totals.calls) + ' per call'
                  : 'No calls recorded'}
              </small>
            </div>
            <button onClick={showUsers}>
              <span>
                {today ? 'Accounts today' : 'Accounts'} <Icon name="arr" size={16} />
              </span>
              <b>{available ? num(today ? budget.accountCount : data.users.length) : '—'}</b>
              <small>{today ? 'Across all shops' : 'With detailed records'}</small>
            </button>
            {today ? (
              <div>
                <span>Recorded failures</span>
                <b>{data.meteringSince ? num(totals.failed) : '—'}</b>
                <small>
                  {data.meteringSince ? num(totals.pending) + ' pending' : 'No detailed records'}
                </small>
              </div>
            ) : (
              <div>
                <span>Monthly projection</span>
                <b>{projectedMonthlyPaise === null ? '—' : money(projectedMonthlyPaise)}</b>
                <small>
                  {projectedMonthlyPaise === null
                    ? 'Needs a full day of records'
                    : 'Based on ' + count(observedDays, 'complete day')}
                </small>
              </div>
            )}
          </div>
          <p className="usage-context">
            Estimates use sent audio, characters and reported tokens at Sarvam’s pay-as-you-go
            and introductory 105B rates. Failed, pending and unreported calls keep the reserved
            amount. Invoices and hosting costs are unavailable.
          </p>
          {data.days > 1 && <Daily days={data.daily} />}
          <div className="usage-split">
            <Budget budget={budget} />
            <Models models={data.models} />
          </div>
        </>
      )}
      {(legacy || unknown > 0) && (
        <div className="usage-context usage-coverage">
          {legacy && (
            <p>
              Platform totals include {count(unattributed.calls, 'call')} (
              {money(unattributed.estimatedPaise)}) without a detailed breakdown.
              {data.meteringSince &&
                ' Detailed records start ' + time(data.meteringSince) + ' IST.'}
            </p>
          )}
          {unknown > 0 && (
            <p>
              No records for {count(unknown, 'day')} in this period. Totals cover available records
              only.
            </p>
          )}
        </div>
      )}
      <Breakdown key={view} view={view} data={{ ...data, users: accounts }} directory={directory}
        time={time} reset={resetAccount} />
    </div>
  )
}

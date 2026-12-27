import { useState } from 'react'
import { Icon } from '../shared/Art'
import type { ReportPeriod } from '../shared/model'

type Rule = {
  id: string
  topic: string
  lang: string
  period: ReportPeriod
  days?: number
  view: 'auto' | 'compare' | 'trend' | 'breakdown'
  hasItem: boolean
  status: 'pending' | 'approved' | 'disabled'
  actor: string
  seen: number
  updatedAt: string
  expiresAt: string
}
export type RuleList = { rules: Rule[]; topics: string[] }
type Change = { id: string; status: 'approved' | 'disabled'; topic?: string }
type Props = {
  data?: RuleList
  error?: string
  refresh: () => void
  save: (change: Change) => Promise<RuleList>
  time: (iso: string) => string
}
const names: Record<string, string> = {
  units: 'Units sold by item',
  units_total: 'Total units sold',
  top: 'Best sellers',
  slow: 'Slow sellers',
  out: 'Out of stock',
  revenue: 'Sales summary',
  today: 'Daily summary',
  profit: 'Gross profit',
  inventory: 'Stock & restock',
  list: 'Purchase list',
  stock: 'Available stock',
  expiry: 'Expiry by batch',
  credit: 'Outstanding credit',
  collected: 'Credit collected',
  requests: 'Unmet demand',
  price: 'Selling prices',
  bills: 'Bill count',
  margin: 'Gross margin',
  pickups: 'Pickup sales',
  upi: 'UPI sales',
  cash: 'Cash sales',
  online: 'Online sales',
  advice: 'Sales advice',
}
const label = (s: string) =>
  names[s] ?? s.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase())
const languages = new Intl.DisplayNames('en', { type: 'language' })
const status = { pending: 'Pending', approved: 'Approved', disabled: 'Disabled' }
function period(rule: Rule, topic = rule.topic) {
  const planning = topic === 'restock' || topic === 'inventory'
  if (rule.period !== 'day' && rule.period !== 'week' && rule.period !== 'month') return label(rule.period)
  const n = rule.days ?? { day: planning ? 2 : 1, week: 7, month: 30 }[rule.period]
  return planning ? n + '-day plan' : n === 1 ? 'Today' : 'Last ' + n + ' days'
}

export function Rules({ data, error, refresh, save, time }: Props) {
  const [active, select] = useState('')
  const [topic, setTopic] = useState('')
  const [change, review] = useState<Change | null>(null)
  const [busy, lock] = useState(false)
  const [message, announce] = useState('')
  const [problem, warn] = useState('')
  const [limit, show] = useState(4)

  function reset() {
    select('')
    review(null)
    announce('')
    warn('')
  }
  async function submit() {
    if (!change || busy) return
    lock(true)
    try {
      const result = await save(change)
      const updated = result.rules.find((rule) => rule.id === change.id)
      if (
        !updated ||
        updated.status !== change.status ||
        (change.topic && updated.topic !== change.topic)
      )
        throw new Error('The server did not confirm the change.')
      reset()
      announce(label(updated.topic) + ' · ' + status[updated.status] + ' for this shop.')
      refresh()
    } catch (err) {
      review(null)
      warn(
        (err instanceof Error ? err.message : 'Could not verify this change.') +
          ' Refresh rules to check their current status.',
      )
    } finally {
      lock(false)
    }
  }
  const rows = data?.rules ?? []
  return (
    <section className="shop-rules" aria-label="Report rules">
      <div className="rules-heading">
        <h3>Report rules {data && <small>{rows.length}</small>}</h3>
        <button
          className="text"
          disabled={busy || (!data && !error)}
          onClick={() => {
            reset()
            refresh()
          }}
        >
          <Icon name="history" size={15} /> Refresh rules
        </button>
      </div>
      {error && (
        <p role="alert" className="bad">
          {error}
        </p>
      )}
      {!data && !error && (
        <p role="status" className="muted">
          Loading rules…
        </p>
      )}
      {message && (
        <p role="status" className="good">
          {message}
        </p>
      )}
      {problem && (
        <p role="alert" className="bad">
          {problem}
        </p>
      )}
      {data && (
        <p className="muted">
          {rows.length
            ? 'Approved rules use current shop data for matching questions. Rules contain no question or answer text.'
            : 'No report rules have been suggested for this shop.'}
        </p>
      )}
      {rows.slice(0, limit).map((rule) => {
        const edited = topic !== rule.topic
        const language =
          rule.lang && rule.lang !== 'und'
            ? languages.of(rule.lang === 'od' ? 'or' : rule.lang)
            : 'Language unknown'
        return (
          <div className="rule" key={rule.id}>
            <button
              className="rule-heading"
              disabled={busy}
              aria-expanded={active === rule.id}
              onClick={() => {
                review(null)
                announce('')
                select(active === rule.id ? '' : rule.id)
                setTopic(rule.topic)
              }}
            >
              <strong>{label(rule.topic)}</strong>
              <span
                className={
                  'pill ' +
                  (rule.status === 'approved'
                    ? 'success'
                    : rule.status === 'pending'
                      ? 'choice'
                      : '')
                }
              >
                {status[rule.status]}
              </span>
              <Icon name="down" size={16} />
              <small>
                {language} · {period(rule)} · {rule.seen} model{' '}
                {rule.seen === 1 ? 'suggestion' : 'suggestions'}
              </small>
            </button>
            {active === rule.id && (
              <div className="rule-body">
                <small>
                  Rule <code>{rule.id}</code> · {rule.hasItem ? 'One product' : 'Whole shop'} ·{' '}
                  {label(rule.view)} view
                </small>
                <small>
                  Updated by {rule.actor} · {time(rule.updatedAt)} IST
                  <br />
                  Expires {time(rule.expiresAt)} IST
                </small>
                {change ? (
                  <>
                    <p>
                      {change.status === 'disabled'
                        ? 'Disable this rule and suppress the same suggestion until it expires?'
                        : 'Use ' +
                          label(topic) +
                          ' · ' +
                          period(rule, topic) +
                          ' for matching questions in this shop?'}
                      {edited &&
                        change.status === 'approved' &&
                        ' The display will reset to automatic.'}
                    </p>
                    <div className="rule-actions">
                      <button disabled={busy} onClick={() => review(null)}>
                        Cancel
                      </button>
                      <button
                        disabled={busy}
                        className={change.status === 'disabled' ? 'danger' : 'primary'}
                        onClick={submit}
                      >
                        {busy
                          ? 'Saving…'
                          : change.status === 'disabled'
                            ? 'Confirm disable'
                            : edited
                              ? 'Confirm correction'
                              : 'Confirm approval'}
                      </button>
                    </div>
                  </>
                ) : (
                  !problem && (
                    <>
                      {!rule.hasItem && data?.topics.length ? (
                        <label>
                          Report
                          <select value={topic} onChange={(e) => setTopic(e.target.value)}>
                            {[...new Set([rule.topic, ...data.topics])].map((t) => (
                              <option value={t} key={t}>
                                {label(t)}
                              </option>
                            ))}
                          </select>
                        </label>
                      ) : (
                        rule.hasItem && (
                          <small>Product-specific rules keep their original report.</small>
                        )
                      )}
                      <div className="rule-actions">
                        {rule.status !== 'disabled' && (
                          <button
                            className="danger"
                            onClick={() => review({ id: rule.id, status: 'disabled' })}
                          >
                            Disable
                          </button>
                        )}
                        {(rule.status !== 'approved' || edited) && (
                          <button
                            className="primary"
                            onClick={() =>
                              review({ id: rule.id, status: 'approved', ...(edited && { topic }) })
                            }
                          >
                            {edited
                              ? 'Correct & approve'
                              : rule.status === 'disabled'
                                ? 'Re-enable'
                                : 'Approve'}
                          </button>
                        )}
                      </div>
                    </>
                  )
                )}
              </div>
            )}
          </div>
        )
      })}
      {rows.length > limit && (
        <button className="text" onClick={() => show(limit + 8)}>
          Show more rules
        </button>
      )}
    </section>
  )
}

import { useState } from 'react'
import { Icon } from '../shared/Art'

export type Call = {
  model: string
  status: 'failed' | 'success'
  ms: number
  attempt?: number
  httpStatus?: number
  reason?: string
  cachedTokens?: number
  estimatedPaise?: number
  pricingBasis?: string
  audioSeconds?: number
  characters?: number
  inputTokens?: number
  outputTokens?: number
}
export type RequestRow = {
  id: string
  requestAt: string
  endpoint: string
  status: number
  outcome: string
  ms: number
  calls: number
  estimatedPaise: number
  providers?: Call[]
}

const duration = (ms: number) => (ms < 1000 ? ms + ' ms' : (ms / 1000).toFixed(2) + ' s')
const latency = (rows: RequestRow[], percentile: number) => {
  const sorted = rows.map((r) => r.ms).sort((a, b) => a - b)
  return sorted.length ? duration(sorted[Math.ceil(sorted.length * percentile) - 1]) : '—'
}
const failed = (r: RequestRow) => r.providers?.some((p) => p.status === 'failed')
const issue = (r: RequestRow) => r.status >= 400 || failed(r)
const count = (n: number, label: string) => (
  <span>
    {n}
    <small>{' ' + label + (n === 1 ? '' : 's')}</small>
  </span>
)
const explanation = (r: RequestRow) => {
  if (failed(r)) return 'Provider call failed'
  if (r.status >= 500) return 'Server error'
  if (r.status === 429) return 'Rate limited'
  if (r.status === 409) return 'Conflict'
  if (r.status === 422) return 'Invalid or unclear request'
  if ([401, 403].includes(r.status)) return 'Access denied'
  if (r.status >= 400) return 'Request rejected'
  return r.outcome.replaceAll('_', ' ')
}

export function ProviderDetails({ calls }: { calls?: Call[] }) {
  if (!calls?.length) return null
  return (
    <div className="provider-receipts">
      {calls.map((call, index) => (
        <div key={index}>
          <strong>{call.model}</strong>
          <span className={call.status === 'failed' ? 'bad' : 'good'}>{call.status}</span>
          <span>{duration(call.ms)}</span>
          {call.attempt && <span>Attempt {call.attempt}</span>}
          {call.httpStatus && <span>HTTP {call.httpStatus}</span>}
          {call.reason && <span>{call.reason.replaceAll('_', ' ')}</span>}
          {call.estimatedPaise !== undefined && (
            <span>₹{(call.estimatedPaise / 100).toFixed(4)} · {call.pricingBasis?.replaceAll('_', ' ')}</span>
          )}
          {!!call.cachedTokens && <span>{call.cachedTokens} cached tokens</span>}
          {call.inputTokens !== undefined && (
            <span>
              {call.inputTokens} in / {call.outputTokens} out · reported tokens
            </span>
          )}
          {call.audioSeconds !== undefined && (
            <span>{call.audioSeconds.toFixed(2)} s audio sent</span>
          )}
          {call.characters !== undefined && <span>{call.characters} characters sent</span>}
        </div>
      ))}
    </div>
  )
}

export function ApiHealth({
  rows,
  time,
}: {
  rows: RequestRow[]
  time: (iso: string, seconds: boolean) => string
}) {
  const [query, search] = useState('')
  const [issues, filter] = useState(false)
  const matches = rows.filter(
    (r) =>
      (!issues || issue(r)) &&
      (r.endpoint + ' ' + r.id + ' ' + r.status).toLowerCase().includes(query.trim().toLowerCase()),
  )
  const groups = new Map<string, RequestRow[]>()
  for (const row of matches) {
    const group = groups.get(row.endpoint)
    if (group) group.push(row)
    else groups.set(row.endpoint, [row])
  }
  const byEndpoint = [...groups].sort(
    ([, a], [, b]) => b.filter(issue).length - a.filter(issue).length || b.length - a.length,
  )
  return (
    <>
      <section className="panel snapshot">
        <div className="title">
          <h2>Request sample</h2>
          <span>{rows.length} shop-authorized requests on this page</span>
        </div>
        <div className="metrics">
          <div>
            <span>Requests</span>
            <b>{rows.length}</b>
          </div>
          <div>
            <span>HTTP 4xx</span>
            <b className="amber">{rows.filter((r) => r.status >= 400 && r.status < 500).length}</b>
          </div>
          <div>
            <span>HTTP 5xx</span>
            <b className="bad">{rows.filter((r) => r.status >= 500).length}</b>
          </div>
          <div>
            <span>Median</span>
            <b>{latency(rows, 0.5)}</b>
          </div>
          <div>
            <span>p95 latency</span>
            <b>{latency(rows, 0.95)}</b>
          </div>
          <div>
            <span>Provider failures</span>
            <b>
              {rows.reduce(
                (n, r) => n + (r.providers?.filter((c) => c.status === 'failed').length ?? 0),
                0,
              )}
            </b>
          </div>
        </div>
      </section>
      <section className="panel api-health">
        <div className="tools">
          <label className="search">
            <Icon name="search" size={18} />
            <input
              type="search"
              aria-label="Search endpoint, HTTP status or event ID"
              placeholder="Endpoint, status or event ID"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
          </label>
          <div className="segmented">
            <button aria-pressed={!issues} onClick={() => filter(false)}>
              All requests
            </button>
            <button aria-pressed={issues} onClick={() => filter(true)}>
              Issues only
            </button>
          </div>
        </div>
        <div className="row endpoint header" aria-hidden="true">
          <span>Endpoint</span>
          <span>Requests</span>
          <span>Issues</span>
          <span>p95</span>
          <span>AI calls</span>
          <span>Est. AI cost</span>
          <span />
        </div>
        {byEndpoint.map(([name, group]) => (
          <details key={name}>
            <summary className="row endpoint">
              <code>{name}</code>
              {count(group.length, 'request')}
              <span className={group.some(issue) ? 'bad' : 'good'}>
                {count(group.filter(issue).length, 'issue')}
              </span>
              <span>
                {latency(group, 0.95)}
                <small> p95</small>
              </span>
              {count(group.reduce((n, r) => n + r.calls, 0), 'AI call')}
              <span>
                ₹{(group.reduce((n, r) => n + r.estimatedPaise, 0) / 100).toFixed(2)}
                <small> est.</small>
              </span>
              <Icon name="down" size={17} />
            </summary>
            <div className="request-trace">
              {group.map((row) => (
                <div key={row.id}>
                  <div>
                    <span className={'pill ' + (issue(row) ? 'error' : 'success')}>
                      HTTP {row.status}
                    </span>
                    <strong>{explanation(row)}</strong>
                    <span>{duration(row.ms)}</span>
                    <span className="time">{time(row.requestAt, true)} IST</span>
                    <code>{row.id}</code>
                  </div>
                  <ProviderDetails calls={row.providers} />
                </div>
              ))}
            </div>
          </details>
        ))}
        {!matches.length && (
          <p className="notice">
            {rows.length ? 'No requests match these filters.' : 'No recorded API requests yet.'}
          </p>
        )}
      </section>
    </>
  )
}

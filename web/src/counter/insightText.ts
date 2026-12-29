import { fill } from '../shared/shopText.ts'
import { formatDate, type Facts, type Insight } from '../shared/model.ts'

type T = (label: string) => string

const said = (t: T, key: string, values: Facts) => {
  const text = t(key)
  return text === key ? undefined : fill(text, values as Record<string, string | number>)
}

export function productReason(t: T, reason: string, facts?: Facts) {
  if (!facts) return reason
  const key =
    facts.sold === undefined
      ? 'Wait for a full day of in-stock sales before estimating demand.'
      : '{sold} sold in {days} full days · {rate}/day. Two days need {need}. {have} available.'
  return said(t, key, facts) ?? reason
}

export function insightText(t: T, insight: Insight) {
  const f = insight.facts
  if (!f) return { title: insight.title, reason: insight.reason }
  const date = typeof f.date === 'string' ? f.date : ''
  const plain = { title: insight.title, reason: date ? insight.reason.replace(date, formatDate(date)) : insight.reason }
  const item = typeof f.item === 'string' ? t(f.item) : ''
  const values = { ...f, item }
  const title = {
    restock: '{item} may run out soon',
    out: '{item} is out of stock',
    expiry: f.expired ? '{item} has expired' : '{item} expires soon',
    slow: '{item} is moving slowly',
    demand: 'Customers asked for {item}',
    unpaid: '{name} · {amount} due',
  }[insight.kind]
  const heading = said(t, title, values)
  if (!heading) return plain
  if (insight.kind === 'restock' || insight.kind === 'out')
    return { title: heading, reason: productReason(t, insight.reason, values) }
  if (insight.kind === 'expiry') {
    const line =
      [f.qty + ' × ' + item, formatDate(String(f.date)), String(f.shelf) || t('No shelf')].join(' · ') +
      (f.expired ? ' · ' + t('Excluded from sales') : '')
    return { title: heading, reason: line }
  }
  if (insight.kind === 'slow')
    return {
      title: heading,
      reason: fill(
        t(f.cost ? '{sold} sold in 14 full days. {left} left. {cost} at cost.' : '{sold} sold in 14 full days. {left} left. Cost unknown.'),
        values as Record<string, string | number>,
      ),
    }
  if (insight.kind === 'demand')
    return {
      title: heading,
      reason: fill(t('{count} recorded requests in 7 days. Consider a small trial.'), values as Record<string, string | number>),
    }
  return {
    title: heading,
    reason: t(f.kind === 'customer' ? 'Customer' : 'Supplier') + ' · ' + formatDate(String(f.date)),
  }
}

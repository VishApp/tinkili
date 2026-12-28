export type Period = 'day' | 'week' | 'month'
export type ReportPeriod = Period | 'yesterday' | 'this_week' | 'last_week' | 'this_month' | 'last_month' | 'next_week' | 'next_month'
export type Series = { label: string; value: number | null }[]
type Daily = {
  kind: 'sales'
  period: ReportPeriod
  metric?: 'profit'
  revenue: number
  profit: number
  profitKnown: boolean
}
type Units = {
  kind: 'units'
  period: ReportPeriod
  item: string
  product: string
  unit: string
  sold: number
}
export type ForecastQuality = {
  method: 'average' | 'weekday' | 'recent' | 'none'
  days: number
  checks: number
  mae: number | null
  baselineMae: number | null
}
export type ReportInsight = { series: Series } & (
  Daily | Units | { kind: 'restock'; days: 1 | 7 | 30; quality?: ForecastQuality[] }
)

export type Goods = {
  labels?: string[]
  photo?: string | null
  id: string
  name: string
  unit: string
  price: number
  qty: number
}
export type Wanted = Line & { name: string; unit: string }
export type Listing = {
  key: string
  name: string
  sessionId: string
  products: Goods[]
  active: number
  lastPickup?: { at: string; items: Wanted[] }
}
export type Product = {
  id: string
  photo?: string | null
  name: string
  unit: string
  price: number
  cost: number
  costKnown: boolean
  qty: number
  reserved?: number
  aliases: string[]
  barcode: string
  shelf: string
  batches: { qty: number; expiry: string | null }[]
  suggested: number
  reason: string
  facts?: Facts
  watch: boolean
  expired: number
}
export type Account = {
  id: string
  name: string
  kind: 'customer' | 'supplier'
  balance: number
  due: string | null
  promise?: string | null
}
type Rank = { name: string; qty: number }[]
type Report = {
  revenue: number
  profit: number
  profitKnown: boolean
  cash: number
  upi: number
  online?: number
  credit: number
  collected: number
  sales: number
  pickupRevenue: number
  pickups: number
  top: Rank
  slow: Rank
}
export type Facts = Record<string, string | number | boolean>
export type Insight = {
  id: string
  kind: 'restock' | 'slow' | 'expiry' | 'demand' | 'unpaid' | 'out'
  title: string
  reason: string
  facts?: Facts
  qty: number
}
export type Shop = {
  revision: number
  demo: boolean
  hasBuyers?: boolean
  role: string
  shopId: string
  storeName?: string
  storeKey?: string
  voice: boolean
  today: string
  products: Product[]
  accounts: Account[]
  requests: {
    name: string
    count: number
    last: string
    item: string | null
    sharedOn: string | null
  }[]
  creditRequests?: { name: string; amount: number; date: string }[]
  buy: { id: string; name: string; qty: number; watch: boolean }[]
  insights: Insight[]
  reports: Record<Period, Report>
  history: { title: string; lines: string[]; time: string; undone: boolean }[]
  canUndo: boolean
}
export type Line = { item: string; qty: number }
export type Sale = {
  type: 'sale'
  items: Line[]
  method: 'cash' | 'upi' | 'credit'
  paid?: number
  customer?: string
  due?: string
}
type Fields = Partial<
  Pick<
    Product,
    'photo' | 'name' | 'price' | 'aliases' | 'barcode' | 'shelf' | 'unit' | 'cost' | 'qty'
  >
> & { item?: string; expiry?: string }
export type Action =
  | Sale
  | { type: 'writeoff'; item: string; qty: number }
  | ({ type: 'product' } & Fields)
  | {
      type: 'receive'
      item: string
      qty: number
      cost?: number
      expiry?: string
      supplier?: string
      paid?: number
      due?: string
    }
  | {
      type: 'payment'
      customer?: string
      supplier?: string
      amount: number
      method: 'cash' | 'upi'
    }
  | { type: 'request'; name: string; qty: number }
  | { type: 'shared'; item: string }
  | { type: 'pickup'; item: string; method: 'cash' | 'upi'; qty: number }
  | { type: 'watch'; item: string; enabled: boolean }
  | { type: 'buy'; item: string; qty: number }
  | { type: 'promise'; customer: string; due: string }
  | { type: 'credit_request'; customer: string; amount: number }
  | { type: 'resolve_credit'; customer: string }
  | { type: 'query'; topic: 'inventory'; item?: string; period: Period }
  | { type: 'undo' | 'reset' }
export type Tab = 'bill' | 'stock' | 'credit' | 'today'
export type Plan = {
  form?: {
    facts: string[]
    fields: { type: 'number' | 'text'; label: string; min?: number; max?: number; step?: number }[]
  }
  destination?: 'orders'

  receipt?: string
  insight?: ReportInsight
  route?: 'local' | 'model' | 'remembered'
  suggestion?: string
  window?: { start: string; end: string; days: number; recorded: number; includesToday: boolean }
  chart?: { unit: string; rows: { label: string; display: string; value: number | null }[] }
  context?: {
    kind: 'sales' | 'units' | 'forecast' | 'highest_profit' | 'lowest_profit' | 'stock' | 'inventory' | 'restock' | 'items_sold' | 'profit' | 'top' | 'slow' | 'unsold' | 'out' | 'bills' | 'average_bill' | 'margin' | 'units_total' | 'collected' | 'credit'
      | 'order_placed' | 'order_packed' | 'order_collected' | 'order_delivery' | 'order_queue' | 'order_ready' | 'order_to_pack' | 'order_packing'
    scope?: 'customer' | 'supplier' | 'pending'
    account?: string
    revision?: number
    view?: 'auto' | 'compare' | 'trend' | 'breakdown'
    item?: string
    period: ReportPeriod
    metric?: 'profit'
    horizon?: 1
  }
  stockRows?: { name: string; unit: string; available: number; buy: number | null; days: number; sold: number; forecast?: ForecastQuality }[]
  speech?: { text: string; lang: string; expires: number; signature: string }
  translationFallback?: boolean
  unresolved?: boolean
  original?: string
  kind: 'review' | 'answer' | 'clarify' | 'choice' | 'guide' | 'choose'
  options?: { id: string; name: string; unit: string }[]
  ticket?: string
  phrase?: string
  choiceText?: string
  field?: 'name' | 'price' | 'qty' | 'unit'
  guide?: { name?: string; price?: number; qty?: number; unit?: string; cost?: number; expiry?: string }
  privateSummary?: boolean
  cancelled?: boolean
  guided?: boolean
  choices?: (Sale | Extract<Action, { type: 'payment' }>)[]
  title: string
  lines: string[]
  token?: string
  action?: Action
  tab?: Tab | 'requests'
  period?: ReportPeriod
}
export type Draft = { id: number; version: number; sale: Sale; text: string; pendingText?: string }
export type Drawer = { active: number; next: number; drafts: Draft[] }
export const empty = (id: number): Draft => ({
  id,
  version: 0,
  sale: { type: 'sale', items: [], method: 'cash' },
  text: '',
})
export const fresh = (): Drawer => ({ active: 1, next: 2, drafts: [empty(1)] })
export const active = (drawer: Drawer) => drawer.drafts.find((d) => d.id === drawer.active)!
export const update = (drawer: Drawer, draft: Draft): Drawer => ({
  ...drawer,
  drafts: drawer.drafts.map((d) => (d.id === draft.id ? draft : d)),
})
export function next(drawer: Drawer, drop = false) {
  const drafts = drawer.drafts.filter((d) => !drop || d.id !== drawer.active)
  return { active: drawer.next, next: drawer.next + 1, drafts: [...drafts, empty(drawer.next)] }
}
export const visible = (d: Draft) => Boolean(d.text || d.sale.items.length || d.pendingText)
export function changeQty(sale: Sale, id: string, qty: number): Sale {
  const items = sale.items.slice()
  const index = items.findIndex((line) => line.item === id)
  if (index < 0) items.push({ item: id, qty })
  else if (qty === 0) items.splice(index, 1)
  else items[index] = { item: id, qty }
  return { ...sale, items }
}
export function total(sale: Sale, products: Product[]) {
  return (
    sale.items.reduce(
      (sum, line) =>
        sum + Math.round(Math.round(line.qty * 1000) * Math.round((products.find((p) => p.id === line.item)?.price ?? 0) * 100) / 1000),
      0,
    ) / 100
  )
}
export const money = (value: number) =>
  '₹' + value.toLocaleString('en-IN', { maximumFractionDigits: 2 })
export const formatDate = (date: string) =>
  new Date(date.slice(0, 10) + 'T12:00:00+05:30').toLocaleDateString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })

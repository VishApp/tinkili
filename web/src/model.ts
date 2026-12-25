export type Period = 'day' | 'week' | 'month'
export type Product = {
  id: string
  name: string
  unit: string
  price: number
  cost: number
  costKnown: boolean
  qty: number
  aliases: string[]
  barcode: string
  shelf: string
  batches: { qty: number; expiry: string | null }[]
  suggested: number
  reason: string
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
  credit: number
  collected: number
  sales: number
  top: Rank
  slow: Rank
}
type Insight = {
  id: string
  kind: 'restock' | 'slow' | 'expiry' | 'demand' | 'unpaid' | 'out'
  title: string
  reason: string
  qty: number
}
export type Shop = {
  revision: number
  demo: boolean
  role: string
  shopId: string
  voice: boolean
  today: string
  products: Product[]
  accounts: Account[]
  requests: { name: string; count: number; last: string }[]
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
  Pick<Product, 'name' | 'price' | 'aliases' | 'barcode' | 'shelf' | 'unit' | 'cost' | 'qty'>
> & { item?: string; expiry?: string }
export type Action =
  | Sale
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
  | { type: 'payment'; customer?: string; supplier?: string; amount: number; method: 'cash' | 'upi' }
  | { type: 'request'; name: string; qty: number }
  | { type: 'watch'; item: string; enabled: boolean }
  | { type: 'buy'; item: string; qty: number }
  | { type: 'promise'; customer: string; due: string }
  | { type: 'credit_request'; customer: string; amount: number }
  | { type: 'resolve_credit'; customer: string }
  | { type: 'undo' | 'reset' }
export type Tab = 'bill' | 'stock' | 'credit' | 'today'
export type Plan = {
  original?: string
  kind: 'review' | 'answer' | 'clarify'
  title: string
  lines: string[]
  token?: string
  action?: Action
  tab?: Tab
  period?: Period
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
        sum + line.qty * Math.round((products.find((p) => p.id === line.item)?.price ?? 0) * 100),
      0,
    ) / 100
  )
}
export const money = (value: number) => '₹' + value.toLocaleString('en-IN', { maximumFractionDigits: 2 })
export const formatDate = (date: string) =>
  new Date(date.slice(0, 10) + 'T12:00:00+05:30').toLocaleDateString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })

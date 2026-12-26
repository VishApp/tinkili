import type { Goods } from './orders'
import type { Line } from './model'
import { groceries } from './groceries.ts'

export type Wanted = Line & { name: string; unit: string }
export type Listing = {
  key: string
  name: string
  sessionId: string
  products: Goods[]
  active: number
  lastPickup?: { at: string; items: Wanted[] }
}
export type Match = { shop: Listing; items: Wanted[]; total: number }
export type Visit = { mode: 'basket' | 'tracking'; offer?: Match; draftKey?: string }
export type Comparison = { items: Wanted[]; stores: Listing[] }

export function identity(p: Goods | Wanted) {
  return JSON.stringify(['id' in p ? p.id : p.item, p.name, p.unit])
}
export function wanted(p: Goods, qty = 1): Wanted {
  return { item: p.id, name: p.name, unit: p.unit, qty }
}
export function lookup(products: Goods[], row: Wanted) {
  return products.find((p) => p.id === row.item && p.name === row.name && p.unit === row.unit)
}
export function subtotal(products: Goods[], items: Wanted[]) {
  let paise = 0
  if (!items.length || items.length > 25) return
  const seen = new Set<string>()
  for (const row of items) {
    const p = lookup(products, row)
    if (
      !p ||
      seen.has(row.item) ||
      !Number.isSafeInteger(row.qty) ||
      row.qty < 1 ||
      p.qty < row.qty
    )
      return
    paise += Math.round(p.price * 100) * row.qty
    seen.add(row.item)
  }
  return paise / 100
}
export function compare(shops: Listing[], items: Wanted[]): Match[] {
  return shops
    .flatMap((shop) => {
      const total = subtotal(shop.products, items)
      return total === undefined ? [] : [{ shop, items, total }]
    })
    .sort((a, b) => a.total - b.total)
}
export function shelf(shops: Listing[]) {
  const result = new Map<string, { shop: Listing; product: Goods }>()
  for (const shop of shops)
    for (const product of shop.products) {
      const key = identity(product)
      const old = result.get(key)?.product
      if (product.qty && (!old || old.price > product.price)) result.set(key, { shop, product })
    }
  const rank = (p: Goods) => {
    const index = groceries.findIndex(([id, name]) => p.id === id && p.name === name)
    return index === -1 ? groceries.length : index
  }
  return [...result.values()].sort((a, b) => rank(a.product) - rank(b.product))
}
export function suggestion(shops: Listing[]) {
  const history = shops
    .filter((s) => s.lastPickup)
    .sort((a, b) => b.lastPickup!.at.localeCompare(a.lastPickup!.at))
  for (const shop of history) {
    const match = compare([shop], shop.lastPickup!.items)[0]
    if (match) return { match, repeat: true }
  }
  const basics = [
    { item: 'milk', name: 'Milk', unit: 'pack', qty: 2 },
    { item: 'bread', name: 'Bread', unit: 'loaf', qty: 1 },
  ]
  const match = compare(shops, basics)[0]
  if (match) return { match, repeat: false }
}
export function basketKey(sessionId: string) {
  return 'tinkili-basket-' + sessionId
}
export function restoreBasket(sessionId: string): Line[] {
  try {
    const lines: Line[] = JSON.parse(sessionStorage.getItem(basketKey(sessionId)) || '[]')
    return Array.isArray(lines) &&
      lines.every((l) => typeof l.item === 'string' && Number.isSafeInteger(l.qty) && l.qty > 0)
      ? lines
      : []
  } catch {
    return []
  }
}
export function sameBasket(lines: Line[], items: Line[]) {
  return (
    lines.length === items.length &&
    items.every(({ item, qty }) => lines.some((l) => l.item === item && l.qty === qty))
  )
}
export function changed(offer: Match, sessionId: string, products: Goods[]) {
  return (
    sessionId !== offer.shop.sessionId ||
    subtotal(products, offer.items) !== offer.total ||
    offer.items.some(
      (row) => lookup(offer.shop.products, row)?.price !== lookup(products, row)?.price,
    )
  )
}

export function combine(rows: Wanted[], added: Wanted[]) {
  const all = new Map(rows.map((row) => [identity(row), row]))
  for (const row of added) {
    const key = identity(row)
    const qty = (all.get(key)?.qty ?? 0) + row.qty
    if (qty > 1000000) return
    all.set(key, { ...row, qty })
  }
  if (all.size <= 25) return [...all.values()]
}
export function readList(key: string): Wanted[] {
  try {
    const items: Wanted[] = JSON.parse(sessionStorage.getItem(key) ?? '[]')
    if (
      Array.isArray(items) &&
      items.length <= 25 &&
      items.every(
        (row) =>
          [row.name, row.item, row.unit].every((s) => typeof s === 'string') &&
          Number.isSafeInteger(row.qty) &&
          row.qty > 0 &&
          row.qty <= 1000000,
      )
    )
      return items
  } catch {}
  return []
}

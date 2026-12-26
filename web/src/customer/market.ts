import type { Line, Goods, Listing, Wanted } from '../shared/model'

export type Match = { shop: Listing; items: Wanted[]; total: number }
export type Visit = {
  mode: 'basket' | 'tracking'
  offer?: Match
  draftKey?: string
  wording?: string
}
export type Comparison = {
  items: Wanted[]
  stores: Listing[]
  wording?: Record<string, string>
}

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
  const result = new Map<string, { shop: Listing; product: Goods; shops: number }>()
  for (const shop of shops)
    for (const product of shop.products) {
      if (!product.qty) continue
      const key = identity(product)
      const best = result.get(key)
      if (best && best.product.price <= product.price) best.shops++
      else result.set(key, { shop, product, shops: (best?.shops ?? 0) + 1 })
    }
  return [...result.values()].sort((a, b) => b.shops - a.shops)
}
export function suggestion(shops: Listing[]) {
  const history = shops
    .filter((s) => s.lastPickup)
    .sort((a, b) => b.lastPickup!.at.localeCompare(a.lastPickup!.at))
  for (const shop of history) {
    const match = compare([shop], shop.lastPickup!.items)[0]
    if (match) return { match, repeat: true }
  }
  const ranked = shelf(shops)
  const available = shops.map((shop) => new Set(shop.products.filter((p) => p.qty).map(identity)))
  for (const { product } of ranked) {
    const sellers = available.filter((stock) => stock.size > 1 && stock.has(identity(product)))
    if (!sellers.length) continue
    const other = ranked.find(
      (row) =>
        row.product.id !== product.id && sellers.some((stock) => stock.has(identity(row.product))),
    )
    if (!other) continue
    const match = compare(shops, [wanted(product), wanted(other.product)])[0]
    if (match) return { match, repeat: false }
  }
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

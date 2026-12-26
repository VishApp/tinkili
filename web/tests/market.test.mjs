import test from 'node:test'
import assert from 'node:assert/strict'
import { comparisonText } from '../src/customer/discovery.ts'
import {
  combine,
  compare,
  suggestion,
  shelf,
  changed,
  wanted,
  sameBasket,
} from '../src/customer/market.ts'
const milk = { id: 'milk', name: 'Milk', unit: 'pack', price: 28, qty: 4 }
const bread = { id: 'bread', name: 'Bread', unit: 'loaf', price: 40, qty: 5 }
const a = { sessionId: 'aa', key: 'lakshmi', products: [milk, bread] }
const b = {
  sessionId: 'bb',
  key: 'daily',
  products: [
    { ...milk, price: 26 },
    { ...bread, price: 42 },
  ],
}
const cart = [wanted(milk, 2), wanted(bread)]
test('only complete baskets match and the cheapest full basket comes first', () => {
  assert.deepEqual(
    compare([a, b], cart).map((o) => [o.shop.key, o.total]),
    [
      ['daily', 94],
      ['lakshmi', 96],
    ],
  )
  assert.deepEqual(compare([a, b], [wanted(milk, 5)]), [])
  assert.deepEqual(compare([a, b], [wanted(milk), wanted(milk)]), [])
  for (const patch of [{ unit: 'bottle' }, { name: 'Milk powder' }, { id: 'bottle' }, { qty: 1 }]) {
    assert.deepEqual(compare([{ ...a, products: [{ ...milk, ...patch }, bread] }], cart), [])
  }
  assert.equal(shelf([a, b])[0].shop.key, 'daily')
  assert.equal(shelf([{ ...b, products: [{ ...milk, qty: 0 }] }]).length, 0)
})
test('re-check the session, prices and stock, even if the total is unchanged', () => {
  const quote = compare([a], cart)[0]
  assert(!changed(quote, 'aa', a.products))
  assert(changed(quote, 'bb', a.products))
  assert(changed(quote, 'aa', [{ ...milk, qty: 1 }, bread]))
  assert(
    changed(quote, 'aa', [
      { ...milk, price: 29 },
      { ...bread, price: 38 },
    ]),
  )
  assert(sameBasket(cart, cart.slice().reverse()))
  assert(!sameBasket(cart, [wanted(milk)]))
  const scaled = {
    ...a,
    products: [
      { ...milk, price: 12.35 },
      { ...bread, price: 1.99 },
    ],
  }
  assert.equal(compare([scaled], cart)[0].total, 26.69)
})
test('only completed and currently available orders can power Buy again', () => {
  assert(!suggestion([a, b]).repeat)
  const previous = { ...a, lastPickup: { at: '2026-12-26', items: [wanted(bread, 2)] } }
  assert.equal(suggestion([previous, b]).match.total, 80)
  assert(suggestion([previous, b]).repeat)
  assert(!suggestion([{ ...previous, products: [] }, b]).repeat)
  assert.equal(suggestion([]), undefined)
})

test('explicit comparisons and additions preserve the list without treating questions as orders', () => {
  assert.equal(comparisonText('compare 2 milk and 1 bread'), '2 milk and 1 bread')
  assert.equal(comparisonText('Which shop has 1 loaf of bread?'), '1 loaf of bread')
  assert.equal(comparisonText('find me nearby shops?'), '')
  assert.equal(comparisonText('what is the price of 2 milk?'), '')
  assert.deepEqual(combine([wanted(milk, 2)], [wanted(bread)]), cart)
  assert.deepEqual(combine(cart, [wanted(milk)]), [wanted(milk, 3), wanted(bread)])
  assert.equal(
    combine(
      Array.from({ length: 25 }, (_, i) => wanted({ ...milk, id: String(i) })),
      [wanted(bread)],
    ),
    undefined,
  )
})

test('discovery ranks available products and suggests a pair a single shop can supply', () => {
  const fruit = { id: 'plum', name: 'Plum', unit: 'piece', price: 20, qty: 8 }
  const spice = { id: 'leaf', name: 'Mint', unit: 'bunch', price: 5, qty: 1 }
  const local = { sessionId: 'x', key: 'x', products: [spice, fruit] }
  const other = { sessionId: 'y', key: 'y', products: [{ ...fruit, price: 10 }] }
  assert.equal(shelf([local, other])[0].product.price, 10)
  const pick = suggestion([other, local])
  assert.equal(pick.match.shop, local)
  assert.deepEqual(pick.match.items, [wanted(fruit), wanted(spice)])
  assert.equal(pick.match.total, 25)
  assert.equal(suggestion([other]), undefined)
})

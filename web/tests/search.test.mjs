import test from 'node:test'
import assert from 'node:assert/strict'
import { localeOptions } from '../src/shared/languages.ts'
import { groceries } from '../src/shared/groceries.ts'
import { shopText } from '../src/shared/shopText.ts'
import { isStores, listRequest, matches, sameName } from '../src/customer/discovery.ts'

const inventory = groceries.map(([id, name]) => ({ id, name }))
test('the names shown in each language search the same groceries', () => {
  for (const locale of localeOptions) {
    const t = shopText(locale.id)
    assert(isStores(t('Nearby stores')), locale.id)
    for (const item of inventory) {
      const query = t(item.name)
      assert(matches(inventory, query).includes(item), locale.id + ' ' + query)
      assert(!listRequest(query), locale.id + ' ' + query)
    }
  }
  assert.deepEqual(
    matches(inventory, 'milk').map((item) => item.name),
    ['Milk'],
  )
  assert.deepEqual(matches([{ id: 'milk', name: 'Flour' }], 'milk'), [])
  assert.deepEqual(
    matches(inventory, 'What is the price of milk?').map((item) => item.id),
    ['milk'],
  )
  assert.deepEqual(
    matches(inventory, '2 milk and 1 bread').map((item) => item.id),
    ['milk', 'bread'],
  )
})
test('store and price questions never become a shopping list', () => {
  for (const q of [
    'Can you find me like good nearby stores?',
    'കടകൾ അടുത്തുണ്ടോ?',
    'दुकान',
    'stores',
    'shops near me',
  ]) {
    assert.equal(isStores(q), true, q)
    assert.equal(listRequest(q), false, q)
    assert.equal(sameName('Lakshmi Stores', q), false, q)
  }
  for (const q of [
    'what is the price of 2 milk',
    'പാൽ ഉണ്ടോ?',
    'Coconut oil 500ml',
    'Shampoo 200 ml',
    '2 பால் கிடைக்குமா',
    'दूध का दाम',
    'do you have bread?',
  ])
    assert(!listRequest(q), q)
  for (const q of ['2 milk and 1 bread', '1 dozen bananas', 'एक ब्रेड', 'ഒരു പാൽ', '2 kg tomatoes'])
    assert(listRequest(q), q)
})

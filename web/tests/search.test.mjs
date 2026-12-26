import test from 'node:test'
import assert from 'node:assert/strict'
import { localeOptions } from '../src/shared/languages.ts'
import { groceries } from '../src/shared/groceries.ts'
import { shopText } from '../src/shared/shopText.ts'
import {
  customerView,
  isStores,
  listRequest,
  matches,
  requestedCount,
  sameName,
} from '../src/customer/discovery.ts'

const inventory = groceries.map(([id, name]) => ({
  id,
  name,
  labels: localeOptions.map((locale) => shopText(locale.id)(name)),
}))
test('the names shown in each language search the same groceries', () => {
  for (const locale of localeOptions) {
    const t = shopText(locale.id)
    assert(isStores(t('Nearby stores')), locale.id)
    for (const item of inventory) {
      const query = t(item.name)
      assert(matches(inventory, query).includes(item), locale.id + ' ' + query)
      assert(!listRequest(query, inventory), locale.id + ' ' + query)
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

test('prices, history, dates, negations and edits never turn into additions', () => {
  for (const text of [
    'What do two milk packets cost?',
    'Do you carry milk',
    'Do you sell 3 packets of milk',
    'Do not add 2 milk',
    'Don’t buy 2 bread',
    'Sold 2 milk',
    'Remove 1 milk from my basket',
    'Change 2 milk to 1',
    '2 milk or 1 bread',
    'Milk on 26/12',
    '2 milk tomorrow',
    'Pay for 2 milk',
    'Confirm order 1234',
    'I want 2 eggs from Nila Bakery',
    'ദയവായി രണ്ട് പാൽ വേണ്ട',
    'दो दूध नहीं चाहिए',
    '2 दूध का दाम',
    '2 பால் வேண்டாம்',
    '2 ಹಾಲು ಬೇಡ',
    '2 milk from Daily Mart',
  ])
    assert.equal(listRequest(text), false, text)
  for (const text of [
    'Can I have 2 milk?',
    'Could you please add 2 milk to the basket?',
    'Order two packets of milk',
    'Add a loaf of bread',
    'എനിക്ക് രണ്ട് കിലോ അരി വേണം',
    'मुझे २ किलो चावल चाहिए',
    'mujhe do doodh aur ek bread de do',
  ])
    assert.equal(listRequest(text), true, text)
  assert.equal(customerView('What is in my cart?'), 'basket')
  assert.equal(customerView('Remove 2 milk from my basket'), 'basket')
  assert.equal(customerView('Where is my order?'), 'tracking')
  assert.equal(customerView('എന്റെ ഓർഡറുകൾ'), 'tracking')
  assert.equal(customerView('मेरे ऑर्डर दिखाओ'), 'tracking')
  assert.equal(customerView('add 2 milk to my cart'), undefined)
})

test('specific product names and pack sizes beat shorter overlapping labels', () => {
  const milk = { id: 'milk', name: 'Milk', unit: 'pack', labels: ['പാൽ', 'दूध'] }
  const small = { id: 'small', name: 'Milk 500ml', unit: 'pack' }
  const big = { id: 'big', name: 'Milk 1L', unit: 'pack' }
  assert.deepEqual(matches([milk], 'do you have milk buns?'), [])
  assert.deepEqual(
    matches(inventory, 'how much for milk buns?').map((p) => p.id),
    ['bun'],
  )
  assert.deepEqual(
    matches(inventory, 'milk buns and milk').map((p) => p.id),
    ['milk', 'bun'],
  )
  assert.deepEqual(matches([milk, small, big], 'milk 500 ml'), [small])
  assert.deepEqual(matches([milk, small, big], 'do you have 1L milk?'), [big])
  assert.deepEqual(matches([milk, small], 'milk 1L'), [])
  const bread = { id: 'bread', name: 'Bread', unit: 'loaf' }
  for (const query of [
    'Do you have 1L milk and bread?',
    'Do you have 1 litre milk and bread?',
    'bread and 1 liter of milk',
    'milk 1 litre and bread',
    'bread, 1L milk',
  ]) {
    assert.deepEqual(matches([milk, bread], query), [bread], query)
    assert.deepEqual(matches([milk, small, big, bread], query), [big, bread], query)
  }
  assert.deepEqual(matches([small, big], 'milk'), [small, big])
  assert.equal(requestedCount('What is the price of 2 milk?', milk), 2)
  assert.equal(requestedCount('Do you have 3 packs of milk?', milk), 3)
  assert.equal(requestedCount('Do you have eight milk packets?', milk), 8)
  assert.equal(requestedCount('രണ്ട് പാൽ ഉണ്ടോ?', milk), 2)
  assert.equal(requestedCount('४ पैकेट दूध का दाम?', milk), 4)
  assert.equal(requestedCount('Do you have 3 boxes of milk?', milk), undefined)
  assert.equal(requestedCount('Do you have 500 ml milk?', small), undefined)
  assert.equal(requestedCount('How much is 2.5 milk?', milk), undefined)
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

test('catalogue labels follow each listing without applying aliases from a different shop', () => {
  const a = { id: 'same', name: 'Hillside Plum', unit: 'piece', labels: ['Nilgiri stonefruit'] }
  const b = { id: 'same', name: 'Hillside Pear', unit: 'piece' }
  const c = { id: 'custom', name: 'Hillside Plum Spread', unit: 'jar' }
  assert.deepEqual(matches([a, b], 'Do you have Nilgiri stonefruit?'), [a])
  assert.deepEqual(matches([b], 'Nilgiri stonefruit'), [])
  assert.deepEqual(matches([a, b, c], 'Hillside Plum Spread'), [c])
  assert.deepEqual(matches([a], 'Hillside Plum Spread'), [])
  assert.equal(requestedCount('How much for 4 Nilgiri stonefruit?', a), 4)
  const numbered = { id: 'custom2', name: 'Visiting Card 100 Pro', unit: 'box' }
  assert.equal(listRequest(numbered.name, [numbered]), false)
  assert.equal(listRequest('2 ' + numbered.name, [numbered]), true)
  assert.equal(listRequest('I need 2 jars from A New Storefront'), false)
  assert(sameName('A New Storefront', 'Show me A New Storefront'))
})

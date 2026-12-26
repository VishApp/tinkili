import assert from 'node:assert/strict'
import test from 'node:test'
import { localeOptions } from '../src/shared/languages.ts'
import { shopText } from '../src/shared/shopText.ts'

const orderFilters = ['All', 'Active', 'Past']
const labels = [
  ...orderFilters,
  'Estimate',
  'No data',
  'Online',
  'Plan restock',
  'Spoken replies',
  'days',
  'Buy again',
  'Add all',
  'Shop by item',
  'Compare shops',
  'Your list',
  'Add items',
  'Lowest total',
  'No shop has the full list in stock.',
  'From',
  'Save store',
  'Saved stores',
  'No saved stores',
  'Remove from saved stores',
  'Replace basket?',
  'Replace',
  'Keep basket',
  'Check your list',
  'Prices or availability changed. Review your list.',
  'Add to list',
  'Everyday picks',
  'Shopping list',
]

test('market actions, prices and safeguards have copy in every display language', () => {
  for (const { id, rtl } of localeOptions) {
    const t = shopText(id)
    for (const label of labels) {
      const translated = t(label)
      const context = id + ' · ' + label
      assert.ok(translated.trim(), context)
      if (id === 'en') assert.equal(translated, label)
      else assert.doesNotMatch(translated, /[a-zA-Z]/, context)
      if (rtl) assert.match(translated, /\p{Script=Arabic}/u, context)
      assert.equal(shopText(id + '-IN')(label), translated, context)
    }
    assert.notEqual(t('Keep basket'), t('Replace'), id)
    assert.notEqual(t('Save store'), t('Remove from saved stores'), id)
    assert.equal(new Set(orderFilters.map(t)).size, orderFilters.length, id)
  }
})

test('order filters cover all, ongoing and past orders in that order', () => {
  for (const [id, expected] of [
    ['ml', ['എല്ലാം', 'നിലവിലുള്ളവ', 'പഴയവ']],
    ['hi', ['सभी', 'चल रहे', 'पिछले']],
    ['ur', ['سب', 'جاری', 'پچھلے']],
  ]) {
    assert.deepEqual(orderFilters.map(shopText(id)), expected, id)
  }
})

test('Malayalam and Hindi label the basket choice and amount clearly', () => {
  for (const [id, replace, keep, from] of [
    ['ml', 'മാറ്റൂ', 'പഴയ കൂട തന്നെ മതി', 'മുതൽ'],
    ['hi', 'बदलें', 'पुरानी टोकरी रखें', 'से'],
  ]) {
    const t = shopText(id)
    assert.equal(t('Replace'), replace)
    assert.equal(t('Keep basket'), keep)
    assert.equal(t('From'), from)
  }
})

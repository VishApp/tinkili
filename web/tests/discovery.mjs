import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'

const base = process.argv[2] || 'http://127.0.0.1:8000'
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(base).hostname))
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
const page = await browser.newPage({ viewport: { width: 360, height: 740 } })
page.setDefaultTimeout(7000)
const errors = []
const basketCalls = []
const comparisons = []
page.on('pageerror', (e) => errors.push(e.message))
page.on('request', (r) => {
  if (r.method() === 'POST' && new URL(r.url()).pathname.startsWith('/api/orders'))
    errors.push('Unexpected order action during discovery')
  if (r.url().endsWith('/api/stores/list')) comparisons.push(r.headers()['x-tinkili-catalogue'])
  if (r.url().endsWith('/api/basket')) basketCalls.push(r.headers()['x-tinkili-catalogue'])
})
const btn = (name) => page.getByRole('button', { name, exact: true })
const click = (name) => btn(name).click()
const text = page.locator('textarea[name=groceries]')
async function ask(input) {
  await text.fill(input)
  await text.press('Enter')
}
async function fits() {
  assert(
    await page.evaluate(
      () =>
        document.getElementById('root').scrollWidth <= innerWidth + 1 &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  )
}
try {
  await page.goto(base)
  await click('Shop groceries')
  await btn('Lakshmi Stores').waitFor()
  assert.equal(await page.locator('.shop-tile').count(), 4)
  await ask('What is the price of 2 milk?')
  await page.getByText('2 × ₹26 = ₹52', { exact: false }).waitFor()
  await ask('Do you have 8 milk at Green Basket?')
  await page.getByText('4 left', { exact: false }).waitFor()
  assert.equal(await page.locator('.result-row').count(), 1)
  await ask('Do you have milk buns?')
  assert.deepEqual(await page.locator('.shop-summary strong').allTextContents(), ['Nila Bakery'])
  await ask('Do you have 1 litre milk and bread?')
  assert.equal(await page.locator('.result-row').count(), 3)
  assert.equal(await page.locator('.result-row').filter({ hasText: 'Milk' }).count(), 0)
  await ask('Do not add 2 milk')
  await ask('രണ്ട് പാൽ വേണ്ട')
  await ask('दो दूध नहीं चाहिए')
  assert.deepEqual(comparisons, [])
  assert.deepEqual(basketCalls, [])
  await click('Clear')
  for (const [width, height] of [
    [320, 620],
    [1280, 780],
    [390, 844],
  ]) {
    await page.setViewportSize({ width, height })
    await fits()
  }
  const near = 'Can you find me like good nearby stores?'
  await ask('stores')
  assert.equal(await page.locator('.shop-tile').count(), 4)
  await ask(near)
  await page.getByRole('link', { name: /Open Google Maps/ }).waitFor()
  assert.equal(await page.locator('[role=alert]').count(), 0)
  assert.equal(await page.locator('.shop-tile').count(), 4)
  await ask('What is the price of milk?')
  assert.deepEqual(await page.locator('.shop-summary strong').allTextContents(), [
    'Daily Mart',
    'Lakshmi Stores',
    'Green Basket',
  ])
  await click('Daily Mart')
  await btn('Add Milk').waitFor()
  assert.equal(await page.locator('.grocery').count(), 1)
  await click('Product photo · Milk')
  await page.getByRole('dialog').getByText('₹26 / pack', { exact: true }).waitFor()
  await page.keyboard.press('Escape')
  await click('Add Milk')
  await ask('Do you have eight milk packets?')
  await ask('Add 2 milk to stock')
  await ask('Pay for 2 milk')
  await ask('What is in my basket?')
  await page.locator('.cart-total').getByText('₹26').waitFor()
  await click('Edit basket')
  await ask('Where is my order?')
  await page.getByText('No pickup orders yet').waitFor()
  await click('Groceries')
  await ask(near)
  await btn('Green Basket').waitFor()
  assert.deepEqual(basketCalls, [])
  await click('Green Basket')
  await btn('Add Milk').waitFor()
  await ask('പാൽ ഉണ്ടോ?')
  await btn('Add Milk').waitFor()
  assert.equal(await page.locator('.grocery').count(), 1)
  assert.deepEqual(basketCalls, [])
  await click('All stores')
  await click('Daily Mart')
  await btn('Add one Milk').waitFor()
  await click('All stores')
  await ask('2 milk and 1 bread')
  await page.locator('.offer').first().waitFor()
  assert.deepEqual(await page.locator('.offer > b').allTextContents(), ['₹94', '₹96'])
  assert.deepEqual(await page.locator('.offer .shop-summary strong').allTextContents(), [
    'Daily Mart',
    'Lakshmi Stores',
  ])
  assert.deepEqual(comparisons, [undefined])
  await click('Add one Bread')
  assert.deepEqual(await page.locator('.offer > b').allTextContents(), ['₹136', '₹136'])
  await click('Remove one Bread')
  await click('Lakshmi Stores')
  await btn('Review pickup').waitFor()
  assert.deepEqual(basketCalls, [])
  assert.deepEqual(comparisons, [undefined])
  await page.getByText('₹96', { exact: true }).waitFor()
  await click('Edit basket')
  await ask('2 milk and 1 bread')
  const review = page.getByRole('dialog', { name: 'Review changes' })
  await review.getByText('2 → 4').waitFor()
  await review.getByRole('button', { name: 'Cancel' }).click()
  await click('Basket 3')
  await page.locator('.cart-total').getByText('₹96').waitFor()
  await click('Edit basket')
  await ask('എനിക്ക് രണ്ട് പാലും ഒരു ബ്രെഡും തരാമോ?')
  await review.getByRole('button', { name: 'Add' }).click()
  await page.locator('.cart-total').getByText('₹192').waitFor()
  assert.deepEqual(basketCalls, [undefined, undefined])
  await click('All stores')
  await click('Language settings')
  await click('Speech language')
  await click('Speech language: Malayalam')
  await click('Done')
  await page.getByRole('heading', { name: 'Shop by item' }).waitFor()
  await click('Language settings')
  await click('Display language: Malayalam')
  await page.locator('dialog[open] footer button').click()
  await btn('Lakshmi Stores').waitFor()
  await fits()
  await page.reload()
  await btn('Lakshmi Stores').waitFor()
  assert.equal(await page.locator('html').getAttribute('lang'), 'ml-IN')
  await click('Lakshmi Stores')
  await page.getByText('പലചരക്ക്', { exact: true }).waitFor()
  await fits()
  await click('Tinkili home')
  await page.locator('.keeper-card').click()
  await page.locator('.counter[lang=ml]').waitFor()
  await click('Lakshmi Stores')
  await click('Green Basket')
  await btn('Green Basket').waitFor()
  await fits()
  assert.deepEqual(errors, [])
  console.log(
    'PASS · four stores, discovery, price comparisons, private baskets, photo zoom, speech/display separation, saved display and store selection',
  )
} finally {
  await browser.close()
}

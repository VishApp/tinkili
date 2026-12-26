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

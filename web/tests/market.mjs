import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'

const base = process.argv[2] || 'http://127.0.0.1:8000'
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(base).hostname))
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
const page = await browser.newPage({ viewport: { width: 360, height: 760 }, colorScheme: 'dark' })
const errors = []
page.on('pageerror', (err) => errors.push(err.message))
page.on('request', (r) => {
  if (r.method() === 'POST' && new URL(r.url()).pathname === '/api/orders')
    errors.push('unexpected order')
})
page.setDefaultTimeout(7000)
const btn = (name) => page.getByRole('button', { name, exact: typeof name === 'string' })
const click = (name) => btn(name).click()
const input = page.locator('textarea[name=groceries]')
const text = async (value) => {
  await input.fill(value)
  await input.press('Enter')
}
const totals = async (expected) => {
  await page.locator('.offer').first().waitFor()
  assert.deepEqual(await page.locator('.offer > b').allTextContents(), expected)
}
try {
  await page.goto(base + '/#customer')
  await btn('Lakshmi Stores').waitFor()
  assert.equal(await page.locator('.item-shelf .shelf-item').count(), 4)
  assert.equal(await page.locator('.store-grid .store-photo').count(), 4)
  assert.equal(await page.getByText('Buy again').count(), 0)
  let resume
  const delayed = new Promise((resolve) => {
    resume = resolve
  })
  await page.route(
    '**/api/stores/list',
    async (route) => {
      await delayed
      await route.continue()
    },
    { times: 1 },
  )
  const started = page.waitForRequest('**/api/stores/list')
  const cancelled = page.waitForEvent('requestfailed', (r) => r.url().endsWith('/api/stores/list'))
  await text('2 milk')
  await started
  await click('Shop groceries')
  resume()
  assert.equal(await cancelled, await started)
  await btn('Lakshmi Stores').waitFor()
  assert.equal(await page.locator('.comparison, .active-pickup').count(), 0)
  await click('Stores')
  await click('Save store · Green Basket')
  await page.reload()
  await click('Stores')
  await click('Saved stores')
  await btn('Green Basket').waitFor()
  assert.equal(await page.locator('.shop-tile').count(), 1)
  await click('Remove from saved stores · Green Basket')
  await page.getByText('No saved stores').waitFor()
  await click('Groceries')
  await page.locator('.shelf-item').first().click()
  await totals(['₹26', '₹28', '₹30'])
  await click('Add one Milk')
  await click('Add items')
  await input.fill('Bread')
  await page.locator('.shelf-item').first().click()
  await totals(['₹94', '₹96'])
  await text('1 egg')
  await page.getByText('₹103', { exact: true }).first().waitFor()
  await totals(['₹103'])
  await text('1 egg')
  const review = page.getByRole('dialog', { name: 'Review changes' })
  await review.getByText('1 → 2').waitFor()
  await review.getByRole('button', { name: 'Cancel' }).click()
  await totals(['₹103'])
  await click('Stores')
  await click('Green Basket')
  await click('All stores')
  await page.locator('.active-pickup .grow').click()
  await totals(['₹103'])
  await click('Remove one Eggs')
  await totals(['₹94', '₹96'])
  await click('Daily Mart')
  await btn('Review pickup').waitFor()
  await click('All stores')
  assert.equal(await page.locator('.active-pickup').count(), 0)
  await text('compare 1 milk and 1 bread')
  await totals(['₹68', '₹68'])
  await click('Daily Mart')
  await click('Keep basket')
  await page.locator('.cart-total').getByText('₹94').waitFor()
  await click('All stores')
  await page.locator('.active-pickup .grow').click()
  await click('Daily Mart')
  await click('Replace')
  await page.locator('.cart-total').getByText('₹68').waitFor()
  await click('All stores')
  await text('1 cake and 1 banana')
  await page.getByText('No shop has the full list in stock.').waitFor()
  assert.equal(await page.locator('.offer').count(), 0)
  await click('Remove one Bananas')
  await totals(['₹185'])
  await click('Shop groceries')
  await click('Clear')
  await text('1 milk')
  await totals(['₹26', '₹28', '₹30'])
  await page.evaluate(async () => {
    const headers = { 'Content-Type': 'application/json', 'X-Tinkili-Catalogue': 'daily' }
    const read = async (path, body) => {
      const r = await fetch('/api/' + path, {
        headers,
        method: body ? 'POST' : 'GET',
        body: body ? JSON.stringify(body) : undefined,
      })
      if (!r.ok) throw Error(path + ' ' + r.status)
      return r.json()
    }
    const { revision } = await read('shop')
    const { token } = await read('plan', {
      revision,
      action: { type: 'product', item: 'milk', price: 31 },
    })
    await read('confirm', { token })
  })
  await click('Daily Mart')
  await page.getByText('Prices or availability changed. Review your list.').waitFor()
  await click('Check your list')
  await totals(['₹28', '₹30', '₹31'])
  assert.deepEqual(errors, [])
  console.log(
    'PASS · Market products, saved stores, multi-item comparisons, draft recovery, stock gaps, basket replacement and price changes',
  )
} finally {
  await browser.close()
}

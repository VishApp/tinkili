import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'

// Opt-in only. Use a fresh local database with the real model enabled.
const origin = new URL(process.argv[2]).origin
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(origin).hostname))
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
try {
  const page = await browser.newPage({ viewport: { width: 360, height: 740 } })
  page.setDefaultTimeout(30000)
  const errors = []
  page.on('pageerror', (err) => errors.push(err.message))
  const btn = (name) => page.getByRole('button', { name, exact: true })
  const send = async (path, field, text) => {
    const response = page.waitForResponse(origin + '/api/' + path)
    await field.fill(text)
    await field.press('Enter')
    const reply = await response
    assert.equal(reply.status(), 200, await reply.text())
    return reply.json()
  }
  const ask = async (text) => {
    const field = page.locator('input[name=message]')
    if (!(await field.isVisible())) await page.locator('.type-toggle').click()
    return send('plan', field, text)
  }
  await page.goto(origin)
  await btn('Open counter').click()
  const first = await ask('Can you add 2 extra bread B1 to the stock?')
  assert.equal(first.route, 'model')
  assert.equal(first.lines[0], '6 → 8 available')
  const saved = page.waitForResponse(origin + '/api/confirm')
  await btn('Confirm').click()
  assert.equal((await saved).status(), 200)
  await page.reload()
  const next = await ask('Can you add five extra bread B1 to the stock?')
  assert.equal(next.route, 'remembered')
  assert.equal(next.lines[0], '8 → 13 available')
  await btn('Cancel').click()
  console.log('PASS · confirmed receipt, reload, fresh quantity and live inventory')
  await btn('Tinkili home').click()
  await btn('Shop groceries').click()
  await btn('Lakshmi Stores').waitFor()
  const field = page.locator('textarea[name=groceries]')
  const market = await send('stores/list', field, 'Please pop 2 bread into my basket')
  assert.ok(market.wording?.daily)
  await page.locator('.offer').filter({ hasText: 'Daily Mart' }).click()
  await btn('Review pickup').click()
  const placed = page.waitForResponse(origin + '/api/orders')
  await btn('Send order').click()
  const response = await placed
  assert.equal(response.status(), 200)
  assert.equal(response.request().postDataJSON().wording, market.wording.daily)
  await page.goto(origin + '/#customer')
  await page.reload()
  await btn('Lakshmi Stores').waitFor()
  const again = await send('stores/list', field, 'Please pop 3 bread into my basket')
  assert.equal(again.wording, undefined)
  assert.deepEqual(again.items, [{ item: 'bread', name: 'Bread', unit: 'loaf', qty: 3 }])
  await page.locator('.offer').filter({ hasText: 'Daily Mart' }).waitFor()
  assert.deepEqual(errors, [])
  console.log('PASS · comparison, selected store, submitted order, replay with new quantity')
} finally {
  await browser.close()
}

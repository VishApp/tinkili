import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'

const base = process.argv[2] || 'http://127.0.0.1:8000'
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(base).hostname))
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
try {
  const page = await browser.newPage({ viewport: { width: 360, height: 740 } })
  page.setDefaultTimeout(8000)
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  const click = (name) =>
    page.getByRole('button', { name, exact: typeof name === 'string' }).click()
  const see = (text) => page.getByText(text, { exact: true }).first().waitFor()
  // Simulate just the hosted payment modal and checkout creation. No external traffic.
  await page.addInitScript(() => {
    window.Razorpay = class {
      constructor(options) {
        window.checkoutOptions = options
      }
      open() {
        window.modalOpen = true
      }
      close() {
        window.modalOpen = false
        window.checkoutOptions.modal.ondismiss()
      }
    }
  })
  await page.route('**/api/orders?view=shopper', async (route) => {
    const response = await route.fetch()
    const board = await response.json()
    assert.equal(board.canSimulate, true, 'Use isolated local mode without payment credentials')
    await route.fulfill({ response, json: { ...board, checkoutEnabled: true, canSimulate: false } })
  })
  await page.route('**/api/orders/*/checkout', (route) =>
    route.fulfill({
      json: { id: 'order_local', keyId: 'rzp_test_fixture', amount: 2800, currency: 'INR' },
    }),
  )
  await page.goto(base)
  await click('Shop groceries')
  await click('Lakshmi Stores')
  await click('Add Milk')
  await click(/^View basket/)
  await click('Review pickup')
  await page.getByLabel('Pickup name (optional)').fill('സ്‌നേഹ')
  await click('Send order')
  await see('Order requested')
  await click('Tinkili home')
  await click('Open counter')
  await click('Orders')
  await see('സ്‌നേഹ')
  await click('Accept order')
  await see('Payment due')
  await click('Tinkili home')
  await click('Shop groceries')
  await click('Lakshmi Stores')
  await see('Payment due')
  const target = page.url()
  await click(/^Pay .*Razorpay test/)
  await page.waitForFunction(() => window.modalOpen)
  assert(
    await page.evaluate(() => !window.checkoutOptions.prefill && !window.checkoutOptions.readonly),
  )
  await page.goBack()
  await page.waitForFunction(() => !window.modalOpen)
  await see('Payment due')
  assert.equal(page.url(), target)
  await click(/^Pay .*Razorpay test/)
  await page.waitForFunction(() => window.modalOpen)
  await page.evaluate(() => {
    window.modalOpen = false
    window.checkoutOptions.modal.ondismiss()
    window.checkoutOptions.modal.ondismiss()
  })
  await page.waitForFunction(() => !history.state?.tinkiliCheckout)
  await see('Payment due')
  assert.equal(page.url(), target)
  if (process.env.ORDER_SCREENSHOT) await page.screenshot({ path: process.env.ORDER_SCREENSHOT })
  await page.reload()
  await see('Payment due')
  await click('Cancel order')
  await click('Yes, cancel')
  await see('Cancelled')
  assert.deepEqual(errors, [])
  console.log(
    'PASS · Chromium · custom Malayalam pickup name, no fixed prefill, simulated checkout Back, reopen and double-dismiss, order retained on reload, cancel',
  )
} finally {
  await browser.close()
}

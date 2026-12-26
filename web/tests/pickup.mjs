import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'

const base = process.argv[2] || 'http://127.0.0.1:8000'
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(base).hostname))
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
const errors = []
async function makePage(width = 360, height = 740) {
  const p = await browser.newPage({ viewport: { width, height } })
  p.setDefaultTimeout(9000)
  p.on('pageerror', (e) => errors.push(e.message))
  return p
}
const btn = (p, name) => p.getByRole('button', { name, exact: typeof name === 'string' })
const click = (p, name) => btn(p, name).click()
const see = (p, text) => p.getByText(text, { exact: true }).first().waitFor()
const fits = async (p) =>
  assert(
    await p.evaluate(
      () =>
        document.documentElement.scrollWidth <= innerWidth &&
        document.getElementById('root').scrollWidth <= innerWidth + 1,
    ),
  )
const clean = async (p) => {
  assert.doesNotMatch(
    await p.locator('body').innerText(),
    /Switch to (Customer|Shopkeeper)|Private demo|Your own sample shop|Sample shop|Choose a role|^Roles$/im,
  )
  assert.equal(await p.locator('.go-merchant, .role-rail, .private-note, .private-demo').count(), 0)
}
const merchant = async (p) => {
  await clean(p)
  await click(p, 'Tinkili home')
  await click(p, 'Open counter')
  await click(p, 'Orders')
  await clean(p)
}
const customer = async (p) => {
  await clean(p)
  await click(p, 'Tinkili home')
  await click(p, 'Shop groceries')
  await click(p, 'Lakshmi Stores')
  await clean(p)
}
async function checkCard(p, merchant, completed = false) {
  const card = p.locator('.order-sheet')
  const toggle = card.locator('.order-toggle')
  const details = card.locator('.order-details')
  await see(toggle, completed ? 'Picked up' : 'Order requested')
  assert.equal(await toggle.getAttribute('aria-controls'), await details.getAttribute('id'))
  assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
  assert.equal(await details.isVisible(), false)
  assert.equal(await toggle.locator('.order-total').innerText(), '₹96')
  assert.match(await toggle.locator('.order-preview').innerText(), /3 items/)
  if (!completed) {
    assert(await btn(card, merchant ? 'Accept order' : 'Cancel order').isVisible())
    assert(await btn(p, 'Past 0').isDisabled())
  }
  await toggle.press('Space')
  assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
  assert.equal(await details.locator('.packed-items .quote-row').count(), 2)
  assert.equal(await details.locator('.process').isVisible(), !merchant)
  if (completed)
    await see(
      details,
      merchant ? 'Handover complete. The sale is in Today.' : 'Your groceries have been picked up.',
    )
  await fits(p)
  await toggle.press('Enter')
  assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
  assert.equal(await details.isVisible(), false)
}
async function checkFilters(p) {
  const toggles = p.locator('.order-toggle')
  await btn(p, 'All 2').waitFor()
  assert.equal(await toggles.count(), 2)
  assert.equal(await p.locator('.order-toggle[aria-expanded=true]').count(), 0)
  await toggles.last().click()
  assert.equal(await toggles.first().getAttribute('aria-expanded'), 'false')
  assert.equal(await toggles.last().getAttribute('aria-expanded'), 'true')
  await click(p, 'Active 1')
  assert.equal(await btn(p, 'Active 1').getAttribute('aria-pressed'), 'true')
  assert.deepEqual(await p.locator('.order-title').allTextContents(), ['Order requested'])
  await click(p, 'Past 1')
  assert.deepEqual(await p.locator('.order-title').allTextContents(), ['Picked up'])
  await click(p, 'All 2')
  assert.deepEqual(await p.locator('.order-title').allTextContents(), ['Order requested', 'Picked up'])
  await fits(p)
}
const makeOrder = async (p) => {
  await click(p, 'Add Milk')
  await click(p, 'Add one Milk')
  await click(p, 'Add Bread')
  await fits(p)
  await click(p, /^View basket/)
  await click(p, 'Review pickup')
  await see(p, 'Review order')
  await see(p, '₹96')
  await click(p, 'Send order')
  await see(p, 'Order requested')
}
const pay = async (p) => {
  await see(p, 'Payment due')
  await click(p, 'Simulate payment · ₹96')
  await see(p, 'Pickup PIN')
  const pin = await p.locator('.pickup-pin b').innerText()
  assert.match(pin, /^\d{4}$/)
  return pin
}
const collect = async (p, pin) => {
  await click(p, 'Start packing')
  await click(p, 'Mark ready')
  await p.getByLabel('Pickup PIN').fill(pin === '1111' ? '2222' : '1111')
  await click(p, 'Complete pickup')
  await p.getByRole('alert').waitFor()
  await p.getByLabel('Pickup PIN').fill(pin)
  await click(p, 'Complete pickup')
  await checkCard(p, true, true)
}
const shop = (p) => p.evaluate(async () => await (await fetch('/api/shop')).json())
try {
  const demo = await makePage()
  await demo.goto(base)
  await btn(demo, 'Open counter').waitFor()
  await clean(demo)
  for (const [width, height] of [
    [360, 740],
    [1280, 800],
    [820, 1180],
    [390, 844],
    [320, 640],
  ]) {
    await demo.setViewportSize({ width, height })
    await fits(demo)
    const keeper = await btn(demo, 'Open counter').boundingBox()
    assert(
      keeper.y + keeper.height < height + 5,
      'Shopkeeper call to action below fold at ' + width,
    )
  }
  await demo.setViewportSize({ width: 360, height: 740 })
  await click(demo, 'Shop groceries')
  await click(demo, 'Lakshmi Stores')
  await makeOrder(demo)
  await checkCard(demo, false)
  await merchant(demo)
  await checkCard(demo, true)
  await click(demo, 'Accept order')
  await see(demo, 'Payment due')
  assert.equal((await shop(demo)).products.find((p) => p.id === 'milk').qty, 7)
  await customer(demo)
  const pin = await pay(demo)
  await merchant(demo)
  await collect(demo, pin)
  assert.equal((await shop(demo)).reports.day.online, 96)
  await customer(demo)
  await checkCard(demo, false, true)
  await fits(demo)
  await click(demo, 'All stores')
  await see(demo, 'Buy again')
  await click(demo, /^Add all · ₹96/)
  await btn(demo, 'Review pickup').waitFor()
  assert.equal(await demo.locator('.basket-lines .quote-row').count(), 2)
  assert.equal((await shop(demo)).reports.day.online, 96)
  await click(demo, 'Review pickup')
  await click(demo, 'Send order')
  await checkFilters(demo)
  await merchant(demo)
  await checkFilters(demo)
  await click(demo, 'Decline order')
  await click(demo, 'Yes, decline')
  await see(demo, 'Declined')
  assert(await btn(demo, 'Active 0').isDisabled())
  assert.equal((await shop(demo)).reports.day.online, 96)
  await demo.close()
  console.log(
    'PASS · collapsed cards, keyboard, filters, stock reservation, payment, PIN retry and sale',
  )

  const seller = await makePage(1280, 800)
  await seller.goto(base)
  await click(seller, 'Open counter')
  await click(seller, 'Orders')
  await click(seller, 'Connect customer')
  await seller.locator('input[aria-label="Private customer link"]').waitFor()
  const invite = await seller.locator('input[aria-label="Private customer link"]').inputValue()
  await click(seller, 'Close customer link')
  await click(seller, 'Stock')
  const buyer = await makePage(390, 844)
  const calls = []
  buyer.on('request', (r) => {
    if (r.url().startsWith(base + '/api/')) calls.push(r.url())
  })
  await buyer.goto(invite)
  await see(buyer, 'Everyday groceries')
  assert(!buyer.url().includes('join='))
  await buyer.reload()
  await see(buyer, 'Everyday groceries')
  assert.equal(await btn(buyer, 'Switch to Shopkeeper').count(), 0)
  let allow
  const pending = new Promise((resolve) => {
    allow = resolve
  })
  await buyer.route(
    '**/api/basket',
    async (route) => {
      await pending
      await route.continue()
    },
    { times: 1 },
  )
  await buyer.getByLabel('Type your shopping list').fill('1 milk and 1 bread')
  await click(buyer, 'Add shopping list')
  await click(buyer, 'Add Milk')
  allow()
  await click(buyer, 'Review pickup')
  await see(buyer, '₹96')
  await click(buyer, 'Send order')
  await see(buyer, 'Order requested')
  await seller.getByLabel('1 new order').waitFor({ timeout: 23000 })
  await click(seller, 'Orders')
  await click(seller, 'Accept order')
  await see(seller, 'Payment due')
  const otherPin = await pay(buyer)
  await click(seller, 'Refresh')
  await collect(seller, otherPin)
  await click(buyer, 'Refresh')
  await checkCard(buyer, false, true)
  assert(!calls.some((url) => url.endsWith('/api/shop') || url.includes('merchant')))
  await click(buyer, 'Leave store')
  await btn(buyer, 'Open counter').waitFor()
  assert.deepEqual(errors, [])
  console.log(
    'PASS · separate private browser, customer-only session, reload, linked orders, leave store',
  )
} finally {
  await browser.close()
}

import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'

const origin = new URL(process.argv[2]).origin
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(origin).hostname))
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
try {
  const page = await browser.newPage({ viewport: { width: 360, height: 740 } })
  page.setDefaultTimeout(30000)
  const errors = []
  const confirmations = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('request', (request) => {
    if (request.url().endsWith('/api/confirm')) confirmations.push(request.postDataJSON().token)
  })
  const main = page.getByRole('main')
  const button = (name) => page.getByRole('button', { name, exact: true })
  const input = page.locator('input[name=message]')
  const read = () => page.evaluate(async () => (await fetch('/api/shop')).json())
  const review = async (send) => {
    const response = page.waitForResponse(origin + '/api/plan')
    await send()
    const reply = await response
    const plan = await reply.json()
    assert(reply.ok(), JSON.stringify(plan))
    await main.getByRole('heading', { name: plan.title, exact: true }).waitFor()
    assert.equal(await button('Confirm').count(), Number(plan.kind === 'review'))
    assert.doesNotMatch(await main.innerText(), /new transcript|Use transcript/)
    return { ...plan, request: reply.request().postDataJSON() }
  }
  const send = async (text) => {
    if (!(await input.isVisible())) await page.locator('.type-toggle').click()
    await input.fill(text)
    await input.press('Enter')
  }
  const ask = (text) => review(() => send(text))
  await page.goto(origin + '/#shopkeeper')
  await button('Tap to speak').waitFor()
  const initial = await read()
  const packets = await ask(
    'Can you add eggs to the stock, like 2 extra packets in the eggs, and with expiry 10 days from now?',
  )
  assert.equal(packets.kind, 'guide')
  assert(packets.receipt)
  assert.equal(packets.request.receipt, undefined)
  assert.equal(await button('Confirm').count(), 0)
  const eggs = await ask('6 eggs per packet')
  const expiry = new Date(initial.today + 'T00:00:00Z')
  expiry.setUTCDate(expiry.getUTCDate() + 10)
  assert.equal(eggs.request.receipt, packets.receipt)
  assert.equal(eggs.kind, 'review')
  assert.equal(eggs.action.type, 'receive')
  assert.equal(eggs.action.item, 'eggs')
  assert.equal(eggs.action.qty, 12)
  assert.equal(eggs.action.expiry, expiry.toISOString().slice(0, 10))
  const discardEggs = page.waitForResponse(origin + '/api/discard')
  await button('Cancel').click()
  assert.equal((await discardEggs).status(), 200)
  const afterEggs = await read()
  assert.equal(afterEggs.revision, initial.revision)
  assert.deepEqual(afterEggs.products, initial.products)
  assert.deepEqual(confirmations, [])

  assert.deepEqual(errors, [])
  console.log('PASS pack clarification, dated review and cancellation without stock mutation')
} finally { await browser.close() }

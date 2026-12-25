import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'

const base = process.argv[2] || 'http://127.0.0.1:8000'
assert(
  ['localhost', '127.0.0.1', '[::1]'].includes(new URL(base).hostname),
  'Run against a local test shop',
)
const browser = await chromium.launch(existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' })
try {
  const page = await browser.newPage({ viewport: { width: 360, height: 740 } })
  page.setDefaultTimeout(4000)
  const errors = []
  page.on('pageerror', (err) => errors.push(err.message))
  const button = (name) => page.getByRole('button', { name, exact: typeof name === 'string' })
  const click = async (name) => button(name).click()
  const tab = async (text) => page.locator('nav button').filter({ hasText: text }).click()
  const main = page.locator('main')
  const wait = async (text) => main.getByText(text, { exact: true }).first().waitFor()
  const input = page.locator('input[name=message]')
  const send = async (value) => {
    await input.fill(value)
    await input.press('Enter')
  }
  const data = async () => page.evaluate(async () => await (await fetch('/api/shop')).json())
  const checkFrame = async () => {
    assert(
      await page.evaluate(
        () =>
          document.documentElement.scrollWidth <= innerWidth &&
          document.documentElement.scrollHeight <= innerHeight &&
          document.querySelector('.work').scrollWidth <= document.querySelector('.work').clientWidth + 1,
      ),
    )
    assert(await input.isVisible())
    assert(await page.locator('.speak').isVisible())
  }
  const confirm = async () => {
    await click('Confirm')
    await wait('Saved')
  }
  await page.goto(base)
  await wait('Stock check')
  assert((await data()).demo)
  assert.equal(await page.locator('select[name=language] option').count(), 23)
  await checkFrame()
  await click('Keep list updated')
  await confirm()
  assert.equal((await data()).buy[0].qty, 15)
  await click('Done')
  await send('Asha took 2 milk and 1 bread, ₹60 by UPI rest on credit.')
  await wait('Sale · ₹96')
  for (const height of [740, 480, 740]) {
    await page.setViewportSize({ width: 360, height })
    const buttons = await page.locator('.decision button').all()
    assert.equal(buttons.length, 2)
    const nav = await page.locator('.nav').boundingBox()
    for (const button of buttons) {
      const box = await button.boundingBox()
      assert(box.y + box.height <= nav.y && box.y > 0)
    }
  }
  assert(await page.locator('.sample').isVisible())
  assert.equal((await data()).products.find((x) => x.id === 'milk').qty, 9)
  await click('Edit')
  await checkFrame()
  assert.equal(await page.locator('input[list=customer]').inputValue(), 'Asha')
  await click('Next customer')
  await send('1 bread')
  await wait('Sale · ₹40')
  await click('Edit')
  await click(/Bill 2.*waiting/)
  await click(/Bill 1.*Asha/)
  await page.getByLabel('Milk quantity').fill('3')
  await wait('₹124')
  await page.locator('select[name=language]').selectOption('ml')
  await checkFrame()
  await page.reload()
  await page.locator('.counter[lang=ml]').waitFor()
  await page.locator('select[name=language]').selectOption('en')
  await tab('Bill')
  await wait('₹124')
  await send('make that 2 milk')
  await wait('Sale · ₹96')
  await confirm()
  const shop = await data()
  assert.equal(shop.products.find((p) => p.id === 'milk').qty, 7)
  assert.equal(shop.accounts.find((a) => a.name === 'Asha').balance, 176)
  assert.equal(shop.buy[0].qty, 17)
  assert.equal(shop.reports.day.revenue, 96)
  await click('Next customer')
  await click(/Bill 3.*waiting/)
  await click(/Bill 2.*Bread/)
  await wait('₹40')
  await tab('Stock')
  await click('New item')
  const fill = async (name, text) => page.locator('main form [name=' + name + ']').fill(text)
  for (const [key, value] of Object.entries({
    name: 'Butter',
    unit: '250 g',
    price: '58.5',
    cost: '50',
    qty: '8',
    aliases: 'Golden butter',
    barcode: '1023344',
    shelf: 'A1',
    expiry: '2040-06-30',
  }))
    await fill(key, value)
  await click('Review changes')
  await confirm()
  await tab('Stock')
  await click(/Butter.*A1/)
  await click('Receive stock')
  await fill('qty', '4')
  await fill('expiry', '2041-06-30')
  await click('Review changes')
  await confirm()
  assert.equal((await data()).products.find((p) => p.name === 'Butter').qty, 12)
  await tab('Credit')
  await click(/Asha.*176/)
  await fill('amount', '60')
  await click('UPI')
  await click('Review payment')
  await confirm()
  assert.equal((await data()).accounts.find((a) => a.name === 'Asha').balance, 116)
  await main.getByRole('button', { name: 'Undo', exact: true }).click()
  await confirm()
  assert.equal((await data()).accounts.find((a) => a.name === 'Asha').balance, 176)
  await tab('Credit')
  await click('I owe')
  await click(/Ravi.*450/)
  await fill('amount', '100')
  await click('Review payment')
  await confirm()
  assert.equal((await data()).accounts.find((a) => a.name === 'Ravi').balance, 350)
  await tab('Credit')
  await click('Requests')
  await fill('name', 'Mona')
  await fill('amount', '10')
  await click('Review credit request')
  await confirm()
  await tab('Credit')
  await click('Requests')
  await click('Close')
  await confirm()
  assert.equal((await data()).creditRequests.length, 0)
  await tab('Today')
  await click(/Missing items/)
  await click('Log a request')
  await fill('name', 'Blueberry jam')
  await click('Review changes')
  await confirm()
  assert((await data()).requests.find((r) => r.name === 'Blueberry jam'))
  await click('Tinkili home')
  await page.setViewportSize({ width: 1280, height: 800 })
  await checkFrame()
  await page.setViewportSize({ width: 360, height: 650 })
  await page.emulateMedia({ colorScheme: 'dark' })
  for (const lang of await page
    .locator('[name=language] option')
    .evaluateAll((options) => options.map((o) => o.value))) {
    await page.locator('select[name=language]').selectOption(lang)
    await page.locator('.counter[lang=' + lang + ']').waitFor()
    await checkFrame()
    for (const btn of await page.locator('.nav button').all()) {
      await btn.click()
      await checkFrame()
    }
    await click('Tinkili home')
  }
  await page.locator('select[name=language]').selectOption('en')
  await page.evaluate(() => navigator.serviceWorker.ready)
  const keys = await page.evaluate(
    async () =>
      await Promise.all(
        (await caches.keys())
          .filter((key) => key.startsWith('tinkili-'))
          .map(async (name) => (await (await caches.open(name)).keys()).map((url) => url.url)),
      ),
  )
  assert(keys.flat().some((url) => url.endsWith('/index.html')))
  assert(keys.flat().every((url) => !url.includes('/api/')))
  await page.context().setOffline(true)
  await send('milk price')
  await page.getByRole('alert').waitFor()
  assert.equal(await input.inputValue(), 'milk price')
  await page.context().setOffline(false)
  await input.press('Enter')
  await wait('Selling prices')
  await send('1 tea')
  await wait('Sale · ₹160')
  const initial = await data()
  let previousToken
  await page.route(
    '**/api/confirm',
    async (route) => {
      previousToken = route.request().postDataJSON().token
      const response = await route.fetch()
      assert.equal(response.status(), 200)
      await route.abort('failed')
    },
    { times: 1 },
  )
  await click('Confirm')
  await button('Retry save').waitFor()
  await page.reload()
  await button('Retry save').waitFor()
  const retryRequest = page.waitForRequest((request) => request.url().endsWith('/api/confirm'))
  await click('Retry save')
  assert.equal((await retryRequest).postDataJSON().token, previousToken)
  await wait('Saved')
  assert.equal((await data()).revision, initial.revision + 1)
  assert.deepEqual(errors, [])
  console.log(
    'PASS · Live shop, confirmations, drafts, stock, credit, suppliers, requests, 23 languages, app shell, offline retry',
  )
} finally {
  await browser.close()
}

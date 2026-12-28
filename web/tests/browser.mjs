import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { shopText } from '../src/shared/shopText.ts'

const base = process.argv[2] || 'http://127.0.0.1:8000'
assert(
  ['localhost', '127.0.0.1', '[::1]'].includes(new URL(base).hostname),
  'Run against a local test shop',
)
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
try {
  const context = await browser.newContext({ viewport: { width: 360, height: 740 } })
  const page = await context.newPage()
  page.setDefaultTimeout(4000)
  const errors = []
  page.on('pageerror', (err) => errors.push(err.message))
  const button = (name) => page.getByRole('button', { name, exact: typeof name === 'string' })
  const click = async (name) => button(name).click()
  const tab = async (text) => page.locator('nav button').filter({ hasText: text }).click()
  const main = page.locator('main')
  const wait = async (text) => main.getByText(text, { exact: true }).first().waitFor()
  const input = page.locator('input[name=message]')
  const showKeyboard = async () => {
    if (!(await input.isVisible())) await page.locator('.type-toggle').click()
  }
  const send = async (value) => {
    await showKeyboard()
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
          document.querySelector('.work').scrollWidth <=
            document.querySelector('.work').clientWidth + 1,
      ),
    )
    assert((await input.isVisible()) || (await page.locator('.type-toggle').isVisible()))
    assert(await page.locator('.speak').isVisible())
  }
  const confirm = async () => {
    await click('Confirm')
    await wait('Saved')
  }
  await page.goto(base)
  await page.getByRole('button', { name: 'Open counter', exact: true }).click()
  await page.locator('.welcome .speak').waitFor()
  assert(!(await input.isVisible()))
  assert((await data()).demo)
  await tab('Today')
  await send('Today what are the sales?')
  await wait('Today · 0 bills')
  await send('Today how many milk packet got sold')
  await wait('Milk · 0 packets sold')
  await send('Today how many meat packet got sold')
  await wait('Which product? Give one exact pack name.')
  assert.doesNotMatch(await main.innerText(), /0 bills|Milk · 0 packets sold/)
  assert.equal(await input.inputValue(), 'Today how many meat packet got sold')
  await click('Back')
  await click('Tinkili home')
  await click('Open counter')
  await page.locator('.welcome .speak').waitFor()
  await send('Today how many packets of milk we have sold?')
  await wait('Milk · 0 packets sold')
  await page.locator('.report-actions button').filter({ hasText: '7 days' }).click()
  await wait('Milk · 72 packets sold')
  await send('What should I restock for the next 30 days?')
  await main.getByText(/Milk needs about/).first().waitFor()
  await send('ഇന്ന് എന്തൊക്കെയുണ്ട് സ്റ്റോക്കിൽ? നമ്മൾ എന്താണ് റീഫിൽ ചെയ്യേണ്ടത്?')
  await wait('Stock & restock')
  const inventory = main.locator('.inventory-report tbody tr')
  assert.equal(await inventory.count(), 7)
  assert.match(await inventory.first().innerText(), /Milk.*9.*\+15/s)
  await send('What about milk?')
  await wait('Milk · 9 available.')
  assert.equal(await inventory.count(), 1)
  await click('Buy · 7 days')
  await wait('For the next 7 days, buy Milk × 75.')
  await send('ഇന്ന് എന്തൊക്കെ വിറ്റു?')
  await wait('Today · items sold')
  await send('ഇന്നത്തെ പാലിന്റെ വിൽപ്പന എത്ര?')
  await wait('Milk · 0 packets sold')
  await send('ഇനി എത്ര ബാക്കിയുണ്ട്?')
  await wait('Available stock')
  await send('How much should I restock?')
  await wait('Buy for the next two days')
  assert.doesNotMatch(await main.innerText(), /Bread ×/)
  assert.equal((await data()).revision, 0)
  await click('Back')
  let shown = 'en'
  const chooseLanguage = async (name, lang = { Malayalam: 'ml', English: 'en' }[name]) => {
    const t = shopText(shown)
    await click(t('Language settings'))
    await click(t('Display language') + ': ' + name)
    await page.getByRole('dialog').getByRole('button', { name: shopText(lang)('Done'), exact: true }).click()
    shown = lang
  }
  await click('Language settings')
  const languages = await page
    .locator('.tk-language-choice')
    .evaluateAll((options) =>
      options.map((o) => [
        o.querySelector('bdi').lang,
        o.getAttribute('aria-label').split(': ')[1],
      ]),
    )
  assert.equal(languages.length, 23)
  await click('Close language settings')
  await checkFrame()
  await tab('Stock')
  await click('Stock check')
  await click('Keep list updated')
  await confirm()
  assert.equal((await data()).buy[0].qty, 15)
  assert.equal(await button('Done').count(), 0)
  await main.locator('.save-notice').waitFor()
  await send('Asha took 2 milk and 1 bread, ₹60 by UPI rest on credit.')
  await wait('Sale · ₹96')
  await send('Today orders got packed.')
  await wait('Today · Orders packed · 0')
  assert.equal(await button('Confirm').count(), 0)
  await send("Today's orders delivered.")
  await wait('Today · Picked up · 0')
  assert.match(await main.innerText(), /Home deliveries aren’t recorded/)
  await page.locator('.decision').getByRole('button', { name: 'Orders', exact: true }).click()
  await wait('Pickup orders')
  await tab('Bill')
  await wait('₹96')
  assert.equal((await data()).revision, 1)
  const order =
    'Asha ne 2 milk packets aur ek bread liya, 60 rupaye UPI se diye, baaki udhaar likh do.'
  await send(order)
  await wait('Same items again?')
  assert.equal(await button('Confirm').count(), 0)
  await checkFrame()
  await click(/Keep this bill.*₹96/)
  await wait('Sale · ₹96')
  await send(order.replace('ek bread', '2 bread'))
  await wait('Which bill is right?')
  await click(/Use revised bill.*₹136/)
  await wait('Sale · ₹136')
  await send('make that 1 bread')
  await wait('Sale · ₹96')
  await send('Asha ne 80 UPI se diye')
  await wait('Where does ₹80 go?')
  assert.equal(await button('Confirm').count(), 0)
  await page.setViewportSize({ width: 360, height: 480 })
  await checkFrame()
  await click(/Collect against old credit/)
  await wait('Collect from Asha · ₹80')
  await click('Cancel')
  await send('Asha ne 80 UPI se diye')
  await click(/Set the amount paid on this bill/)
  await wait('Credit · ₹16')
  await send('Asha ne 60 UPI se diye')
  await click(/Set the amount paid on this bill/)
  await wait('Credit · ₹36')
  assert.equal((await data()).revision, 1)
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
  assert.equal(await page.locator('.sample,.role-rail').count(), 0)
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
  await chooseLanguage('Malayalam')
  await checkFrame()
  await page.reload()
  await page.locator('.counter[lang=ml]').waitFor()
  await chooseLanguage('English')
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
  await tab('Today')
  await main.getByRole('button', {name: 'Credit', exact: true}).click()
  await click(/Asha.*176/)
  await fill('amount', '60')
  await click('UPI')
  await click('Review payment')
  await confirm()
  assert.equal((await data()).accounts.find((a) => a.name === 'Asha').balance, 116)
  await main.getByRole('button', { name: 'Undo', exact: true }).click()
  await confirm()
  assert.equal((await data()).accounts.find((a) => a.name === 'Asha').balance, 176)
  await tab('Today')
  await main.getByRole('button', {name: 'Credit', exact: true}).click()
  await click('I owe')
  await click(/Ravi.*450/)
  await fill('amount', '100')
  await click('Review payment')
  await confirm()
  assert.equal((await data()).accounts.find((a) => a.name === 'Ravi').balance, 350)
  await tab('Today')
  await main.getByRole('button', {name: 'Credit', exact: true}).click()
  await click('Requests')
  await fill('name', 'Mona')
  await fill('amount', '10')
  await click('Review credit request')
  await confirm()
  await tab('Today')
  await main.getByRole('button', {name: 'Credit', exact: true}).click()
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
  await tab('Today')
  await click(/Missing items/)
  await main
    .locator('.request-pack')
    .filter({ hasText: 'Coconut oil 1L' })
    .getByRole('button', { name: 'Add this pack' })
    .click()
  assert.equal(await main.locator('[name=name]').inputValue(), 'Coconut oil 1L')
  await fill('price', '210')
  await fill('cost', '180')
  await fill('qty', '4')
  await click('Review changes')
  await confirm()
  assert.equal(await button('Done').count(), 0)
  await main.locator('.save-notice').waitFor()
  await send('What can I share?')
  await wait('Ready to share · Coconut oil 1L · ₹210 each')
  await click('Missing items')
  await click('Share stock update')
  await page.getByLabel('Message language').selectOption('hinglish')
  await main.getByText(/Ab available hai/).waitFor()
  await page
    .context()
    .grantPermissions(['clipboard-read', 'clipboard-write'], { origin: new URL(base).origin })
  await click('Copy message')
  await main.getByText(/Copied\. Paste it/).waitFor()
  assert.equal(
    await page.evaluate(() => navigator.clipboard.readText()),
    await main.locator('.customer-copy').textContent(),
  )
  await checkFrame()
  const prior = await data()
  assert.equal(prior.reports.day.pickups, 0)
  await click('I shared this')
  await confirm()
  assert.equal((await data()).reports.day.revenue, prior.reports.day.revenue)
  await click('Record pickup')
  await checkFrame()
  await click('Review pickup sale')
  await wait('Pickup sale · ₹210')
  await confirm()
  const pickup = await data()
  assert.equal(pickup.reports.day.revenue, prior.reports.day.revenue + 210)
  assert.equal(pickup.reports.day.pickupRevenue, 210)
  await tab('Today')
  await main.getByText(/1 pickup from updates/).waitFor()
  await checkFrame()
  await tab('Bill')
  await wait('₹40')
  await page.keyboard.press('Escape')
  await page.setViewportSize({ width: 1280, height: 800 })
  await checkFrame()
  await page.setViewportSize({ width: 360, height: 650 })
  await page.emulateMedia({ colorScheme: 'dark' })
  for (const [lang, name] of languages) {
    await chooseLanguage(name, lang)
    await page.locator('.counter[lang=' + lang + ']').waitFor()
    await checkFrame()
    for (const btn of await page.locator('.nav button').all()) {
      await btn.click()
      await checkFrame()
    }
    await page.keyboard.press('Escape')
  }
  await chooseLanguage('English')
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
  const offlineHome = await context.newPage()
  await page.context().setOffline(true)
  await offlineHome.goto(base)
  await offlineHome.getByRole('button', { name: 'Open counter', exact: true }).waitFor()
  await offlineHome.close()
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
    'PASS · Live shop, confirmations, drafts, stock, credit, suppliers, requests, sharing, pickups, 23 languages, app shell, offline retry',
  )
} finally {
  await browser.close()
}

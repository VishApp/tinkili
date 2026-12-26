import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'

const base = process.argv[2] || 'http://127.0.0.1:8000'
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(base).hostname))
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
const page = await browser.newPage({ viewport: { width: 360, height: 740 } })
page.setDefaultTimeout(9000)
const errors = []
let uploads = 0
page.on('pageerror', (err) => errors.push(err.message))
page.on('request', (req) => {
  if (req.method() === 'POST' && new URL(req.url()).pathname === '/api/photos') uploads++
})
const button = (name) => page.getByRole('button', { name, exact: typeof name === 'string' })
const click = (name) => button(name).click()
const see = (text) => page.getByText(text, { exact: true }).first().waitFor()
const field = (name) => page.locator('main form [name=' + name + ']')
const stock = () => page.locator('.nav button').filter({ hasText: 'Stock' }).click()
const item = 'Blueberry Jam'
const image = page.locator('img.tk-product-photo[alt="Blueberry Jam"]')
async function shop() {
  await click('Tinkili home')
  await click('Shop groceries')
  await click('Lakshmi Stores')
  await see('Everyday groceries')
  await page.getByRole('heading', { name: item, exact: true }).waitFor()
}
async function dimensions(img) {
  return img.evaluate(async (el) => {
    await el.decode()
    return [el.naturalWidth, el.naturalHeight]
  })
}
try {
  await page.goto(new URL('/#shopkeeper', base).href)
  await stock()
  await click('New item')
  await field('name').fill(item)
  await field('price').fill('95')
  await field('qty').fill('8')
  const png = await page.evaluate((name) => {
    const canvas = document.createElement('canvas')
    canvas.width = 1600
    canvas.height = 1000
    const c = canvas.getContext('2d')
    c.fillStyle = '#3c4e81'
    c.fillRect(0, 0, 1600, 1000)
    c.fillStyle = '#f6dbaf'
    c.fillRect(160, 250, 1280, 500)
    c.font = 'bold 95px sans-serif'
    c.fillStyle = '#1a263b'
    c.fillText(name, 240, 480)
    return canvas.toDataURL('image/png').split(',')[1]
  }, item)
  await page.getByLabel('Choose product photo').setInputFiles({
    name: 'jam.png',
    mimeType: 'image/png',
    buffer: Buffer.from(png, 'base64'),
  })
  const preview = page.getByAltText('Product preview')
  assert.deepEqual(await dimensions(preview), [1280, 800])
  await click('Improve lighting')
  assert.equal(await button('Improve lighting').getAttribute('aria-pressed'), 'true')
  assert.deepEqual(await dimensions(preview), [1280, 800])
  assert.equal(uploads, 0)
  await click('Review changes')
  await see('Add product photo')
  assert.equal(uploads, 1)
  await click('Edit')
  await field('price').fill('99')
  await click('Review changes')
  await see('Add product photo')
  await click('Confirm')
  await see('Saved')
  assert.equal(uploads, 1)
  const fetched = page.waitForResponse(
    (r) => new URL(r.url()).pathname.startsWith('/api/photos/') && r.status() === 200,
  )
  await stock()
  assert.deepEqual(await dimensions(image), [1280, 800])
  const photo = await fetched
  assert.equal(photo.headers()['content-type'], 'image/jpeg')
  const size = (await photo.body()).length
  assert(size > 0 && size <= 700 * 1024)
  await shop()
  assert.deepEqual(await dimensions(page.locator('.goods-grid').locator(image)), [1280, 800])
  await click('Tinkili home')
  await click('Open counter')
  await stock()
  await click(/Blueberry Jam/)
  await image.waitFor()
  await click('Edit')
  await click('Remove photo')
  await click('Review changes')
  await see('Remove product photo')
  await click('Confirm')
  await see('Saved')
  await stock()
  await button(/Blueberry Jam/).waitFor()
  assert.equal(await image.count(), 0)
  assert.equal(
    await page.evaluate(async (name) => {
      const state = await (await fetch('/api/shop')).json()
      return !!state.products.find((p) => p.name === name).photo
    }, item),
    false,
  )
  await shop()
  assert.equal(await image.count(), 0)
  assert.equal(uploads, 1)
  assert.deepEqual(errors, [])
  console.log(
    'Product photos passed: local preview, resize, review, edit, confirm, customer catalogue and removal.',
  )
} finally {
  await browser.close()
}

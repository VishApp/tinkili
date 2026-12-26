import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'

const base = new URL(process.argv[2])
assert(['localhost', '127.0.0.1', '[::1]'].includes(base.hostname))
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
const page = await browser.newPage({ viewport: { width: 320, height: 760 } })
const errors = []
page.on('pageerror', (err) => errors.push(err.message))
page.on('request', (req) => {
  if (req.method() !== 'GET') errors.push('Unexpected write')
})
const rules = page.getByRole('region', { name: 'Report rules' })
const button = (name) => rules.getByRole('button', { name, exact: true })
const report = () =>
  page.waitForResponse((res) => new URL(res.url()).pathname === '/api/studio/rules')
try {
  await page.goto(base.href)
  const read = report()
  await page.locator('button.directory').first().click()
  const response = await read
  assert.equal(response.status(), 200)
  assert.equal(response.request().headers()['x-tinkili-studio'], '1')
  const { rules: rows, topics } = await response.json()
  await button('Refresh rules').waitFor()
  if (rows.length) {
    const first = rows[0]
    await rules.locator('button.rule-heading').first().click()
    assert.equal(await rules.locator('code').textContent(), first.id)
    const select = rules.getByRole('combobox')
    if (first.hasItem) assert.equal(await select.count(), 0)
    const other = topics.find((t) => t !== first.topic)
    if (!first.hasItem && other) {
      await select.selectOption(other)
      await button('Correct & approve').click()
      await button('Confirm correction').waitFor()
    } else {
      await button(first.status === 'disabled' ? 'Re-enable' : 'Disable').click()
    }
    await button('Cancel').click()
    assert(await rules.evaluate((node) => node.scrollWidth === node.clientWidth))
  } else {
    await rules.getByText(/No report rules/).waitFor()
  }
  const reread = report()
  await button('Refresh rules').click()
  assert.equal((await reread).url(), response.url())
  assert.deepEqual(errors, [])
  console.log('Shop rule review and refresh checks passed')
} finally {
  await browser.close()
}

import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'

const base = new URL(process.argv[2])
assert(['localhost', '127.0.0.1', '[::1]'].includes(base.hostname))
const browser = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: 'chrome' },
)
const page = await browser.newPage()
const errors = []
page.on('pageerror', (err) => errors.push(err.message))
page.on('request', (req) => {
  if (req.method() !== 'GET') errors.push('Unexpected write')
})
const click = (name) => page.getByRole('button', { name, exact: true }).click()
const read = async (button, days) => {
  const request = page.waitForResponse(base.origin + '/api/studio/usage?days=' + days)
  await click(button)
  const response = await request
  assert.equal(response.status(), 200)
  assert.equal(response.request().headers()['x-tinkili-studio'], '1')
  const data = await response.json()
  assert.equal(data.days, days)
  await page.locator('.usage-list').waitFor()
  return data
}
async function checkWidth(width) {
  await page.setViewportSize({ width, height: 780 })
  assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth))
}
try {
  await page.goto(base.href)
  for (const days of [1, 7, 30]) {
    const data = await read(days === 1 ? 'Cost & usage' : days + ' days', days)
    const budget = page.getByRole('progressbar')
    assert.equal(Number(await budget.getAttribute('value')), data.budget.usedPaise)
    assert.equal(Number(await budget.getAttribute('max')), data.budget.dailyPaise)
    assert.equal(await page.locator('.usage-model:not(.usage-labels)').count(), data.models.length)
    assert.equal(await page.locator('.usage-entry').count(), Math.min(10, data.shops.length))
    const bars = page.locator('.usage-bars button')
    assert.equal(await bars.count(), days === 1 ? 0 : days)
    if (days > 1) {
      await bars.first().click()
      assert.equal(await bars.first().getAttribute('aria-pressed'), 'true')
    }
    for (const width of [1280, 768, 390, 320]) await checkWidth(width)
  }
  await click('Users')
  const { users } = await read('Refresh', 30)
  assert.equal(await page.locator('.usage-entry').count(), Math.min(10, users.length))
  if (users.length) {
    await page.getByRole('searchbox').fill(users[0].id)
    const match = page.locator('button.usage-row')
    assert.equal(await match.count(), 1)
    await match.click()
    await page.locator('.usage-detail').waitFor()
    await checkWidth(320)
  }
  const account = users.find((row) => row.allowance?.calls > 0)
  if (account) {
    await page.getByRole('searchbox').fill(account.id)
    const row = page.locator('button.usage-row')
    if ((await row.getAttribute('aria-expanded')) !== 'true') await row.click()
    await click('Reset AI limit')
    assert((await page.locator('.allowance').innerText()).includes(account.id))
    assert(await page.getByRole('button', { name: 'Confirm reset', exact: true }).isEnabled())
    await checkWidth(320)
    await click('Cancel')
    await page.getByRole('button', { name: 'Reset AI limit', exact: true }).waitFor()
  }
  const activity = page.waitForResponse(base.origin + '/api/studio/activity')
  await click('Agent activity')
  const { events } = await (await activity).json()
  await page.getByLabel('Filter by outcome').selectOption({ label: 'Guided step' })
  const steps = events.filter((e) => e.outcome === 'guide')
  if (steps.length) {
    await page.locator('.pill.guide').first().waitFor()
    assert.equal(await page.locator('.pill.guide').first().innerText(), 'Guided step')
  } else {
    assert.equal(await page.locator('.pill.guide').count(), 0)
  }
  await checkWidth(360)
  assert.deepEqual(errors, [])
  console.log('Studio usage, guided steps and account activity checks passed')
} finally {
  await browser.close()
}

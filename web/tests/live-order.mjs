import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { chromium } from 'playwright'

const [base, fixture] = process.argv.slice(2)
assert(
  base && fixture && existsSync(fixture),
  'Pass the local app URL and synthetic split-order WAV fixture',
)
assert(['localhost', '127.0.0.1'].includes(new URL(base).hostname))
const path = resolve(fixture)
const browser = await chromium.launch({
  channel: existsSync(chromium.executablePath()) ? undefined : 'chrome',
  args: [
    '--use-fake-device-for-media-stream',
    '--use-file-for-fake-audio-capture=' + path + '%noloop',
  ],
})
try {
  const ctx = await browser.newContext({ viewport: { width: 360, height: 740 } })
  await ctx.grantPermissions(['microphone'], { origin: base })
  const page = await ctx.newPage()
  const data = async () => page.evaluate(async () => (await fetch('/api/shop')).json())
  await page.goto(base)
  await page.getByRole('button', { name: 'Open counter', exact: true }).click()
  const button = (name) => page.getByRole('button', { name, exact: true })
  await button('Tap to speak').waitFor()
  const before = await data()
  assert(
    before.demo && before.revision === 0 && before.voice,
    'Requires a new local sample shop and enabled voice',
  )
  const transcript = page.waitForResponse((r) => r.url().endsWith('/api/voice'), { timeout: 60000 })
  const proposal = page.waitForResponse((r) => r.url().endsWith('/api/plan'), { timeout: 90000 })
  await button('Tap to speak').click()
  const response = await transcript
  const text = await response.json()
  assert.equal(response.status(), 200, JSON.stringify(text))
  console.log('Synthetic order transcript', text.text)
  const plan = await (await proposal).json()
  console.log('Review', plan.kind, plan.title, plan.lines)
  assert.equal(plan.kind, 'review')
  assert.equal(plan.action.method, 'upi')
  assert.equal(plan.action.paid, 60)
  assert.equal(plan.action.customer.toLowerCase(), 'asha')
  assert.equal(plan.title, 'Sale · ₹96')
  assert.equal((await data()).revision, 0)
  await button('Confirm').click()
  await page.getByText('Saved', { exact: true }).waitFor()
  const saved = await data()
  assert.equal(saved.revision, 1)
  assert.equal(saved.reports.day.revenue, 96)
  assert.equal(saved.reports.day.profit, 17)
  assert.equal(saved.accounts.find((a) => a.id === 'asha').balance, 176)
  assert.equal(saved.products.find((p) => p.id === 'milk').qty, 7)
  console.log('PASS · AudioWorklet → voice → review → confirmation → stock, debt and gross profit')
} finally {
  await browser.close()
}

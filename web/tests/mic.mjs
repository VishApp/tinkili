import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { mkdtemp, writeFile, rm } from 'node:fs/promises'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { wav } from '../src/shared/speech.ts'

const origin = process.argv[2] || 'http://127.0.0.1:8000'
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(origin).hostname))
const scratch = await mkdtemp(join(tmpdir(), 'tinkili-'))
const path = join(scratch, 'silence.wav')
await writeFile(path, new Uint8Array(await wav(new Float32Array(160000), 16000).arrayBuffer()))
const browser = await chromium.launch({
  channel: existsSync(chromium.executablePath()) ? undefined : 'chrome',
  args: ['--use-fake-device-for-media-stream', '--use-file-for-fake-audio-capture=' + path],
})
try {
  const page = await browser.newPage({ viewport: { width: 360, height: 740 } })
  page.setDefaultTimeout(4500)
  let sent = 0
  page.on('request', (r) => {
    if (r.url().includes('/api/voice')) sent++
  })
  if (process.env.MIC_UI_ONLY === '1') {
    console.log('UI simulation only. Override the voice capability flag and block all voice uploads.')
    await page.route('**/api/shop', async route => {
      const response = await route.fetch()
      const data = await response.json()
      assert.equal(data.demo, true)
      await route.fulfill({response, json: {...data, voice: true}})
    })
    await page.route('**/api/voice**', route => route.abort())
  }
  await page.context().grantPermissions([], { origin })
  await page.goto(origin)
  await page.getByRole('button', { name: 'Open counter', exact: true }).click()
  const mic = page.locator('.speak')
  await mic.waitFor()
  assert(
    await page.evaluate(async () => (await (await fetch('/api/shop')).json()).voice),
    'Requires configured voice. Uses only a silent device.',
  )
  const input = page.locator('[name=message]')
  assert.equal(await input.isVisible(), false)
  await page.locator('.type-toggle').click()
  await input.fill('2 milk')
  await mic.click()
  await page.getByText(/Microphone access is off/).waitFor()
  assert.equal(await input.inputValue(), '2 milk')
  await page.context().grantPermissions(['microphone'], { origin })
  await page.evaluate(() => {
    const get = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia = async (options) => {
      const stream = await get(options)
      window.activeTrack = stream.getAudioTracks()[0]
      return stream
    }
  })
  await mic.click()
  await page.getByText('Listening…').waitFor()
  await page.evaluate(() => window.activeTrack.dispatchEvent(new Event('ended')))
  await page.getByText(/Microphone disconnected/).waitFor()
  assert.equal(sent, 0)
  assert.equal(await input.inputValue(), '2 milk')
  await mic.click()
  await page.getByText('Listening…').waitFor()
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.getByRole('button', { name: 'Tap to speak' }).waitFor()
  await mic.click()
  await page.getByText('Listening…').waitFor()
  await page.waitForTimeout(350)
  await page.locator('.record-actions button').last().click()
  await page.getByText(/No speech detected/).waitFor()
  await mic.click()
  await page.getByText('Listening…').waitFor()
  await page.getByRole('button', { name: 'Cancel' }).click()
  await input.focus()
  await page.getByRole('button', { name: 'Tap to speak' }).waitFor()
  assert.equal(await input.inputValue(), '2 milk')
  await input.fill('Today what are the sales?')
  await input.press('Enter')
  await page.getByText('Today · 0 bills', { exact: true }).waitFor()
  await mic.click()
  await page.locator('.speak[aria-label="Done"]').waitFor()
  await page.waitForTimeout(350)
  await page.locator('.record-actions button').last().click()
  await page.getByRole('alert').getByText(/No speech detected/).waitFor()
  assert.doesNotMatch(await page.locator('main').innerText(), /0 bills/)
  assert.equal(await page.getByRole('button', { name: /hands.free|end conversation/i }).count(), 0)
  if (!(await input.isVisible())) await page.locator('.type-toggle').click()
  await input.fill('Who owes me money?')
  await input.press('Enter')
  await page.locator('main .review-line').filter({ hasText: /Asha/ }).waitFor()
  await mic.click()
  await page.getByText('Listening…', { exact: true }).waitFor()
  await page.locator('nav button').filter({ hasText: 'Stock' }).click()
  await page.getByRole('button', { name: 'Tap to speak' }).waitFor()
  await page.locator('.type-toggle').click()
  await input.fill('What was their name?')
  await input.press('Enter')
  await page.getByRole('heading', { name: 'Asha', exact: true }).waitFor()
  await page.getByRole('main').getByRole('button', { name: 'Back', exact: true }).click()
  await page.locator('.type-toggle').click()
  await input.fill('What is my stock?')
  const request = page.waitForRequest((r) => r.url().endsWith('/api/plan'))
  await input.press('Enter')
  assert.equal((await request).postDataJSON().context, undefined)
  assert.equal(sent, 0)
  console.log(
    'PASS · blocked permission, cancellation, silence, keyboard, mic closes on navigation, follow-up across tabs, Back clears context, no voice uploads',
  )
} finally {
  await browser.close()
  await rm(scratch, { recursive: true })
}

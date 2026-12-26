import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { chromium } from 'playwright'

const base = process.argv[2] || 'http://127.0.0.1:8000'
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(base).hostname))
// Optional 16 kHz mono speech fixture asking "What is the price of milk?".
const sample = process.argv[3] && resolve(process.argv[3])
if (sample) assert(existsSync(sample))
const browser = await chromium.launch({
  channel: sample || !existsSync(chromium.executablePath()) ? 'chrome' : undefined,
  ignoreDefaultArgs: sample
    ? ['--disable-component-update', '--disable-background-networking']
    : [],
  args: [
    '--use-fake-device-for-media-stream',
    ...(sample ? ['--use-file-for-fake-audio-capture=' + sample] : []),
  ],
})
const requests = []
const errors = []
async function open() {
  const page = await browser.newPage({
    viewport: { width: 360, height: 700 },
    permissions: ['microphone'],
  })
  page.setDefaultTimeout(7000)
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('request', (r) => {
    if (r.method() === 'POST') requests.push(new URL(r.url()).pathname)
  })
  return page
}
const button = (page, name) => page.getByRole('button', { name, exact: true })
async function settings(page) {
  await button(page, 'Language settings').click()
  await button(page, 'Speech language').click()
}
async function configure(page) {
  await settings(page)
  assert.equal(await button(page, 'Sarvam').getAttribute('aria-pressed'), 'true')
  await button(page, 'On device').click()
  await page.getByText('Choose one speech language', { exact: false }).waitFor()
  await button(page, 'Speech language: English').click()
}
try {
  const page = await open()
  await page.addInitScript(() => {
    // An old remote-only implementation must never see an audio request.
    const RemoteOnly = class {
      static async available() {
        return 'available'
      }
      start() {
        throw new Error('A remote-only engine was started')
      }
    }
    window.SpeechRecognition = window.webkitSpeechRecognition = RemoteOnly
  })
  await page.goto(base)
  await button(page, 'Open counter').click()
  await configure(page)
  await page.getByText('This browser has no local pack', { exact: false }).waitFor()
  await button(page, 'Done').click()
  await button(page, 'Tap to speak').click()
  await page.getByText('On-device speech is unavailable', { exact: false }).waitFor()
  await page.goto(base + '/#customer')
  await page.reload()
  await button(page, 'Lakshmi Stores').waitFor()
  await button(page, 'Tap to speak').click()
  await page.getByText('On-device speech is unavailable', { exact: false }).waitFor()
  await settings(page)
  assert.equal(await button(page, 'On device').getAttribute('aria-pressed'), 'true')
  await button(page, 'Sarvam').click()
  await button(page, 'Done').click()
  await page.waitForFunction(() => localStorage.getItem('tinkili-stt') === 'sarvam')
  assert.equal(requests.length, 0)
  await page.close()
  console.log(
    'PASS · Unsupported browsers keep audio local across reload, counter, discovery and explicit switch to Sarvam',
  )
  // Exercise event wiring deterministically. Only the separate sample run checks native recognition.
  for (const native of sample ? [false, true] : [false]) {
    const live = await open()
    if (!native) {
      await live.addInitScript(() => {
        const LocalEventSource = class {
          static async available(options) {
            if (!options.processLocally || options.langs[0] !== 'en-IN') throw Error('Unsafe setup')
            return 'available'
          }
          get processLocally() {
            return this.local
          }
          set processLocally(value) {
            this.local = value
          }
          start() {
            if (!this.processLocally || this.lang !== 'en-IN') throw Error('Unsafe recognition')
            this.onstart()
            setTimeout(
              () =>
                this.onresult({
                  results: [{ isFinal: true, 0: { transcript: 'What is the price of milk?' } }],
                }),
              80,
            )
          }
          abort() {
            this.onend()
          }
        }
        window.SpeechRecognition = window.webkitSpeechRecognition = LocalEventSource
      })
    }
    const source = native ? 'Native Chrome' : 'Controlled final event'
    await live.goto(base + '/#customer')
    await button(live, 'Lakshmi Stores').waitFor()
    await configure(live)
    const download = button(live, 'Download pack')
    const ready = live.getByText('Audio stays on this device', { exact: false })
    await download.or(ready).first().waitFor()
    if (await download.isVisible()) await download.click()
    await ready.waitFor({ timeout: 120000 })
    await button(live, 'Done').click()
    await button(live, 'Tap to speak').click()
    await live.waitForFunction(
      () =>
        document.querySelector('textarea[name=groceries]')?.value ||
        document.querySelector('[role=alert]'),
      null,
      { timeout: 40000 },
    )
    const text = await live.locator('textarea[name=groceries]').inputValue()
    assert.match(text, /milk/i, await live.locator('main').innerText())
    await live.locator('.result-row').first().waitFor()
    console.log(source, browser.version(), 'customer transcript', text)
    await button(live, 'Tinkili home').click()
    await button(live, 'Open counter').click()
    const plan = live.waitForRequest('**/api/plan', { timeout: 40000 })
    await button(live, 'Tap to speak').click()
    const sent = (await plan).postDataJSON()
    assert.match(sent.text, /milk/i)
    assert.equal(sent.inputLang, 'en-IN')
    console.log(source, 'counter transcript sent to /api/plan', sent.text)
    await live.locator('main h1').first().waitFor()
    await live.close()
  }
  assert(!requests.includes('/api/voice'))
  assert.deepEqual(errors, [])
  console.log('PASS · No audio uploads')
} finally {
  await browser.close()
}

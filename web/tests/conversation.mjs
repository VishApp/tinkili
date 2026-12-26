import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { mkdtemp, writeFile, rm } from 'node:fs/promises'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { chromium } from 'playwright'
import { wav } from '../src/shared/speech.ts'

const origin = new URL(process.argv[2]).origin
assert(['localhost', '127.0.0.1', '[::1]'].includes(new URL(origin).hostname))
const dir = await mkdtemp(join(tmpdir(), 'tinkili-voice-'))
const fixture = join(dir, 'mic.wav')
const audio = new Float32Array(48000)
for (let i = 0; i < 6000; i++) audio[i] = 0.3 * Math.sin(i * 0.13)
await writeFile(fixture, new Uint8Array(await wav(audio, 16000).arrayBuffer()))
const reply = Buffer.from(await wav(audio.slice(0, 9000), 16000).arrayBuffer()).toString('base64')
const browser = await chromium.launch({
  channel: existsSync(chromium.executablePath()) ? undefined : 'chrome',
  args: ['--use-fake-device-for-media-stream', '--use-file-for-fake-audio-capture=' + fixture],
})
try {
  const page = await browser.newPage({
    viewport: { width: 360, height: 740 },
    permissions: ['microphone'],
  })
  page.setDefaultTimeout(12000)
  const questions = [
    'Add a new product',
    'Curd 500 ml',
    '42 rupees and 10 packets',
    'Who owes me money?',
    'What was their name?',
    'How much?',
    'When is the due date?',
    'Who wants me the money?',
    'Customers',
    'What is my stock?',
    'Today orders got packed.',
    "Today's orders delivered.",
  ]
  const errors = []
  const plans = []
  const inputs = []
  page.on('request', (request) => {
    if (request.url().includes('/voice-start/')) errors.push('Unexpected greeting')
  })
  let requests = 0
  let plays = 0
  page.on('pageerror', (err) => errors.push(err.message))
  await page.addInitScript(() => {
    localStorage.setItem('tinkili-spoken-replies', 'on')
    window.turns = []
    const get = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia = async (opts) => {
      window.turns.push('mic')
      const stream = await get(opts)
      const track = stream.getAudioTracks()[0]
      const stop = track.stop.bind(track)
      track.stop = () => {
        window.turns.push('closed')
        stop()
      }
      return stream
    }
    const mediaPlay = HTMLMediaElement.prototype.play
    HTMLMediaElement.prototype.play = function (...args) {
      this.addEventListener('playing', () => window.turns.push('play'), { once: true })
      this.addEventListener('ended', () => window.turns.push('ended'), { once: true })
      return mediaPlay.apply(this, args)
    }
    const play = AudioBufferSourceNode.prototype.start
    AudioBufferSourceNode.prototype.start = function (...args) {
      window.turns.push('play')
      this.addEventListener('ended', () => window.turns.push('ended'))
      return play.apply(this, args)
    }
  })
  await page.route('**/api/shop', async (r) => {
    const response = await r.fetch()
    await r.fulfill({ response, json: { ...(await response.json()), voice: true } })
  })
  await page.route('**/api/voice', (r) =>
    r.fulfill({ json: { text: questions[requests++], lang: 'en-IN' } }),
  )
  await page.route('**/api/plan', async (r) => {
    inputs.push(r.request().postDataJSON())
    const response = await r.fetch()
    const plan = await response.json()
    plans.push(plan)
    if (!plan.speech?.signature) errors.push('Missing speech ticket for turn ' + plans.length)
    await r.fulfill({ response })
  })
  await page.route('**/api/listen', (r) => {
    plays++
    return r.fulfill({ json: { audio: reply } })
  })
  await page.route('**/api/confirm', (r) => {
    errors.push('Unexpected confirmation')
    return r.abort()
  })
  await page.goto(origin + '/#shopkeeper')
  const button = (name) => page.getByRole('button', { name, exact: true })
  const mic = button('Tap to speak')
  const listen = button('Listen')
  const trace = () => page.evaluate(() => window.turns)
  const expected = []
  await mic.waitFor()
  assert.equal(await page.locator('.voice-rail button').count(), 2)
  await button('Language settings').click()
  assert.equal(await button('Spoken replies').count(), 0)
  await button('Done').click()
  async function turn() {
    const index = plans.length
    const count = plays
    const response = page.waitForResponse(origin + '/api/plan')
    await mic.click()
    assert((await response).ok())
    await listen.waitFor()
    await mic.waitFor()
    assert.equal(requests, index + 1)
    assert.equal(plans.length, index + 1)
    assert.equal(plays, count, 'A question should never trigger automatic speech')
    expected.push('mic', 'closed')
    assert.deepEqual(await trace(), expected)
    assert.deepEqual(errors, [])
  }
  await turn()
  await turn()
  await turn()
  await button('Confirm').waitFor()
  assert.deepEqual(plans.map((p) => p.kind), ['guide', 'guide', 'review'])
  assert.equal(plays, 0)
  await page.getByRole('main').getByRole('button', { name: 'Cancel', exact: true }).click()

  await turn()
  await turn()
  await page.getByRole('main').getByRole('heading', { name: 'Asha', exact: true }).waitFor()
  assert.equal(plans[3].tab, 'credit')
  assert.equal(plans[3].context?.kind, 'credit')
  assert.equal(plans[3].context.scope, 'customer')
  assert.deepEqual(inputs[4].context, plans[3].context)
  assert.doesNotMatch(JSON.stringify(inputs[4].context), /Asha|₹/)
  assert.match([plans[4].title, ...plans[4].lines].join(' '), /Asha/)
  await turn()
  await turn()
  await turn()
  await turn()
  await turn()
  assert.match(plans[5].lines.join(' '), /Asha.*₹140/)
  assert.equal(plans[6].title, 'Due date')
  assert.equal(plans[7].kind, 'clarify')
  assert.equal(plans[8].context.scope, 'customer')
  assert.equal(plans[9].kind, 'answer')
  assert.equal(plans[9].tab, 'stock')
  await page.getByRole('main').getByRole('heading', { name: plans[9].title, exact: true }).waitFor()
  await turn()
  await turn()
  assert.equal(plans[10].title, 'Today · Orders packed · 0')
  assert.equal(plans[11].title, 'Today · Picked up · 0')
  assert.equal(plans[11].context.kind, 'order_delivery')
  assert.equal(plans[11].tab, undefined)
  assert.doesNotMatch(await page.locator('main').innerText(), /new transcript|Use transcript/)
  assert.equal(plays, 0)
  assert.deepEqual(inputs.map((input) => input.text), questions)
  for (let i = 0; i < 2; i++) {
    await listen.click()
    expected.push('play', 'ended')
    await page.waitForFunction((n) => window.turns.length >= n, expected.length)
    await listen.waitFor()
    assert.equal(plays, 1, 'Replaying the open answer must reuse the first audio request')
  }
  await page.waitForTimeout(800)
  assert.deepEqual(await trace(), expected, 'Playback must leave the microphone off')
  assert.equal(requests, questions.length)
  assert.deepEqual(errors, [])
  console.log('PASS · one tap per question, guided review, follow-ups, topic change, on-demand audio and replay')
} finally {
  await browser.close()
  await rm(dir, { recursive: true })
}

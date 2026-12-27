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
    if (!plan.speech?.signature && (plan.kind !== 'clarify' || plan.tab === 'credit'))
      errors.push('Missing speech ticket for turn ' + plans.length)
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
    if (plans[index].speech) await listen.waitFor()
    else await page.getByRole('heading', { name: plans[index].title, exact: true }).waitFor()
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
  assert.equal(plans[7].unresolved, true)
  assert.deepEqual(inputs[8].context, inputs[7].context, 'An unresolved question must keep the subject for its answer')
  assert.equal(plans[8].context.scope, 'customer')
  assert.equal(plans[9].kind, 'answer')
  assert.equal(plans[9].tab, 'stock')
  const heading = await page.locator('.answer-heading h1').boundingBox()
  const audio = await listen.boundingBox()
  assert(heading.x + heading.width <= audio.x && audio.width >= 44 && audio.height >= 44)
  assert.equal(await button('Done').count(), 0)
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
  const slowAudio = Promise.withResolvers()
  await page.route('**/api/listen', async (route) => {
    await slowAudio.promise
    await route.fulfill({ json: { audio: reply } })
  }, { times: 1 })
  const loading = page.waitForRequest(origin + '/api/listen')
  await listen.click()
  await loading
  await button('Cancel audio').click()
  await listen.waitFor()
  slowAudio.resolve()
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
  const main = page.getByRole('main')
  const input = page.locator('input[name=message]')
  await page.locator('.type-toggle').click()
  await input.fill('2 eggs')
  const speak = async (text) => {
    questions.push(text)
    await turn()
    assert.doesNotMatch(await main.innerText(), /new transcript|Use transcript/)
    assert.equal(await input.inputValue(), '2 eggs')
    return plans.at(-1)
  }
  assert.equal((await speak('When did milk arrive?')).kind, 'clarify')
  assert.equal((await speak('Was milk delivered?')).kind, 'clarify')
  assert.equal(plans.at(-2).unresolved, undefined)
  assert.equal(inputs.at(-1).context, undefined, 'A failed topic change must drop stale reports')
  assert.equal(inputs.at(-1).history, undefined)
  const guide = await speak('Received milk')
  assert.equal(guide.kind, 'guide')
  assert(guide.receipt)
  const received = await speak('5 packets')
  assert.equal(inputs.at(-1).receipt, guide.receipt)
  assert.equal(received.action.type, 'receive')
  assert.equal(received.action.item, 'milk')
  assert.equal(received.action.qty, 5)
  const revised = await speak('Actually 7 packets')
  assert.equal(inputs.at(-1).receipt, received.receipt)
  assert.equal(revised.action.qty, 7)
  assert.notEqual(revised.token, received.token)

  const release = Promise.withResolvers()
  await page.route('**/api/voice', async (route) => {
    await release.promise
    await route.fulfill({ json: { text: 'Actually 8 packets', lang: 'en-IN' } })
  }, { times: 1 })
  const delayed = page.waitForRequest(origin + '/api/voice')
  await mic.click()
  await page.getByText('Listening…', { exact: true }).waitFor()
  assert(await button('Confirm').isDisabled())
  await delayed
  assert.equal(await listen.count(), 0)
  assert(await button('Confirm').isDisabled())
  await main.getByRole('button', { name: 'Cancel', exact: true }).click()
  release.resolve()
  await mic.waitFor()
  assert.equal(plans.length, questions.length)
  assert.equal(await button('Confirm').count(), 0)
  assert.doesNotMatch(await main.innerText(), /new transcript|Use transcript|Receive 8/)
  assert.equal(await input.inputValue(), '2 eggs')

  await page.locator('nav button').filter({ hasText: 'Bill' }).click()
  const finishSale = Promise.withResolvers()
  await page.route('**/api/voice', async (route) => {
    await finishSale.promise
    await route.fulfill({ json: { text: '1 bread', lang: 'en-IN' } })
  }, { times: 1 })
  const late = page.waitForRequest(origin + '/api/voice')
  await mic.click()
  await late
  await button('Next customer').click()
  finishSale.resolve()
  await page.locator('.speak:enabled').waitFor()
  assert.equal(await input.inputValue(), '')
  assert.doesNotMatch(await main.innerText(), /new transcript|Use transcript|1 bread/)
  await page.getByRole('button', { name: /Bill 2.*waiting/ }).click()
  await page.getByRole('button', { name: /Bill 1.*1 bread/ }).click()
  await button('Use transcript').waitFor()
  assert.equal(await input.inputValue(), '2 eggs')
  assert.equal(plans.length, questions.length)
  assert.equal(plays, 1)
  assert.deepEqual(errors, [])
  console.log('PASS · one tap per question, guided review, follow-ups, topic change, on-demand audio, isolated stock correction and cancellation')
} finally {
  await browser.close()
  await rm(dir, { recursive: true })
}

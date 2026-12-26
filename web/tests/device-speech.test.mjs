import test from 'node:test'
import assert from 'node:assert/strict'
import { devicePack, listen, installDevicePack } from '../src/shared/deviceSpeech.ts'

function fixture(t) {
  const events = []
  let mic
  class LocalSpeech {
    static status = 'available'
    static async available(options) {
      assert.deepEqual(options, { langs: ['en-IN'], processLocally: true })
      return this.status
    }
    static async install(options) {
      assert.deepEqual(options, { langs: ['en-IN'], processLocally: true })
      this.status = 'available'
      return true
    }
    get processLocally() {
      return this.local
    }
    set processLocally(value) {
      this.local = value
    }
    start() {
      assert.equal(this.processLocally, true)
      assert.equal(this.lang, 'en-IN')
      assert.equal(this.interimResults, false)
      mic = this
      this.onstart()
    }
    stop() {
      events.push('finish')
    }
    abort() {
      this.onend?.()
    }
    result(text, isFinal = true) {
      this.onresult({ results: [{ isFinal, 0: { transcript: text } }] })
    }
  }
  globalThis.window = {
    isSecureContext: true,
    SpeechRecognition: LocalSpeech,
    setTimeout,
    clearTimeout,
  }
  t.after(() => {
    delete globalThis.window
  })
  const start = () =>
    listen(
      true,
      'en',
      () => events.push('started'),
      (data) => events.push(data),
      (e) => events.push(e.message),
    )
  return { LocalSpeech, start, events, current: () => mic }
}
const next = () => new Promise((resolve) => setImmediate(resolve))

test('local recognition accepts one final transcript and ignores interim, duplicate and end events', async (t) => {
  const { start, current, events } = fixture(t)
  const finish = start()
  await next()
  current().result('partial', false)
  finish(true)
  finish(true)
  current().result('  Shop  ')
  current().result('duplicate')
  current().onend()
  assert.deepEqual(events, ['started', 'finish', { text: 'Shop', lang: 'en-IN' }])
})
test('cancelling pending setup or an active microphone suppresses late transcripts', async (t) => {
  const { start, current, events } = fixture(t)
  start()()
  await next()
  assert.equal(current(), undefined)
  const stop = start()
  await next()
  stop()
  current().result('late')
  current().onerror({ error: 'aborted' })
  assert.deepEqual(events, ['started'])
})
test('local speech requires an explicit language and setup, handles microphone denial and recovers', async (t) => {
  const { LocalSpeech, start, current, events } = fixture(t)
  assert.equal(await devicePack('auto'), 'unavailable')
  LocalSpeech.status = 'downloadable'
  start()
  await next()
  assert.equal(current(), undefined)
  assert.match(events.pop(), /unavailable/)
  assert.equal(await installDevicePack('en'), true)
  start()
  await next()
  current().onerror({ error: 'not-allowed' })
  assert.match(events.pop(), /access is off/)
  start()
  await next()
  current().result('try again')
  assert.equal(events.pop().text, 'try again')
})

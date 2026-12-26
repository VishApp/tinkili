import test from 'node:test'
import assert from 'node:assert/strict'
import { active, changeQty, fresh, next, total, update } from '../src/shared/model.ts'
import { localeOptions, words } from '../src/shared/languages.ts'
import { Utterance, wav } from '../src/shared/speech.ts'

test('all 23 languages have complete labels and script direction', () => {
  assert.equal(localeOptions.length, 23)
  const count = Object.keys(localeOptions[0].dict).length
  for (const locale of localeOptions) {
    assert.equal(Object.keys(locale.dict).length, count)
    assert(Object.values(locale.dict).every(Boolean))
    assert.equal(words(locale)('Bill'), locale.dict.Bill)
    assert.equal(words(locale)('Milma 500 ml'), 'Milma 500 ml')
    assert.equal(locale.rtl, ['ks', 'ur', 'sd'].includes(locale.id))
  }
})

test('each bill retains its own lines, exact totals and edits', () => {
  let drawer = fresh()
  const first = active(drawer)
  const sale = changeQty(changeQty(first.sale, 'tea', 2), 'milk', 1)
  drawer = next(update(drawer, { ...first, sale }))
  const second = active(drawer)
  const stock = [
    { id: 'tea', price: 40.05 },
    { id: 'milk', price: 25.1 },
  ]
  assert.equal(total(second.sale, stock), 0)
  assert.equal(total(drawer.drafts[0].sale, stock), 105.2)
  assert.equal(total(changeQty(sale, 'milk', 0), stock), 80.1)
  assert.equal(drawer.drafts[0].sale.items.length, 2)
  drawer = next(drawer, true)
  assert.equal(drawer.drafts[0].id, 1)
  assert.equal(active(drawer).id, 3)
})
test('voice capture rejects silence, trims padding, stops after speech and emits mono PCM', async () => {
  const clip = new Utterance(48000)
  const frame = (level) => new Float32Array(480).fill(level)
  for (let i = 0; i < 200; i++) assert.equal(clip.append(frame(0)), false)
  assert.throws(() => clip.finish(), /No speech/)
  for (let i = 0; i < 100; i++) assert.equal(clip.append(frame(0.1)), false)
  for (let i = 0; i < 154; i++) assert.equal(clip.append(frame(0)), false)
  assert.equal(clip.append(frame(0)), true)
  const audio = clip.finish()
  const view = new DataView(await audio.arrayBuffer())
  assert.equal(audio.type, 'audio/wav')
  assert.equal(view.getUint16(20, true), 1)
  assert.equal(view.getUint16(22, true), 1)
  assert.equal(view.getUint32(24, true), 16000)
  assert.equal(view.getUint16(34, true), 16)
  assert.equal(view.getUint32(40, true), audio.size - 44)
  assert(audio.size > 51000 && audio.size < 54000)
  assert.equal(wav(new Float32Array(31 * 16000), 16000).size, 30 * 32000 + 44)
})

test('a pause sends speech over a steady fan without requiring another tap', () => {
  const clip = new Utterance(48000)
  const frame = (level) => new Float32Array(480).fill(level)
  for (let i = 0; i < 100; i++) assert.equal(clip.append(frame(0.1)), false)
  for (let i = 0; i < 80; i++) assert.equal(clip.append(frame(0.014)), false)
  for (let i = 0; i < 70; i++) assert.equal(clip.append(frame(0.08)), false)
  for (let i = 0; i < 154; i++) assert.equal(clip.append(frame(0.014)), false)
  assert.equal(clip.append(frame(0.014)), true)
  assert(clip.finish().size < 3.0 * 32000)
})

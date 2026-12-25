import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { mkdtemp, writeFile, rm } from 'node:fs/promises'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { wav } from '../src/speech.ts'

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
  await page.context().grantPermissions([], { origin })
  await page.goto(origin)
  const mic = page.locator('.speak')
  await mic.waitFor()
  assert(
    await page.evaluate(async () => (await (await fetch('/api/shop')).json()).voice),
    'Requires configured voice. Uses only a silent device.',
  )
  const input = page.locator('[name=message]')
  await input.fill('2 milk')
  await mic.click()
  await page.getByText(/Microphone access is off/).waitFor()
  assert.equal(await input.inputValue(), '2 milk')
  await page.context().grantPermissions(['microphone'], { origin })
  await mic.click()
  await page.getByText('Listening…').waitFor()
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.getByText('Tap to speak').waitFor()
  await mic.click()
  await page.getByText('Listening…').waitFor()
  await page.waitForTimeout(350)
  await page.locator('.record-actions button').last().click()
  await page.getByText(/No speech detected/).waitFor()
  await mic.click()
  await page.getByText('Listening…').waitFor()
  await input.focus()
  await page.getByText('Tap to speak').waitFor()
  assert.equal(await input.inputValue(), '2 milk')
  assert.equal(sent, 0)
  console.log(
    'PASS · blocked permission, cancellation, silence, typing interruption, retained text, no voice uploads',
  )
} finally {
  await browser.close()
  await rm(scratch, { recursive: true })
}

import { capture } from './speech.ts'

export type SpeechInput = Blob | { text: string; lang: string }
export type Pack = 'unavailable' | 'downloadable' | 'downloading' | 'available'
type Options = { langs: string[]; processLocally: true }
type Recognition = {
  processLocally: boolean
  lang: string
  continuous: boolean
  interimResults: boolean
  onstart: () => void
  onresult: (event: { results: ArrayLike<SpeechRecognitionResult> }) => void
  onerror: (event: { error: string }) => void
  onend: () => void
  start(): void
  stop(): void
  abort(): void
}
type Engine = {
  new (): Recognition
  available(options: Options): Promise<Pack>
  install?(options: Options): Promise<boolean>
}

function engine() {
  const w = window as Window & { SpeechRecognition?: Engine; webkitSpeechRecognition?: Engine }
  if (!w.isSecureContext) return
  return [w.SpeechRecognition, w.webkitSpeechRecognition].find(
    (api) => api && typeof api.available === 'function' && 'processLocally' in api.prototype,
  )
}
const options = (id: string): Options => ({ langs: [id + '-IN'], processLocally: true })

export async function devicePack(id: string): Promise<Pack> {
  const api = engine()
  if (!api || id === 'auto') return 'unavailable'
  const status = await api.available(options(id))
  if (status === 'downloadable' && !api.install) return 'unavailable'
  return status
}

export async function installDevicePack(id: string) {
  const api = engine()
  if (id === 'auto' || !api?.install || !(await api.install(options(id)))) return false
  return (await devicePack(id)) === 'available'
}

const unavailable = 'On-device speech is unavailable. Check Speech language in settings or type.'
const quiet = 'No speech detected. Try again or type below.'

export function listen(
  device: boolean,
  id: string,
  onStart: () => void,
  onDone: (input: SpeechInput) => void,
  onError: (error: unknown) => void,
) {
  if (!device) return capture(onStart, onDone, onError)

  let recognizer: Recognition | undefined
  let closed = false
  let stopping = false
  let timer = window.setTimeout(() => fail(unavailable), 12000)
  function close() {
    closed = true
    window.clearTimeout(timer)
    recognizer?.abort()
  }
  function fail(message: string) {
    if (closed) return
    close()
    onError(new Error(message))
  }
  function stop(keep = false) {
    if (closed) return
    if (!keep || !recognizer) return close()
    if (stopping) return
    stopping = true
    window.clearTimeout(timer)
    timer = window.setTimeout(() => fail(quiet), 4000)
    try {
      recognizer.stop()
    } catch {
      fail(quiet)
    }
  }
  async function start() {
    const api = engine()
    if (!api || (await devicePack(id)) !== 'available') return fail(unavailable)
    if (closed) return
    const mic = (recognizer = new api())
    mic.lang = id + '-IN'
    mic.continuous = false
    mic.interimResults = false
    mic.processLocally = true
    if (mic.processLocally !== true) return fail(unavailable)
    mic.onstart = () => {
      if (closed || stopping) return
      window.clearTimeout(timer)
      timer = window.setTimeout(() => stop(true), 30000)
      onStart()
    }
    mic.onerror = ({ error }) => {
      if (error === 'not-allowed') return fail('Microphone access is off. Type your request below.')
      if (error === 'audio-capture') return fail('No microphone found. Type your request below.')
      fail(error === 'no-speech' ? quiet : unavailable)
    }
    mic.onend = () => fail(quiet)
    mic.onresult = ({ results }) => {
      if (closed) return
      const final = Array.from(results).filter((row) => row.isFinal)
      if (!final.length) return
      const text = final
        .map((row) => row[0]?.transcript)
        .join(' ')
        .trim()
      if (!text) return fail(quiet)
      close()
      onDone({ text, lang: mic.lang })
    }
    mic.start()
  }
  void start().catch(() => fail(unavailable))
  return stop
}

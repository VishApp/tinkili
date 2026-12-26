import { useEffect, useRef, useState } from 'react'
import { CounterError, listen } from '../shared/api'
import { Icon } from '../shared/Art'
import { useWords } from '../shared/ui'
import type { Plan } from '../shared/model'
import './spoken.css'

const labels: Record<string, string[]> = {
  en: ['Listen', 'Stop', 'Cancel audio'],
  hi: ['सुनें', 'रोकें', 'ऑडियो रद्द करें'],
  ml: ['കേൾക്കുക', 'നിർത്തുക', 'ഓഡിയോ റദ്ദാക്കുക'],
  bn: ['শুনুন', 'থামুন', 'বাতিল করুন'],
  gu: ['સાંભળો', 'રોકો', 'રદ કરો'],
  kn: ['ಕೇಳಿ', 'ನಿಲ್ಲಿಸಿ', 'ರದ್ದುಮಾಡಿ'],
  mr: ['ऐका', 'थांबवा', 'रद्द करा'],
  od: ['ଶୁଣନ୍ତୁ', 'ବନ୍ଦ କରନ୍ତୁ', 'ବାତିଲ କରନ୍ତୁ'],
  pa: ['ਸੁਣੋ', 'ਰੋਕੋ', 'ਰੱਦ ਕਰੋ'],
  ta: ['கேட்க', 'நிறுத்து', 'ரத்து செய்'],
  te: ['వినండి', 'ఆపండి', 'రద్దు చేయండి'],
}

const mic = new EventTarget()
let recording = false
export function setMicActive(active: boolean) {
  recording = active
  mic.dispatchEvent(new Event('change'))
}

export function Spoken({ speech }: { speech: NonNullable<Plan['speech']> }) {
  const [state, setState] = useState<'idle' | 'loading' | 'playing'>('idle')
  const [error, setError] = useState('')
  const [blocked, block] = useState(recording)
  const current = useRef<AudioContext | null>(null)
  const cached = useRef<AudioBuffer | null>(null)
  const pending = useRef<AbortController | null>(null)
  const { locale } = useWords()
  const display = locale.id === 'or' ? 'od' : locale.id
  const [play, stop, cancel] = labels[display] ?? labels.en

  function halt() {
    pending.current?.abort()
    pending.current = null
    const ctx = current.current
    current.current = null
    if (ctx && ctx.state !== 'closed') void ctx.close()
    setState('idle')
  }
  useEffect(() => {
    const check = () => {
      if (document.hidden || recording) halt()
      block(recording)
    }
    check()
    mic.addEventListener('change', check)
    document.addEventListener('visibilitychange', check)
    window.addEventListener('pagehide', halt)
    return () => {
      mic.removeEventListener('change', check)
      document.removeEventListener('visibilitychange', check)
      window.removeEventListener('pagehide', halt)
      halt()
    }
  }, [])

  async function toggle() {
    if (current.current) return halt()
    if (recording || document.hidden) return
    setError('')
    setState('loading')
    let ctx: AudioContext | null = null
    try {
      ctx = current.current = new AudioContext()
      if (ctx.state !== 'running') {
        await Promise.race([
          ctx.resume(),
          new Promise((_, reject) => window.setTimeout(reject, 1500)),
        ])
      }
      if (current.current !== ctx) return
      if (!cached.current) {
        const request = new AbortController()
        pending.current = request
        const { audio } = await listen(speech, request.signal)
        if (current.current !== ctx) return
        const bytes = Uint8Array.from(atob(audio), (c) => c.charCodeAt(0))
        const decoded = await ctx.decodeAudioData(bytes.buffer)
        if (current.current !== ctx) return
        cached.current = decoded
        pending.current = null
      }
      const source = ctx.createBufferSource()
      source.buffer = cached.current
      source.connect(ctx.destination)
      source.onended = () => {
        if (current.current === ctx) halt()
      }
      source.start()
      setState('playing')
    } catch (err) {
      if (current.current !== ctx) return
      halt()
      setError(
        err instanceof CounterError
          ? err.message
          : ((
              {
                ml: 'വീണ്ടും കേൾക്കാൻ കേൾക്കുക അമർത്തുക.',
                hi: 'जवाब सुनने के लिए सुनें दबाएँ।',
              } as Record<string, string>
            )[display] ?? 'Tap Listen to play this answer.'),
      )
    }
  }

  const label = state === 'loading' ? cancel : state === 'playing' ? stop : play
  return (
    <>
      <button
        className="spoken"
        type="button"
        onClick={toggle}
        disabled={blocked}
        lang={locale.id}
        aria-label={label}
        title={label}
        data-loading={state === 'loading' || undefined}
      >
        {state === 'idle' ? (
          <svg
            aria-hidden="true"
            width="19"
            height="19"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.9"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M3 9h4l5-4v14l-5-4H3zM16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12" />
          </svg>
        ) : (
          <Icon name="stop" size={18} />
        )}
        <span>{state === 'idle' ? play : stop}</span>
      </button>
      {error && <span className="small spoken-error" role="status">{error}</span>}
    </>
  )
}

import { useEffect, useState } from 'react'
import { devicePack, installDevicePack, type Pack } from './deviceSpeech'
import { useWords } from './ui'

// Native recognition is still under local evaluation.
export const deviceTrial = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)

type Props = { speech: string; device: boolean; onDevice: (enabled: boolean) => void }
type Status = Pack | 'checking' | 'failed'

export function SpeechEngine({ speech, device, onDevice }: Props) {
  const [status, setStatus] = useState<Status>('checking')
  const { t } = useWords()
  useEffect(() => {
    if (!device) return
    let cancelled = false
    let timer: number | undefined
    async function check() {
      try {
        const next = await devicePack(speech)
        if (cancelled) return
        setStatus(next)
        if (next === 'downloading') timer = window.setTimeout(check, 2000)
      } catch {
        if (!cancelled) setStatus('failed')
      }
    }
    setStatus('checking')
    void check()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [speech, device])
  async function download() {
    setStatus('downloading')
    try {
      const ready = await installDevicePack(speech)
      setStatus(ready ? 'available' : 'failed')
    } catch {
      setStatus('failed')
    }
  }
  const details = {
    checking: 'Checking this browser…',
    unavailable:
      speech === 'auto'
        ? 'Choose one speech language for on-device recognition.'
        : 'This browser has no local pack for this language. Choose another language or type.',
    downloadable: 'Download the language pack first. Only the transcript goes to Tinkili.',
    downloading: 'Your browser is installing the speech pack. You can type while you wait.',
    failed: 'Couldn’t set up the speech pack. Check your connection or type.',
    available: 'Audio stays on this device. Only the transcript goes to Tinkili.',
  }
  return (
    <div className="tk-engine">
      <div role="group" aria-label={t('Speech recognition')}>
        <button type="button" aria-pressed={!device} onClick={() => onDevice(false)}>
          Sarvam
        </button>
        <button
          type="button"
          aria-label={t('On device')}
          aria-pressed={device}
          onClick={() => onDevice(true)}
        >
          {t('On device')} · Beta
        </button>
      </div>
      <small role="status">
        {t(device ? details[status] : 'Sends audio to Sarvam for transcription.')}
        {device && (status === 'downloadable' || status === 'failed') && (
          <button type="button" onClick={download}>
            {t(status === 'failed' ? 'Try again' : 'Download pack')}
          </button>
        )}
      </small>
    </div>
  )
}

const maxSeconds = 30
const sampleRate = 16000

export function wav(input: Float32Array, rate: number) {
  const length = Math.min(sampleRate * maxSeconds, Math.floor((input.length * sampleRate) / rate))
  const data = new DataView(new ArrayBuffer(44 + length * 2))
  const add = (offset: number, value: string) =>
    [...value].forEach((ch, i) => data.setUint8(offset + i, ch.charCodeAt(0)))
  add(0, 'RIFF')
  data.setUint32(4, 36 + 2 * length, true)
  add(8, 'WAVEfmt ')
  data.setUint32(16, 16, true)
  data.setUint16(20, 1, true)
  data.setUint16(22, 1, true)
  data.setUint32(24, sampleRate, true)
  data.setUint32(28, sampleRate * 2, true)
  data.setUint16(32, 2, true)
  data.setUint16(34, 16, true)
  add(36, 'data')
  data.setUint32(40, length * 2, true)
  for (let i = 0; i < length; i++) {
    const start = Math.floor((i * rate) / sampleRate)
    const end = Math.max(start + 1, Math.floor(((i + 1) * rate) / sampleRate))
    let sum = 0
    for (let j = start; j < end; j++) sum += input[j]
    data.setInt16(
      44 + 2 * i,
      Math.max(-32768, Math.min(32767, Math.round((sum * 32767) / (end - start)))),
      true,
    )
  }
  return new Blob([data.buffer], { type: 'audio/wav' })
}

export class Utterance {
  rate: number
  chunks: Float32Array[] = []
  count = 0
  above = 0
  first = -1
  last = 0
  floor = 0.003
  speechLevel = 0
  constructor(rate: number) {
    this.rate = rate
  }
  append(chunk: Float32Array) {
    const level = Math.sqrt(chunk.reduce((v, x) => v + x * x, 0) / chunk.length)
    this.chunks.push(chunk)
    // A steady fan can be louder than the initial noise floor after someone speaks.
    const threshold = Math.max(0.006, 2.4 * this.floor, Math.min(0.035, this.speechLevel * 0.2))
    if (level > threshold) {
      this.above += chunk.length
      if (this.above >= this.rate * 0.055) {
        if (this.first < 0) this.first = Math.max(0, this.count - this.above)
        this.last = this.count + chunk.length
        const fraction = Math.min(1, chunk.length / (0.12 * this.rate))
        this.speechLevel += (level - this.speechLevel) * fraction
      }
    } else {
      this.above = 0
      this.floor = 0.93 * this.floor + 0.07 * level
    }
    this.count += chunk.length
    return (
      this.count >= maxSeconds * this.rate ||
      (this.first >= 0 && this.count - this.last >= 1.55 * this.rate)
    )
  }
  finish() {
    if (this.first < 0) throw new Error('No speech detected. Try again or type below.')
    const data = new Float32Array(this.count)
    let offset = 0
    for (const chunk of this.chunks) {
      data.set(chunk, offset)
      offset += chunk.length
    }
    return wav(
      data.subarray(Math.max(0, this.first - this.rate * 0.3), this.last + this.rate * 0.35),
      this.rate,
    )
  }
}

export function capture(
  onStart: () => void,
  onDone: (blob: Blob) => void,
  onError: (error: unknown) => void,
) {
  let stream: MediaStream | undefined,
    context: AudioContext | undefined,
    clip: Utterance | undefined
  let endTimer: number | undefined,
    closed = false
  function stop(keep = false) {
    if (closed) return
    closed = true
    window.clearTimeout(endTimer)
    stream?.getTracks().forEach((t) => t.stop())
    void context?.close()
    if (keep && clip) {
      try {
        onDone(clip.finish())
      } catch (error) {
        onError(error)
      }
    }
  }
  async function begin() {
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode)
      throw new Error('Voice needs a secure browser with microphone support. You can still type.')
    context = new AudioContext()
    const resume = context.resume()
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    })
    if (closed) {
      stream.getTracks().forEach((t) => t.stop())
      return
    }
    const track = stream.getAudioTracks()[0]
    function interrupted() {
      if (closed) return
      stop()
      onError(new Error('Microphone disconnected. Nothing was sent. Try again or type.'))
    }
    if (!track || track.readyState === 'ended') return interrupted()
    track.onended = interrupted
    await resume
    if (closed) return
    await context.audioWorklet.addModule('/capture.js')
    if (closed) return
    clip = new Utterance(context.sampleRate)
    const recorder = new AudioWorkletNode(context, 'capture')
    recorder.port.onmessage = ({ data }) => {
      if (closed || !clip) return
      if (clip.append(data)) stop(true)
    }
    context.createMediaStreamSource(stream).connect(recorder).connect(context.destination)
    endTimer = window.setTimeout(() => stop(true), maxSeconds * 1000)
    onStart()
  }
  begin().catch((error) => {
    if (!closed) {
      stop()
      onError(error)
    }
  })
  return stop
}

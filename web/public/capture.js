class Capture extends AudioWorkletProcessor {
  constructor() {
    super()
    this.chunk = new Float32Array(1024)
    this.length = 0
  }
  process(inputs) {
    const samples = inputs[0]?.[0]
    if (samples)
      for (const sample of samples) {
        this.chunk[this.length++] = sample
        if (this.length === this.chunk.length) {
          this.port.postMessage(this.chunk, [this.chunk.buffer])
          this.chunk = new Float32Array(1024)
          this.length = 0
        }
      }
    return true
  }
}
registerProcessor('capture', Capture)

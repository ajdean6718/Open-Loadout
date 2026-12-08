// Runs on the audio thread. Turns microphone audio into 16 kHz mono PCM16
// chunks of about 100 ms and posts them to the page with a loudness value.
class MicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.pos = 0;
    this.out = new Int16Array(1600);
    this.n = 0;
    this.sumSquares = 0;
  }
  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (!channel) return true;
    while (this.pos < channel.length) {
      const i = Math.floor(this.pos);
      const s = Math.max(-1, Math.min(1, channel[i]));
      this.out[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      this.sumSquares += s * s;
      this.pos += this.ratio;
      if (this.n === this.out.length) {
        const copy = this.out.slice(0);
        this.port.postMessage({ pcm: copy.buffer, level: Math.sqrt(this.sumSquares / this.n) }, [copy.buffer]);
        this.n = 0;
        this.sumSquares = 0;
      }
    }
    this.pos -= channel.length;
    return true;
  }
}
registerProcessor("mic-processor", MicProcessor);

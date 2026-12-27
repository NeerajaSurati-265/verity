/** Energy-based voice activity detection on 16 kHz frames. Pure logic, so it is unit-tested.
 *  start: speech begins (also used for barge-in); end: the caller stopped; drop: it was only a click or a cough. */
export interface VadOptions { threshold: number; startFrames: number; endMs: number; frameMs: number; minSpeechMs: number }
export const DEFAULT_VAD: VadOptions = { threshold: 0.018, startFrames: 3, endMs: 700, frameMs: 20, minSpeechMs: 250 };

export type VadEvent = "start" | "end" | "drop" | null;

export function rms(frame: Float32Array): number {
  let s = 0;
  for (let i = 0; i < frame.length; i++) s += frame[i] * frame[i];
  return Math.sqrt(s / Math.max(1, frame.length));
}

export class Vad {
  private loud = 0;
  private quietMs = 0;
  private speechMs = 0;
  speaking = false;
  private noise = 0.005;
  constructor(private o: VadOptions = DEFAULT_VAD) {}

  /** Feed one frame's RMS level; returns an event when the state changes. */
  push(level: number): VadEvent {
    const thr = Math.max(this.o.threshold, this.noise * 3);
    if (!this.speaking) this.noise = this.noise * 0.95 + level * 0.05;   // track background noise
    if (level > thr) {
      this.loud++;
      this.quietMs = 0;
      if (this.speaking) this.speechMs += this.o.frameMs;
      if (!this.speaking && this.loud >= this.o.startFrames) {
        this.speaking = true;
        this.speechMs = this.loud * this.o.frameMs;
        return "start";
      }
    } else {
      this.loud = 0;
      if (this.speaking) {
        this.quietMs += this.o.frameMs;
        if (this.quietMs >= this.o.endMs) {
          this.speaking = false;
          const long = this.speechMs >= this.o.minSpeechMs;
          this.speechMs = 0;
          return long ? "end" : "drop";
        }
      }
    }
    return null;
  }
}

/** Float32 [-1, 1] -> little-endian 16-bit PCM. */
export function toPcm16(samples: Float32Array): ArrayBuffer {
  const out = new DataView(new ArrayBuffer(samples.length * 2));
  for (let i = 0; i < samples.length; i++) {
    const v = Math.max(-1, Math.min(1, samples[i]));
    out.setInt16(i * 2, v < 0 ? v * 0x8000 : v * 0x7fff, true);
  }
  return out.buffer;
}

/** Streaming resampler to 16 kHz with a low-pass filter (windowed sinc). Browsers capture at 44.1 or 48 kHz; without
 *  the filter every sound above 8 kHz ("s", "f", fan noise) folds back into the speech range as noise. */
const PHASES = 64, HALF = 32;                       // table steps per input sample; kernel half-width in input samples

export class Resampler16k {
  private buf = new Float32Array(HALF);             // silence before the first sample
  private next = HALF;                              // position of the next output sample, in buf
  private table: Float32Array;
  private step: number;
  private inCount = 0;
  private outCount = 0;
  constructor(private rate: number) {
    this.step = rate / 16000;
    const fc = Math.min(7200 / rate, 0.45);         // cut-off, as a fraction of the input rate
    this.table = Float32Array.from({ length: HALF * PHASES + 2 }, (_, i) => {
      const t = i / PHASES;
      const sinc = t === 0 ? 2 * fc : Math.sin(2 * Math.PI * fc * t) / (Math.PI * t);
      return t >= HALF ? 0 : sinc * (0.54 + 0.46 * Math.cos((Math.PI * t) / HALF));
    });
  }

  push(x: Float32Array): Float32Array {
    if (this.rate === 16000) return x;
    this.inCount += x.length;
    return this.run(x, Infinity);
  }

  /** The last few samples, still waiting for audio after them. */
  flush(): Float32Array {
    if (this.rate === 16000) return new Float32Array(0);
    return this.run(new Float32Array(HALF + 1), Math.floor(this.inCount / this.step) - this.outCount);
  }

  private run(x: Float32Array, max: number): Float32Array {
    const b = new Float32Array(this.buf.length + x.length);
    b.set(this.buf); b.set(x, this.buf.length);
    const out: number[] = [];
    while (this.next + HALF < b.length && out.length < max) {
      const c = Math.floor(this.next);
      let v = 0;
      for (let k = c - HALF + 1; k <= c + HALF; k++) v += b[k] * this.table[Math.round(Math.abs(this.next - k) * PHASES)];
      out.push(v);
      this.next += this.step;
    }
    const keep = Math.max(0, Math.floor(this.next) - HALF);
    this.buf = b.slice(keep);
    this.next -= keep;
    this.outCount += out.length;
    return Float32Array.from(out);
  }
}

/** A whole recording at once. */
export function resampleTo16k(input: Float32Array, rate: number): Float32Array {
  if (rate === 16000) return input;
  const r = new Resampler16k(rate), a = r.push(input), b = r.flush();
  const out = new Float32Array(a.length + b.length);
  out.set(a); out.set(b, a.length);
  return out;
}

/** Cuts the microphone stream into utterances. Feed it every frame; it returns the audio to send now.
 *  Speech is only detected after a few loud frames, so the audio just before that (the first sound of the first
 *  word) is kept and sent too. */
export class Segmenter {
  private vad: Vad;
  private ring: Float32Array[] = [];
  constructor(private rate: number, private preRollMs = 300, o: VadOptions = DEFAULT_VAD) { this.vad = new Vad(o); }
  get speaking() { return this.vad.speaking; }

  push(frame: Float32Array): { event: VadEvent; audio: Float32Array[] } {
    const was = this.vad.speaking;
    const event = this.vad.push(rms(frame));
    if (was) return { event, audio: event === "drop" ? [] : [frame] };
    this.ring.push(frame);
    while ((this.ring.length - 1) * frame.length * 1000 >= this.preRollMs * this.rate) this.ring.shift();
    if (event !== "start") return { event, audio: [] };
    const audio = this.ring;
    this.ring = [];
    return { event, audio };
  }

  /** Muted in the middle of a sentence: forget it. True if an utterance was open. */
  reset(): boolean {
    const open = this.vad.speaking;
    this.vad = new Vad();
    this.ring = [];
    return open;
  }
}

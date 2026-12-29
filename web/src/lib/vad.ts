/** Loudness-based voice activity detection. Pure logic, so it is unit-tested.
 *  start: speech begins; end: the caller stopped; drop: it was only a click or a cough.
 *  It opens the microphone only. It never stops the character: the server does that, once it has real words.
 *
 *  Loudness is judged against the caller's own voice, not only against a fixed level: people further away are quieter than the person
 *  at the microphone, so they neither open it nor keep a finished turn open. */
export interface VadOptions {
  threshold: number;      // never open below this
  startRatio: number;     // open at this share of the caller's usual loudness (0.35 = 9 dB below it)
  stayRatio: number;      // and stay open above this share, so soft word endings are kept
  halfLifeMs: number;     // how fast "usual loudness" is forgotten, for a caller who leans back
  startFrames: number; endMs: number; frameMs: number; minSpeechMs: number;
}
export const DEFAULT_VAD: VadOptions = { threshold: 0.018, startRatio: 0.35, stayRatio: 0.2, halfLifeMs: 60000, startFrames: 4, endMs: 700, frameMs: 20, minSpeechMs: 250 };
/** For levels measured before the browser's automatic gain, which are lower. */
export const RAW_THRESHOLD = 0.01;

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
  private noise = 0.005;
  private low = Infinity;                 // quietest frame of this second, and of the one before
  private lastLow = 0;
  private lowMs = 0;
  private smooth = 0;
  private own = false;                    // this utterance was heard with learning on, from its first loud frame
  usual = 0;                              // the caller's usual loudness; 0 = not heard yet
  speaking = false;
  constructor(private o: VadOptions = DEFAULT_VAD) {}

  /** Feed one frame's loudness. `learn` is false while the character's voice may still be in the room: it is neither the caller's
   *  loudness nor the room's noise, and an utterance it opened teaches nothing, also not after `learn` is true again. */
  push(level: number, learn = true): VadEvent {
    const o = this.o;
    this.usual *= Math.pow(0.5, o.frameMs / o.halfLifeMs);
    // Speech has gaps, a fan has none: the quietest moment of the last seconds is the room's noise, also during speech.
    this.low = Math.min(this.low, level);
    if ((this.lowMs += o.frameMs) >= 1000) { this.lastLow = this.low; this.low = Infinity; this.lowMs = 0; }
    if (!learn) this.own = false;
    if (!this.speaking && learn) this.noise = this.noise * 0.95 + level * 0.05;
    const noise = this.speaking ? Math.max(this.noise, Math.min(this.lastLow, this.low)) : this.noise;
    const start = Math.max(o.threshold, noise * 3, this.usual * o.startRatio);
    const stay = Math.max(o.threshold * 0.7, noise * 2, this.usual * o.stayRatio);
    if (level > (this.speaking ? stay : start)) {
      this.loud++;
      if (learn && !this.speaking && this.loud === 1) this.own = true;
      this.quietMs = 0;
      if (this.speaking) {
        this.speechMs += o.frameMs;
        this.smooth += (level - this.smooth) * 0.1;
        if (this.own && this.speechMs >= o.minSpeechMs) this.usual = Math.max(this.usual, this.smooth);
      } else if (this.loud >= o.startFrames) {
        this.speaking = true;
        this.lastLow = 0; this.low = Infinity; this.lowMs = 0;
        this.smooth = level;
        this.speechMs = this.loud * o.frameMs;
        return "start";
      }
    } else {
      this.loud = this.speaking ? 0 : Math.max(0, this.loud - 1);      // a dip between two syllables is not a new beginning
      if (this.speaking) {
        this.quietMs += o.frameMs;
        if (this.quietMs >= o.endMs) {
          this.speaking = false;
          const long = this.speechMs >= o.minSpeechMs;
          this.speechMs = 0;
          return long ? "end" : "drop";
        }
      }
    }
    return null;
  }

  /** Forget the open utterance, keep what was learnt about the room and the caller. */
  close(): void { this.speaking = false; this.loud = 0; this.quietMs = 0; this.speechMs = 0; }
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
  private o: VadOptions;
  constructor(private rate: number, private preRollMs = 300, o: VadOptions = DEFAULT_VAD) { this.o = { ...o }; this.vad = new Vad(this.o); }
  get usual() { return this.vad.usual; }
  set usual(v: number) { this.vad.usual = v; }
  /** Use another opening level (the loudness meter without automatic gain has its own). */
  threshold(v: number) { this.o = { ...this.o, threshold: v }; this.vad = new Vad(this.o); }
  get speaking() { return this.vad.speaking; }

  /** `level`: the frame's loudness, when it is measured elsewhere. */
  push(frame: Float32Array, level = rms(frame), learn = true): { event: VadEvent; audio: Float32Array[] } {
    const was = this.vad.speaking;
    const ms = (frame.length * 1000) / this.rate;       // the browser's frames are 21 to 23 ms, not 20: count real time
    if (Math.abs(ms - this.o.frameMs) > 0.01) { this.o.frameMs = ms; }
    const event = this.vad.push(level, learn);
    if (was) return { event, audio: event === "drop" ? [] : [frame] };
    this.ring.push(frame);
    while ((this.ring.length - 1) * frame.length * 1000 >= this.preRollMs * this.rate) this.ring.shift();
    if (event !== "start") return { event, audio: [] };
    const audio = this.ring;
    this.ring = [];
    return { event, audio };
  }

  /** Muted, or the intro began, in the middle of a sentence: forget it. True if an utterance was open. */
  reset(): boolean {
    const open = this.vad.speaking;
    this.vad.close();
    this.ring = [];
    return open;
  }
}

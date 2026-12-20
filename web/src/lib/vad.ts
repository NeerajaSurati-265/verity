/** Energy-based voice activity detection on 16 kHz frames. Pure logic, so it is unit-tested.
 *  start: speech begins (also used for barge-in); end: the caller stopped (send the utterance). */
export interface VadOptions { threshold: number; startFrames: number; endMs: number; frameMs: number; minSpeechMs: number }
export const DEFAULT_VAD: VadOptions = { threshold: 0.018, startFrames: 3, endMs: 700, frameMs: 20, minSpeechMs: 250 };

export type VadEvent = "start" | "end" | null;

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
          return long ? "end" : null;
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

/** Linear resampling to 16 kHz (the browser usually captures at 44.1 or 48 kHz). */
export function resampleTo16k(input: Float32Array, rate: number): Float32Array {
  if (rate === 16000) return input;
  const ratio = rate / 16000;
  const out = new Float32Array(Math.floor(input.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const x = i * ratio, i0 = Math.floor(x), f = x - i0;
    out[i] = input[i0] * (1 - f) + (input[i0 + 1] ?? input[i0]) * f;
  }
  return out;
}

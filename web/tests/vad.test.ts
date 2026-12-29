import { describe, expect, it } from "vitest";
import { DEFAULT_VAD, RAW_THRESHOLD, Resampler16k, Segmenter, Vad, resampleTo16k, rms, toPcm16 } from "../src/lib/vad";

describe("Vad", () => {
  const frames = (level: number, n: number) => Array.from({ length: n }, () => level);
  it("starts after a few loud frames and ends after 700 ms of quiet", () => {
    const v = new Vad();
    const ev = [...frames(0.001, 10), ...frames(0.2, 30), ...frames(0.001, 40)].map((l) => v.push(l));
    expect(ev.filter((e) => e === "start")).toHaveLength(1);
    expect(ev.filter((e) => e === "end")).toHaveLength(1);
    expect(ev.indexOf("end") - ev.lastIndexOf("start")).toBeGreaterThan(30);
  });
  it("ignores a short click", () => {
    const v = new Vad();
    const ev = [...frames(0.2, 4), ...frames(0.001, 50)].map((l) => v.push(l));
    expect(ev).not.toContain("end");
  });
  it("a short pause does not end the turn", () => {
    const v = new Vad();
    const ev = [...frames(0.2, 20), ...frames(0.001, 15), ...frames(0.2, 20)].map((l) => v.push(l));
    expect(ev).not.toContain("end");
  });
});

describe("audio helpers", () => {
  it("rms and pcm16", () => {
    expect(rms(new Float32Array([0.5, -0.5]))).toBeCloseTo(0.5);
    const b = new DataView(toPcm16(new Float32Array([1, -1, 0])));
    expect([b.getInt16(0, true), b.getInt16(2, true), b.getInt16(4, true)]).toEqual([32767, -32768, 0]);
  });
  it("resamples 48 kHz to 16 kHz", () => {
    expect(resampleTo16k(new Float32Array(4800), 48000)).toHaveLength(1600);
  });
});

const tone = (hz: number, rate: number, seconds: number, amp = 0.5) =>
  Float32Array.from({ length: Math.round(rate * seconds) }, (_, i) => amp * Math.sin((2 * Math.PI * hz * i) / rate));
const loudness = (x: Float32Array) => rms(x.slice(200, -200));       // without the filter's edges

describe("48 kHz microphone to 16 kHz", () => {
  it("keeps rate, duration and speech frequencies", () => {
    for (const rate of [48000, 44100]) {
      const out = resampleTo16k(tone(1000, rate, 1), rate);
      expect(Math.abs(out.length - 16000)).toBeLessThanOrEqual(1);   // 1 s in, 1 s out
      let crossings = 0;
      for (let i = 1; i < out.length; i++) if (out[i - 1] < 0 && out[i] >= 0) crossings++;
      expect(Math.abs(crossings - 1000)).toBeLessThanOrEqual(2);     // still a 1 kHz tone
      expect(loudness(out)).toBeCloseTo(0.3536, 1);
    }
  });
  it("removes sound above 8 kHz instead of folding it into the speech range", () => {
    for (const hz of [10000, 12000, 15000]) expect(loudness(resampleTo16k(tone(hz, 48000, 1), 48000))).toBeLessThan(0.01);
  });
  it("streams frame by frame with the same result as in one go", () => {
    const x = tone(440, 48000, 0.5), whole = resampleTo16k(x, 48000), r = new Resampler16k(48000), got: number[] = [];
    for (let i = 0; i < x.length; i += 1024) got.push(...r.push(x.slice(i, i + 1024)));
    got.push(...r.flush());
    expect(got).toHaveLength(whole.length);
    got.forEach((v, i) => expect(v).toBeCloseTo(whole[i], 5));
  });
});

describe("Segmenter", () => {
  const F = 1024;
  it("sends the start of the word, not only what follows once speech is detected", () => {
    const s = new Segmenter(48000);
    const mark = (v: number) => new Float32Array(F).fill(v);
    for (let i = 0; i < 50; i++) s.push(mark(0.001));
    const soft = mark(0.012);                                       // a soft "h" or "s": below the threshold
    s.push(soft); s.push(soft);
    const sent: number[] = [];
    for (let i = 0; i < 10; i++) for (const a of s.push(mark(0.3 + i / 100)).audio) sent.push(a[0]);
    expect(sent.filter((v) => Math.abs(v - 0.012) < 1e-6)).toHaveLength(2);
    expect(sent.filter((v) => v > 0.2)).toHaveLength(10);            // every loud frame, including the first ones
  });
  it("reports a click as dropped, so a stream that was opened for it is closed", () => {
    const s = new Segmenter(48000);
    const ev = [0.3, 0.3, 0.3, 0.3, 0.3, ...Array(60).fill(0.001)].map((v) => s.push(new Float32Array(F).fill(v)).event);
    expect(ev).toContain("start");
    expect(ev).toContain("drop");
    expect(ev).not.toContain("end");
  });
});

describe("other people in the room", () => {
  const events = (v: Vad, level: number, n: number, learn = true) => Array.from({ length: n }, () => v.push(level, learn)).filter(Boolean);
  const heard = () => { const v = new Vad({ ...DEFAULT_VAD, threshold: RAW_THRESHOLD }); events(v, 0.001, 20); events(v, 0.1, 60); events(v, 0.001, 50); return v; };
  it("quieter people do not open the microphone once the caller has been heard", () => {
    expect(events(heard(), 0.025, 100)).toEqual([]);
  });
  it("quieter people do not keep a finished turn open", () => {
    const v = heard();
    expect(events(v, 0.1, 40)).toEqual(["start"]);
    expect(events(v, 0.015, 40)).toEqual(["end"]);
  });
  it("a caller who leans back is still heard", () => expect(events(heard(), 0.05, 20)).toEqual(["start"]));
  it("the character's own voice is not taken for the caller's loudness", () => {
    const v = new Vad();
    events(v, 0.3, 60, false);
    expect(v.usual).toBe(0);
  });
  it("her voice, still in the room when learning starts again, does not make the caller too quiet to hear", () => {
    const v = new Vad();
    events(v, 0.001, 20);
    events(v, 0.4, 40, false);                                       // she talks: an utterance opens, nothing is learnt
    events(v, 0.4, 20, true);                                        // the tail of it, with learning on
    events(v, 0.001, 60);
    expect(v.usual).toBe(0);
    expect(events(v, 0.1, 20)).toEqual(["start"]);                   // the caller, at a normal level
    events(v, 0.1, 40);
    expect(v.usual).toBeGreaterThan(0.09);                           // and is learnt
  });
  it("an utterance whose first loud frames came while learning was off teaches nothing", () => {
    const v = new Vad();
    events(v, 0.4, 2, false);
    expect(events(v, 0.4, 40, true)).toEqual(["start"]);
    expect(v.usual).toBe(0);
  });
  it("her voice is not taken for the noise of the room", () => {
    const v = new Vad();
    events(v, 0.001, 50);
    for (let i = 0; i < 100; i++) events(v, i % 4 ? 0.017 : 0.001, 1, false);       // too quiet to open the microphone
    expect(events(v, 0.03, 10)).toEqual(["start"]);
  });
  it("a fan that starts does not hold the turn open for ever", () => {
    const v = new Vad();
    expect(events(v, 0.03, 400)).toContain("end");
  });
});

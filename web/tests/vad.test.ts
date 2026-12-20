import { describe, expect, it } from "vitest";
import { Vad, resampleTo16k, rms, toPcm16 } from "../src/lib/vad";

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

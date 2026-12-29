import { beforeEach, describe, expect, it, vi } from "vitest";
import { Call, type CallEvents } from "../src/lib/call";

// A call on fake audio: `mic(level)` is one frame from the microphone, `ws.sent` is what the server gets.
let ws: any, proc: any, clips: any[], ctx: any, level = 0;
const node = () => ({ connect() {}, disconnect() {} });
class FakeContext {
  sampleRate = 48000; currentTime = 0; destination = {};
  constructor() { ctx = this; }
  createAnalyser() { return { ...node(), fftSize: 512, getByteTimeDomainData: (d: Uint8Array) => d.fill(128), getFloatTimeDomainData: (d: Float32Array) => d.fill(level) }; }
  createMediaStreamSource() { return node(); }
  createScriptProcessor() { return (proc = { ...node(), onaudioprocess: null }); }
  createBufferSource() { const c: any = { ...node(), start: vi.fn(), stop: vi.fn(), onended: null }; clips.push(c); return c; }
  async decodeAudioData() { return { duration: 1 }; }
  close() {}
}
class FakeSocket {
  static OPEN = 1; readyState = 1; sent: any[] = [];
  constructor() { ws = this; setTimeout(() => (this as any).onopen(), 0); }
  send(x: any) { this.sent.push(typeof x === "string" ? JSON.parse(x) : "audio"); }
  close() {}
}
const track = (on: boolean) => ({ stop() {}, getSettings: () => ({ echoCancellation: on, noiseSuppression: on, autoGainControl: on }) });
const gum = vi.fn(async (c: any) => { const t = track(c.audio.autoGainControl); return { getTracks: () => [t], getAudioTracks: () => [t] }; });
const settle = () => new Promise((r) => setTimeout(r, 0));
const mic = (v: number, n = 1) => { level = v; for (let i = 0; i < n; i++) proc.onaudioprocess({ playbackTime: 0, inputBuffer: { getChannelData: () => new Float32Array(1024).fill(v) } }); };
const server = async (m: object) => { ws.onmessage({ data: JSON.stringify(m) }); await settle(); };
const kinds = () => ws.sent.map((x: any) => (x === "audio" ? x : x.type));
const sentence = { type: "sentence", text: "Hello.", audio_wav_b64: "AAAA" };

const start = async (ev: Partial<CallEvents> = {}, intro = false) => {
  const c = new Call("gina", { state() {}, caption() {}, done() {}, level() {}, error() {}, ...ev });
  await c.connect();
  await c.startMic();
  if (!intro) await server({ type: "done", greeting: true, text: "" });
  ws.sent = [];
  return c;
};

beforeEach(() => {
  clips = []; sessionStorage.clear(); gum.mockClear();
  vi.stubGlobal("AudioContext", FakeContext); vi.stubGlobal("WebSocket", FakeSocket);
  Object.defineProperty(navigator, "mediaDevices", { value: { getUserMedia: gum }, configurable: true });
});

describe("the microphone", () => {
  it("asks for echo cancellation, noise suppression and automatic gain", async () => {
    await start();
    expect(gum.mock.calls[0][0].audio).toMatchObject({ echoCancellation: true, noiseSuppression: true, autoGainControl: true });
  });
  it("loud sound alone does not stop the character", async () => {
    await start();
    await server(sentence);
    mic(0.3, 20);
    expect(kinds()).toContain("speech_start");                 // the server gets to hear it
    expect(kinds()).not.toContain("barge_in");
    expect(clips[0].stop).not.toHaveBeenCalled();
    await server({ type: "interrupt" });                       // and it decides
    expect(clips[0].stop).toHaveBeenCalled();
  });
  it("is closed during the intro", async () => {
    await start({}, true);
    await server(sentence);
    mic(0.3, 50);
    expect(kinds()).toEqual(["playback"]);
    await server({ type: "done", greeting: true, text: "Hello." });
    clips[0].onended();
    mic(0.3, 20);
    expect(kinds()).toContain("intro_over");
    expect(kinds()).toContain("audio");
  });
});

describe("learning how loud the caller is", () => {
  const heardAt = (v: number) => { ws.sent = []; mic(v, 10); return kinds().includes("speech_start"); };
  it("her voice just after a clip does not make the caller too quiet to hear", async () => {
    await start();
    await server(sentence);
    ctx.currentTime = 1; clips[0].onended();
    ctx.currentTime = 1.2; mic(0.4, 30);                       // still coming out of the speakers
    ctx.currentTime = 3; mic(0.001, 60);
    expect(heardAt(0.08)).toBe(true);
  });
  it("nor does it between two sentences", async () => {
    await start();
    ws.onmessage({ data: JSON.stringify(sentence) });
    await server(sentence);
    clips[0].onended();                                        // the next one is being decoded: nothing plays right now
    mic(0.4, 30);
    await settle();
    ctx.currentTime = 1; clips[1].onended();
    ctx.currentTime = 3; mic(0.001, 60);
    expect(heardAt(0.08)).toBe(true);
  });
  it("starts again 0.8 s after the last sound", async () => {
    await start();
    await server(sentence);
    ctx.currentTime = 1; clips[0].onended();
    ctx.currentTime = 1.9; mic(0.3, 60); mic(0.001, 60);       // the caller answers
    expect(heardAt(0.05)).toBe(false);                         // someone further away
    mic(0.001, 60);
    expect(heardAt(0.2)).toBe(true);
  });
});

describe("hold to talk", () => {
  it("sends nothing while the button is up", async () => {
    const c = await start();
    c.setMode("hold");
    mic(0.3, 50);
    expect(ws.sent).toEqual([]);
    c.press(); mic(0.3, 5); c.release();
    expect(kinds()[0]).toBe("speech_start");
    expect(ws.sent[0].hold).toBe(true);
    expect(kinds().filter((k: string) => k === "audio").length).toBeGreaterThan(3);
    expect(kinds().at(-1)).toBe("speech_end");
    const n = ws.sent.length;
    mic(0.3, 50);
    expect(ws.sent).toHaveLength(n);
  });
  it("a tap is dropped instead of becoming a turn", async () => {
    const c = await start();
    c.setMode("hold"); c.press(); mic(0.3, 2); c.release(true);
    expect(kinds().at(-1)).toBe("speech_drop");
    expect(kinds()).not.toContain("speech_end");
    expect(c.state).toBe("listening");
  });
  it("cannot be pressed during the intro", async () => {
    const c = await start({}, true);
    c.setMode("hold"); c.press(); mic(0.3, 5);
    expect(c.pressed).toBe(false);
    expect(ws.sent).toEqual([]);
  });
});

describe("playback", () => {
  it("two sentences arriving together are played one after the other", async () => {
    await start();
    ws.onmessage({ data: JSON.stringify(sentence) });
    await server(sentence);
    expect(clips).toHaveLength(1);
    clips[0].onended(); await settle();
    expect(clips).toHaveLength(2);
  });
  it("a stopped clip's late end does not touch the next reply, and the rest of the old reply is not played", async () => {
    await start();
    await server(sentence);
    await server({ type: "interrupt" });
    await server(sentence);                                    // was already on its way
    expect(clips).toHaveLength(1);
    await server({ type: "transcript", text: "No, wait." });
    await server(sentence);
    clips[0].onended();
    await server(sentence);
    expect(clips).toHaveLength(2);                             // still waiting for the second one to finish
  });
  it("counts a stop that nobody's words followed", async () => {
    const n = vi.fn();
    await start({ accidents: n });
    vi.useFakeTimers();
    try {
      ws.onmessage({ data: JSON.stringify(sentence) }); await vi.advanceTimersByTimeAsync(1);
      ws.onmessage({ data: JSON.stringify({ type: "interrupt" }) }); await vi.advanceTimersByTimeAsync(7000);
      expect(n).toHaveBeenCalledWith(1);
    } finally { vi.useRealTimers(); }
  });
});

import { DEFAULT_VAD, RAW_THRESHOLD, Resampler16k, Segmenter, rms, toPcm16 } from "./vad";

export interface Hood {
  tools: string[]; verified_now: boolean; refused: boolean; refusal_reason: string | null;
  guard: "passed" | "blocked"; guard_reasons: string[]; action: string | null; latency_ms: number;
  heard_by?: string; stt_fallback?: string | null;       // which speech-to-text wrote the caller's words, and why it is the backup
}
/** The live card beside the conversation; the server writes every word of it. */
export interface Card {
  state: "draft" | "waiting" | "placed"; title: string; status: string; ref: string | null;
  rows: { label: string; value: string }[];
}
export interface TurnDone { text: string; timings_ms?: Record<string, number>; ended?: boolean; under_the_hood?: Hood; greeting?: boolean }
export type CallState = "connecting" | "listening" | "thinking" | "talking" | "ended";
export interface CallEvents {
  state(s: CallState): void;
  caption(who: "caller" | "agent", text: string): void;
  interim?(text: string): void;         // words heard so far, while the caller is still talking ("" clears them)
  done(d: TurnDone): void;
  level(v: number): void;               // speaking amplitude 0..1 drives the avatar's mouth
  error(msg: string): void;
  pause?(reason: string): void;        // "taking a break": disabled, daily_cap, own_key_quota, rate_limit, time_limit
  slowDown?(): void;
  card?(c: Card | null): void;
  started?(callId: string): void;
  speaking?(sentence: string | null): void;   // the sentence being heard now, for the big captions
  hearing?(on: boolean): void;          // the caller is talking right now
  engine?(name: string): void;          // which speech-to-text is listening
  intro?(on: boolean): void;            // the opening intro cannot be interrupted
  accidents?(n: number): void;          // times the character stopped although nothing was said to her
  noCall?(reason: string, localTime: string): void;     // an outbound call that may not be placed
}

/** Her voice stays in the room for a moment after a clip: nothing is learnt about the caller's loudness until this long after it (s). */
const ECHO_TAIL = 0.8;

const WS_BASE = () => `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}`;

/** One conversation: WebSocket + (optional) microphone with VAD + sequential audio playback. */
export class Call {
  private ws!: WebSocket;
  private ctx?: AudioContext;
  private analyser?: AnalyserNode;
  private queue: { wav: string; text: string }[] = [];
  private ending = false;                // goodbye has been said: hang up when it has been heard
  private playing?: AudioBufferSourceNode;
  private playStart = 0;                 // when this clip began, on the audio clock
  private soundAt = -Infinity;           // when her voice was last on its way out, on the audio clock
  private mic?: MediaStream;
  private meterMic?: MediaStream;        // the same microphone without any processing: only its loudness is used
  private meter?: AnalyserNode;
  private proc?: ScriptProcessorNode;
  private decoding = false;
  private playId = 0;                    // a stopped clip's late events must not touch the next one
  private skip = false;                  // interrupted: ignore what is still arriving of that reply
  private greeted = false;               // the greeting has been sent completely
  private intro = true;                  // it is still being spoken: the microphone is closed
  private introTimer?: ReturnType<typeof setTimeout>;
  private accident?: ReturnType<typeof setTimeout>;
  private accidents = 0;
  private lastFrameAt = 0;
  private lost = 0; private clipped = 0;
  /** "free": listens all the time. "hold": only while `press()` is active. */
  mode: "free" | "hold" = "free";
  pressed = false;
  private seg?: Segmenter;
  private down?: Resampler16k;
  private answered = false;              // the server already has this utterance's words
  private raf = 0;
  muted = false;
  private typedPending = false;
  private closed = false;
  state: CallState = "connecting";

  constructor(private characterId: string, private ev: CallEvents, private opts: { caller?: string; tts?: string; trick?: boolean; silent?: boolean; byokKey?: string | null; deepgramKey?: string | null; at?: string } = {}) {}

  connect(): Promise<void> {
    const q = new URLSearchParams();
    if (this.opts.caller) q.set("caller", this.opts.caller);
    if (this.opts.tts) q.set("tts", this.opts.tts);
    if (this.opts.trick) q.set("trick", "1");
    if (this.opts.at) q.set("at", this.opts.at);
    if (this.opts.byokKey || this.opts.deepgramKey) q.set("byok", "1");   // a flag only: keys go in the first message
    this.ws = new WebSocket(`${WS_BASE()}/ws/talk/${this.characterId}?${q}`);
    if (!this.opts.silent) {                              // the guided tour shows captions only
      this.ctx = new AudioContext();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 512;
      this.analyser.connect(this.ctx.destination);
    }
    this.ws.onmessage = (m) => this.onMessage(JSON.parse(m.data));
    this.ws.onclose = () => this.setState("ended");
    this.ws.onerror = () => this.ev.error("The connection dropped.");
    this.tick();
    return new Promise((res) => (this.ws.onopen = () => {
      // The visitor's own key travels inside the socket, never in the URL.
      if (this.opts.byokKey || this.opts.deepgramKey)
        this.ws.send(JSON.stringify({ type: "byok", key: this.opts.byokKey ?? undefined, deepgram_key: this.opts.deepgramKey ?? undefined }));
      res();
    }));
  }

  private setState(s: CallState) { this.state = s; this.ev.state(s); }

  private onMessage(m: { type: string; text?: string; audio_wav_b64?: string } & TurnDone) {
    // Typed text is captioned when sent; only speech needs the server's transcript.
    if (m.type === "break") { this.ev.pause?.((m as unknown as { reason: string }).reason); return; }
    if (m.type === "no_call") { const n = m as unknown as { reason: string; local_time: string }; this.ev.noCall?.(n.reason, n.local_time); return; }
    if (m.type === "card") { this.ev.card?.((m as unknown as { card: Card | null }).card); return; }
    if (m.type === "call") { const c = m as unknown as { call_id: string; stt: string }; this.ev.engine?.(c.stt); this.ev.started?.(c.call_id); return; }
    if (m.type === "engine") { this.ev.engine?.((m as unknown as { stt: string }).stt); return; }
    if (m.type === "listening") { if (!this.busy && this.state === "thinking") this.setState("listening"); return; }   // it was only noise
    if (m.type === "interrupt") { this.interrupted(); return; }
    if (m.type === "slow_down") { this.ev.slowDown?.(); this.setState("listening"); return; }
    if (m.type === "interim") {
      this.ev.interim?.(m.text ?? "");
      return;
    }
    if (m.type === "transcript") {
      this.answered = true;
      this.skip = false;
      if (m.text) clearTimeout(this.accident);
      this.ev.interim?.("");
      if (!this.typedPending) this.setState("thinking");      // streaming: the server decides when the caller has finished
    }
    if (m.type === "transcript" && m.text && !this.typedPending) this.ev.caption("caller", m.text);
    if (m.type === "transcript") this.typedPending = false;
    if ((m.type === "sentence" || m.type === "ack") && m.audio_wav_b64 && !this.skip) {
      if (m.type === "sentence" && m.text) this.ev.caption("agent", m.text);
      if (!this.opts.silent) { this.queue.push({ wav: m.audio_wav_b64, text: m.type === "sentence" ? m.text ?? "" : "" }); this.playNext(); }
    }
    if (m.type === "done") {
      this.ev.done(m);
      if (m.greeting) { this.greeted = true; if (!this.busy) this.endIntro(); }
      if (m.ended) {
        this.ending = true;
        setTimeout(() => this.hangup(), this.busy ? 20_000 : 1500);      // a long goodbye is heard to the end (afterClip)
      } else if (!this.busy) this.setState("listening");
    }
  }

  private get busy() { return !!this.playing || this.decoding || this.queue.length > 0; }

  private async playNext() {
    if (this.playing || this.decoding || !this.ctx || this.queue.length === 0) return;
    const { wav: b64, text } = this.queue.shift()!, id = ++this.playId;
    this.decoding = true;                               // set before the wait: two sentences arriving together must not overlap
    let buf: AudioBuffer | null = null;
    try { buf = await this.ctx.decodeAudioData(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)).buffer); } catch { /* a broken clip: go on */ }
    if (id !== this.playId) return;                     // stopped while decoding
    this.decoding = false;
    if (!buf) { this.afterClip(); return; }
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.connect(this.analyser!);
    this.playing = src;
    this.setState("talking");
    if (text) this.ev.speaking?.(text);                 // the second half of a split sentence has no text: the highlight stays
    src.onended = () => { if (id === this.playId) { this.playing = undefined; this.afterClip(); } };
    src.start();
    this.playStart = this.ctx.currentTime;
    this.send({ type: "playback", state: "start" });
    if (this.intro) {                                   // whatever happens to the sound, the microphone opens in the end
      clearTimeout(this.introTimer);
      this.introTimer = setTimeout(() => this.endIntro(), buf.duration * 1000 + 8000);
    }
  }

  private afterClip() {
    this.soundAt = this.ctx!.currentTime;
    if (this.queue.length) { this.playNext(); return; }
    this.send({ type: "playback", state: "end" });
    this.ev.speaking?.(null);
    if (this.ending) { setTimeout(() => this.hangup(), 700); return; }
    if (this.greeted) this.endIntro();
    if (this.state !== "ended") this.setState("listening");
  }

  private endIntro() {
    if (!this.intro) return;
    clearTimeout(this.introTimer);
    this.intro = false;
    this.send({ type: "intro_over" });
    this.ev.intro?.(false);
  }

  private silence() {
    if (this.busy && this.ctx) this.soundAt = this.ctx.currentTime;
    this.queue = [];
    this.playId++;
    this.decoding = false;
    try { this.playing?.stop(); } catch { /* already stopped */ }
    this.playing = undefined;
    this.ev.speaking?.(null);
  }

  /** The caller typed or pressed the button: stop speaking now and tell the server to skip the rest of the reply's audio. */
  stopSpeaking(trigger: "typed" | "hold") {
    const ms_in = this.playing ? Math.round((this.ctx!.currentTime - this.playStart) * 1000) : 0;
    const was = this.busy;
    this.silence();
    this.skip = true;
    this.send({ type: "barge_in", trigger, ms_in });
    if (was) this.send({ type: "playback", state: "end" });
    if (this.greeted) this.endIntro();
  }

  /** The server heard the caller say something real while the character was talking. */
  private interrupted() {
    this.skip = true;
    if (!this.busy) return;
    this.silence();
    this.send({ type: "playback", state: "end" });
    if (this.ending) { this.hangup(); return; }         // they said goodbye over ours
    this.setState("listening");
    clearTimeout(this.accident);
    this.accident = setTimeout(() => this.ev.accidents?.(++this.accidents), 6000);    // unless a turn follows
  }

  sendText(text: string) {
    if (!text.trim()) return;
    this.stopSpeaking("typed");
    this.ev.caption("caller", text);
    this.typedPending = true;
    this.setState("thinking");
    this.ws.send(JSON.stringify({ type: "text", text }));
  }

  async startMic(): Promise<void> {
    this.mic = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    const src = this.ctx!.createMediaStreamSource(this.mic);
    const s = this.mic.getAudioTracks()[0]?.getSettings?.() ?? {};      // what the browser really applied, not what we asked for
    await this.openMeter(s);
    this.send({ type: "mic", meter: !!this.meter, intro: this.intro, rate: this.ctx!.sampleRate, echo: s.echoCancellation, noise: s.noiseSuppression, gain: s.autoGainControl, browser: /Firefox|Edg|OPR|Chrome|Safari/.exec(navigator.userAgent)?.[0] ?? "other" });
    // ScriptProcessor is deprecated but universally available; 20 ms frames at the context rate.
    const frame = Math.pow(2, Math.round(Math.log2(this.ctx!.sampleRate * 0.02)));
    this.proc = this.ctx!.createScriptProcessor(frame, 1, 1);
    this.proc.onaudioprocess = (e) => {
      const seg = this.seg!, x = new Float32Array(e.inputBuffer.getChannelData(0));
      this.count(x, e.playbackTime);
      if (this.busy) this.soundAt = this.ctx!.currentTime;
      const learn = this.ctx!.currentTime - this.soundAt >= ECHO_TAIL;
      if (this.muted || this.intro || this.mode === "hold") {
        if (seg.reset()) this.control("speech_drop");
        if (this.mode === "hold" && this.pressed) this.sendAudio(this.down!.push(x));
        return;
      }
      const { event, audio } = seg.push(x, this.meter ? this.loudness() : undefined, learn);
      if (event === "start") {
        this.down = new Resampler16k(this.ctx!.sampleRate);
        this.answered = false;
        this.control("speech_start", { usual: seg.usual });
      }
      for (const a of audio) this.sendAudio(this.down!.push(a));
      if (event === "end" && this.meter) try { sessionStorage.setItem("mic-level", seg.usual.toFixed(4)); } catch { /* storage is off */ }
      if (event === "end") { this.sendAudio(this.down!.flush()); if (!this.answered && !this.busy) this.setState("thinking"); this.control("speech_end", { lost: this.lost, clipped: this.clipped }); }
      if (event === "drop") this.control("speech_drop");
    };
    this.seg = new Segmenter(this.ctx!.sampleRate);
    if (this.meter) {
      this.seg.threshold(RAW_THRESHOLD);
      // How loud this visitor was last time, on this microphone: one number, so others in the room are told apart from the first word.
      // Halved, for a quieter day.
      try { this.seg.usual = Math.min(0.1, Number(sessionStorage.getItem("mic-level")) || 0) / 2; } catch { /* storage is off */ }
    }
    src.connect(this.proc);
    this.proc.connect(this.ctx!.destination);
    if (!this.busy) this.setState("listening");
  }

  /** Automatic gain makes people across the room as loud as the caller, so loudness is read from a second, unprocessed copy of the
   *  microphone. Its sound is never sent. If the browser cannot do both at once, the processed level is used. */
  private async openMeter(wanted: MediaTrackSettings) {
    try {
      const m = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
      const now = this.mic!.getAudioTracks()[0].getSettings(), own = m.getAudioTracks()[0].getSettings();
      const kept = now.echoCancellation === wanted.echoCancellation && now.noiseSuppression === wanted.noiseSuppression && now.autoGainControl === wanted.autoGainControl;
      if (this.closed || own.autoGainControl !== false || !kept) { m.getTracks().forEach((t) => t.stop()); return; }
      this.meterMic = m;
      this.meter = this.ctx!.createAnalyser();
      this.meter.fftSize = 2048;
      this.ctx!.createMediaStreamSource(m).connect(this.meter);
    } catch { /* the processed level is used */ }
  }
  private loudness() {
    const b = new Float32Array(1024);
    this.meter!.getFloatTimeDomainData(b);
    return rms(b);
  }

  /** For the debug log: sound the page was too busy to take, and samples at the limit. */
  private count(x: Float32Array, at: number) {
    const step = x.length / this.ctx!.sampleRate;
    if (this.lastFrameAt && at - this.lastFrameAt > step * 1.5) this.lost += Math.round((at - this.lastFrameAt) / step) - 1;
    this.lastFrameAt = at;
    for (const v of x) if (Math.abs(v) > 0.99) this.clipped++;
  }

  /** Hold to talk: nothing is sent unless the button is down. */
  setMode(mode: "free" | "hold") { if (this.pressed) this.release(); this.mode = mode; }
  press() {
    if (this.mode !== "hold" || this.pressed || this.intro || !this.proc || this.closed) return;
    if (this.busy) this.stopSpeaking("hold");
    this.down = new Resampler16k(this.ctx!.sampleRate);
    this.answered = false;
    this.pressed = true;
    this.control("speech_start", { hold: true });
    this.setState("listening");
  }
  /** `tap`: too short to hold a word. It is dropped, not sent as a turn. */
  release(tap = false) {
    if (!this.pressed) return;
    this.pressed = false;
    if (tap) { this.control("speech_drop"); this.setState("listening"); return; }
    this.sendAudio(this.down!.flush());
    this.control("speech_end");
    this.setState("thinking");
  }

  private send(m: object) { if (this.ws.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(m)); }
  private control(type: "speech_start" | "speech_end" | "speech_drop", more: object = {}) { this.ev.hearing?.(type === "speech_start"); this.send({ type, ...more }); }
  /** 16 kHz mono 16-bit PCM, sent while the caller is still talking. */
  private sendAudio(x: Float32Array) {
    if (x.length && this.ws.readyState === WebSocket.OPEN) this.ws.send(toPcm16(x));
  }

  private tick = () => {
    if (this.analyser) {
      const d = new Uint8Array(this.analyser.fftSize);
      this.analyser.getByteTimeDomainData(d);
      let s = 0;
      for (const v of d) s += ((v - 128) / 128) ** 2;
      this.ev.level(Math.min(1, Math.sqrt(s / d.length) * 4));
    }
    this.raf = requestAnimationFrame(this.tick);
  };

  hangup() {
    if (this.closed) return;
    this.closed = true;
    cancelAnimationFrame(this.raf);
    try { this.ws.send(JSON.stringify({ type: "hangup" })); } catch { /* closed */ }
    this.ws?.close();
    clearTimeout(this.introTimer); clearTimeout(this.accident);
    this.mic?.getTracks().forEach((t) => t.stop());
    this.meterMic?.getTracks().forEach((t) => t.stop());
    this.proc?.disconnect();
    this.ctx?.close();
    this.setState("ended");
  }
}

export { DEFAULT_VAD };

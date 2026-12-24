import { DEFAULT_VAD, Vad, resampleTo16k, rms, toPcm16 } from "./vad";

export interface Hood {
  tools: string[]; verified_now: boolean; refused: boolean; refusal_reason: string | null;
  guard: "passed" | "blocked"; guard_reasons: string[]; action: string | null; latency_ms: number;
}
export interface TurnDone { text: string; timings_ms?: Record<string, number>; ended?: boolean; under_the_hood?: Hood; greeting?: boolean }
export type CallState = "connecting" | "listening" | "thinking" | "talking" | "ended";
export interface CallEvents {
  state(s: CallState): void;
  caption(who: "caller" | "agent", text: string): void;
  done(d: TurnDone): void;
  level(v: number): void;               // speaking amplitude 0..1 drives the avatar's mouth
  error(msg: string): void;
  pause?(reason: string): void;        // "taking a break": disabled, daily_cap, own_key_quota, rate_limit, time_limit
  slowDown?(): void;
}

const WS_BASE = () => `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}`;

/** One conversation: WebSocket + (optional) microphone with VAD + sequential audio playback. */
export class Call {
  private ws!: WebSocket;
  private ctx?: AudioContext;
  private analyser?: AnalyserNode;
  private queue: string[] = [];
  private playing?: AudioBufferSourceNode;
  private mic?: MediaStream;
  private proc?: ScriptProcessorNode;
  private chunks: Float32Array[] = [];
  private vad = new Vad();
  private raf = 0;
  muted = false;
  private typedPending = false;
  private closed = false;
  state: CallState = "connecting";

  constructor(private characterId: string, private ev: CallEvents, private opts: { caller?: string; tts?: string; trick?: boolean; silent?: boolean; byokKey?: string | null } = {}) {}

  connect(): Promise<void> {
    const q = new URLSearchParams();
    if (this.opts.caller) q.set("caller", this.opts.caller);
    if (this.opts.tts) q.set("tts", this.opts.tts);
    if (this.opts.trick) q.set("trick", "1");
    if (this.opts.byokKey) q.set("byok", "1");          // a flag only: the key itself goes in the first message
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
      if (this.opts.byokKey) this.ws.send(JSON.stringify({ type: "byok", key: this.opts.byokKey }));
      res();
    }));
  }

  private setState(s: CallState) { this.state = s; this.ev.state(s); }

  private onMessage(m: { type: string; text?: string; audio_wav_b64?: string } & TurnDone) {
    // Typed text is captioned when sent; only speech needs the server's transcript.
    if (m.type === "break") { this.ev.pause?.((m as unknown as { reason: string }).reason); return; }
    if (m.type === "slow_down") { this.ev.slowDown?.(); this.setState("listening"); return; }
    if (m.type === "transcript" && m.text && !this.typedPending) this.ev.caption("caller", m.text);
    if (m.type === "transcript") this.typedPending = false;
    if ((m.type === "sentence" || m.type === "ack") && m.audio_wav_b64) {
      if (m.type === "sentence" && m.text) this.ev.caption("agent", m.text);
      if (!this.opts.silent) { this.queue.push(m.audio_wav_b64); this.playNext(); }
    }
    if (m.type === "done") {
      this.ev.done(m);
      if (m.ended) setTimeout(() => this.hangup(), 4000);
      else if (!this.playing && this.queue.length === 0) this.setState("listening");
    }
  }

  private async playNext() {
    if (this.playing || !this.ctx || this.queue.length === 0) return;
    const b64 = this.queue.shift()!;
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
    const buf = await this.ctx.decodeAudioData(bytes.buffer);
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.connect(this.analyser!);
    this.playing = src;
    this.setState("talking");
    src.onended = () => {
      this.playing = undefined;
      if (this.queue.length) this.playNext();
      else if (this.state !== "ended") this.setState("listening");
    };
    src.start();
  }

  /** Barge-in: stop speaking now and tell the server to skip the rest of the reply's audio. */
  stopSpeaking() {
    this.queue = [];
    try { this.playing?.stop(); } catch { /* already stopped */ }
    this.playing = undefined;
    if (this.ws.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "barge_in" }));
  }

  sendText(text: string) {
    if (!text.trim()) return;
    this.stopSpeaking();
    this.ev.caption("caller", text);
    this.typedPending = true;
    this.setState("thinking");
    this.ws.send(JSON.stringify({ type: "text", text }));
  }

  async startMic(): Promise<void> {
    this.mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const src = this.ctx!.createMediaStreamSource(this.mic);
    // ScriptProcessor is deprecated but universally available; 20 ms frames at the context rate.
    const frame = Math.pow(2, Math.round(Math.log2(this.ctx!.sampleRate * 0.02)));
    this.proc = this.ctx!.createScriptProcessor(frame, 1, 1);
    this.proc.onaudioprocess = (e) => {
      if (this.muted) return;
      const data = new Float32Array(e.inputBuffer.getChannelData(0));
      const evt = this.vad.push(rms(data));
      if (evt === "start") {
        this.chunks = [];
        if (this.playing || this.queue.length) this.stopSpeaking();   // barge-in
      }
      if (this.vad.speaking || evt === "end") this.chunks.push(data);
      if (evt === "end") this.sendUtterance();
    };
    src.connect(this.proc);
    this.proc.connect(this.ctx!.destination);
    this.setState("listening");
  }

  private sendUtterance() {
    const total = this.chunks.reduce((n, c) => n + c.length, 0);
    const all = new Float32Array(total);
    let o = 0;
    for (const c of this.chunks) { all.set(c, o); o += c.length; }
    this.chunks = [];
    this.setState("thinking");
    this.ws.send(toPcm16(resampleTo16k(all, this.ctx!.sampleRate)));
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
    this.mic?.getTracks().forEach((t) => t.stop());
    this.proc?.disconnect();
    this.ctx?.close();
    this.setState("ended");
  }
}

export { DEFAULT_VAD };

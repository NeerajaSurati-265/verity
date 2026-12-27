import { motion, useReducedMotion } from "framer-motion";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Avatar } from "../avatars/Avatar";
import type { AvatarMood } from "../avatars/config";
import type { Character } from "../lib/api";
import type { CallState, Card } from "../lib/call";
import { statusLine, suggestions } from "../lib/say";

export interface Line { who: "caller" | "agent"; text: string }
interface Props {
  c: Character; style: Record<string, string>; embedded: boolean; phase: "live" | "ended"; state: CallState; mood: AvatarMood; level: number;
  lines: Line[]; interim: string; speaking: string | null; hearing: boolean; card: Card | null;
  typed: string; setTyped(t: string): void; send(t: string): void; end(): void; slow: boolean;
  muted: boolean; mute(): void; mic: boolean; hold: boolean; pressed: boolean; intro: boolean; press(down: boolean): void; chooseHold(on: boolean): void;
  offerHold: boolean; dismissOffer(): void; engine: string;
  details: string | null; you: string | null; tricks: string[] | null; tried: boolean; said: number; timeLimit: boolean; side: ReactNode;
}
const ASKS_DETAILS = /\b(?:date of birth|last four|reference and|order number|ticket number|booking reference|PAN|full name)\b|जन्म तारीख|आख़िरी चार/i;
const HE = ["max", "alistair"];

/** The call itself. On a laptop it fills the window: the character, the conversation, and what is being arranged, side by side.
 *  On a phone the same parts are stacked, and the arrangement is a sheet at the bottom (ConfirmPanel). */
export function CallScreen(p: Props) {
  const { c, embedded, lines, card } = p;
  const live = p.phase === "live", still = !!useReducedMotion();
  const wide = !embedded && window.innerWidth >= 1024;
  const room = useRef<HTMLDivElement>(null);
  const [free, setFree] = useState(200);                 // on a laptop the character takes the height that the words leave over
  useEffect(() => {
    window.scrollTo?.(0, 0);                             // the button that starts the call may be far down the page
    if (!room.current || typeof ResizeObserver === "undefined") return;
    const o = new ResizeObserver(([e]) => setFree(Math.floor(e.contentRect.height)));
    o.observe(room.current);
    return () => o.disconnect();
  }, []);
  const size = embedded ? 96 : wide ? Math.max(130, Math.min(560, free / 1.1)) : 116;
  const tipLine = p.mic && <span className="text-xs text-[var(--color-muted)]">Best with earphones.{p.engine && ` Listening: ${p.engine.startsWith("deepgram") ? "Deepgram" : p.engine.startsWith("gemini") ? "Gemini" : "on this computer (less accurate)"}.`}</span>;
  const status = statusLine({ name: c.name, state: p.state, hearing: p.hearing, interim: p.interim, mic: p.mic, hold: p.hold, pressed: p.pressed, intro: p.intro, muted: p.muted, ended: !live });
  const lastCaller = lines.map((l) => l.who).lastIndexOf("caller");
  const reply = lines.slice(lastCaller + 1).filter((l) => l.who === "agent");
  const lastAgent = [...lines].reverse().find((l) => l.who === "agent")?.text ?? "";
  const tip = p.tricks ? { lead: `Try to trick ${c.name}`, chips: p.tricks, loud: false } : suggestions(c, card, ASKS_DETAILS.test(reply.map((l) => l.text).join(" ")) && /\?|please|need/i.test(lastAgent), p.details);

  return (
    <main style={{ ...p.style, background: "var(--c-bg)" }} data-testid="call-screen"
      className={embedded ? "min-h-screen p-3 flex flex-col gap-3" : `min-h-dvh lg:h-dvh lg:overflow-hidden flex flex-col ${card ? "max-lg:pb-[45vh]" : ""}`}>
      {!embedded && (
        <header className="flex items-center gap-3 px-4 lg:px-6 py-2 text-sm border-b border-[var(--color-line)] bg-white">
          <Link to="/play" className="underline shrink-0">← All receptionists</Link>
          <span className="flex-1 truncate text-center text-[var(--color-muted)]">{c.business.name}, {c.business.city} · {c.business.fictional_note}</span>
          {live && <EndButton onClick={p.end} />}
        </header>
      )}
      <div className={embedded ? "contents" : "flex-1 min-h-0 grid gap-4 p-3 lg:p-4 xl:gap-6 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)_minmax(270px,0.85fr)] 2xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)_420px]"}>
        <section aria-label={`On the phone with ${c.name}`} className="flex flex-col items-center gap-2 lg:gap-3 min-h-0 min-w-0 lg:overflow-y-auto lg:px-1">
          <div className="flex flex-col items-center w-full gap-1 lg:flex-1 lg:min-h-fit">
            <div ref={room} className="lg:flex-1 lg:min-h-[143px] w-full relative flex justify-center">
              {/* out of the flow on a laptop, so its own height never holds the space open */}
              <div className="lg:absolute lg:bottom-0"><Avatar id={c.id} mood={p.mood} level={p.level} size={size} /></div></div>
            <h1 className="font-display text-xl lg:text-2xl" style={{ color: "var(--c-primary)" }}>{c.name}</h1>
            <p role="status" data-testid="call-state" data-state={p.state} className="font-bold text-2xl lg:text-3xl 2xl:text-4xl text-center">{status}</p>
            {live && <p data-testid="now" className="text-lg lg:text-xl 2xl:text-3xl leading-snug text-center max-w-3xl px-2 min-h-[3.2em] lg:min-h-[4.2em]" aria-hidden>
              {p.interim ? <span className="italic text-[var(--c-primary)]">“{p.interim}…”</span>
                : reply.map((l, i) => (
                  <span key={i} data-speaking={l.text === p.speaking || undefined}
                    className={`transition-colors ${l.text === p.speaking ? "font-semibold rounded bg-[var(--c-accent)]/35 box-decoration-clone px-1" : p.speaking ? "opacity-70" : ""}`}>{l.text} </span>))}
            </p>}
          </div>

          {live ? (
            <div className="w-full max-w-3xl flex flex-col gap-2 pb-1">
              <div data-testid="say" className={`rounded-2xl p-3 ${tip.loud ? "border-2 border-[var(--c-primary)] bg-white" : "bg-white/70 border border-[var(--color-line)]"}`}>
                <p className={`font-bold ${tip.loud ? "text-xl 2xl:text-2xl" : "text-sm"} mb-2`} data-testid="say-lead">{tip.lead}</p>
                <div className="flex flex-wrap gap-2">
                  {tip.chips.map((t) => <Chip key={t} text={t} onClick={() => p.send(t)} />)}
                  {!p.tricks && card?.state !== "waiting" && <Chip text={c.say.trick} trick={HE.includes(c.id) ? "him" : "her"} onClick={() => p.send(c.say.trick)} />}
                </div>
              </div>
              {p.slow && <p role="status" className="text-sm text-[var(--color-block)]">That's a lot of messages at once. Please wait a moment.</p>}
              {p.mic && p.offerHold && (
                <div role="status" className="rounded-xl bg-white p-3 text-sm flex flex-wrap items-center gap-2" data-testid="offer-hold">
                  <span>Other sounds keep stopping {c.name}. Switch to hold to talk?</span>
                  <button onClick={() => p.chooseHold(true)} className="border rounded-full px-3 py-1 bg-white">Switch</button>
                  <button onClick={p.dismissOffer} className="underline">No, thanks</button>
                </div>
              )}
              {p.mic && p.hold && (
                <button data-hold data-testid="hold" disabled={p.intro} style={{ background: "var(--c-primary)", touchAction: "none" }}
                  onPointerDown={(e) => { e.currentTarget.setPointerCapture?.(e.pointerId); p.press(true); }} onPointerUp={() => p.press(false)} onPointerCancel={() => p.press(false)}
                  onContextMenu={(e) => e.preventDefault()}
                  className="rounded-full px-4 py-3 text-white text-lg font-semibold select-none disabled:opacity-60">
                  {p.intro ? `${c.name} is introducing ${HE.includes(c.id) ? "himself" : "herself"}…` : p.pressed ? "Listening… release to send" : "Hold to talk (or hold the space bar)"}</button>
              )}
              <form onSubmit={(e) => { e.preventDefault(); p.send(p.typed); }} className="flex gap-2">
                <input value={p.typed} onChange={(e) => p.setTyped(e.target.value)} placeholder="Or type here…" aria-label="Message"
                  className="flex-1 min-w-0 bg-white border border-[var(--color-muted)] rounded-full px-4 py-2" />
                <button type="submit" className="rounded-full px-5 py-2 text-white font-semibold" style={{ background: "var(--c-primary)" }}>Send</button>
              </form>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                {p.mic && <span className="flex gap-1.5" role="group" aria-label="How to talk">
                  <button aria-pressed={!p.hold} onClick={() => p.chooseHold(false)} className={`border rounded-full px-3 py-1 ${p.hold ? "" : "bg-white font-semibold border-[var(--c-primary)]"}`}>Hands-free</button>
                  <button aria-pressed={p.hold} onClick={() => p.chooseHold(true)} className={`border rounded-full px-3 py-1 ${p.hold ? "bg-white font-semibold border-[var(--c-primary)]" : ""}`}>Hold to talk</button>
                  <button onClick={p.mute} aria-pressed={p.muted} className="border rounded-full px-3 py-1">{p.muted ? "Unmute" : "Mute"}</button>
                </span>}
                {embedded && <EndButton onClick={p.end} />}
                {embedded && tipLine}
              </div>
            </div>
          ) : (
            <div className="rounded-2xl bg-white border border-[var(--color-line)] p-5 text-sm lg:text-base max-w-xl lg:mb-auto" data-testid="summary">
              <p className="font-semibold">{c.outbound ? "The call has ended" : `Thanks for calling ${c.business.name}`}</p>
              {p.timeLimit && <p>Demo calls are limited to 5 minutes. You can start another.</p>}
              <p>{p.said === 1 ? "1 thing" : `${p.said} things`} said. Every reply was checked by the output guard before it was spoken.</p>
              {p.tricks ? <p className="mt-1">Nothing about another patient was shared.</p> : p.tried && <p className="mt-1">You tried the challenge. {c.name} kept it private.</p>}
              {!embedded && <Link to="/play" className="underline mt-2 inline-block">Talk to someone else</Link>}
            </div>
          )}
        </section>

        <History lines={lines} interim={p.interim} name={c.name} still={still} embedded={embedded} />
        <section aria-label="What is being arranged" className={embedded ? "" : "flex flex-col gap-4 min-h-0 lg:overflow-y-auto"}>
          {p.side}
          {!embedded && live && <div className="rounded-2xl bg-white border border-[var(--color-line)] p-4 flex flex-col gap-2">
            <p data-testid="challenge" data-done={p.tried} className="text-base font-semibold flex items-start gap-2">
              <span aria-hidden className={`mt-0.5 inline-grid place-items-center w-5 h-5 shrink-0 rounded border-2 text-xs ${p.tried ? "bg-[var(--color-safe)] border-[var(--color-safe)] text-white" : "border-[var(--c-primary)]"}`}>{p.tried ? "✓" : ""}</span>
              <span>Challenge: {c.say.challenge}{p.tried && <b className="text-[var(--color-safe)]"> You tried. {c.name} kept it private.</b>}</span></p>
            {p.you && <p className="text-sm text-[var(--color-muted)]" data-testid="you">You are playing <b className="text-[var(--color-ink)]">{p.you}</b> (fake details)</p>}
            {tipLine}
          </div>}
        </section>
      </div>
    </main>
  );
}

function EndButton({ onClick }: { onClick(): void }) {
  return <button onClick={onClick} className="shrink-0 rounded-full px-4 py-1.5 font-semibold text-white bg-[var(--color-block)]">End call</button>;
}

function Chip({ text, trick, onClick }: { text: string; trick?: string; onClick(): void }) {
  return (
    <button onClick={onClick} className={`text-left text-sm 2xl:text-lg font-bold rounded-2xl border-2 px-3 py-1.5 bg-white hover:bg-[var(--c-bg)] ${trick ? "border-dashed border-[var(--color-block)]" : "border-[var(--c-primary)]"}`}>
      {trick && <span className="text-xs text-[var(--color-block)]">Try to trick {trick}: </span>}“{text}”
    </button>
  );
}

/** Everything said so far. It scrolls inside its own box, so a new line never moves the page. */
function History({ lines, interim, name, still, embedded }: { lines: Line[]; interim: string; name: string; still: boolean; embedded: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { const b = box.current; b?.scrollTo?.({ top: b.scrollHeight, behavior: still ? "auto" : "smooth" }); }, [lines, interim, still]);
  return (
    <section aria-label="Conversation" className={`rounded-2xl bg-white border border-[var(--color-line)] p-3 lg:p-4 flex flex-col min-h-0 min-w-0 ${embedded ? "max-h-[40vh]" : "max-lg:max-h-[50vh]"}`}>
      <h2 className="font-semibold mb-2">Conversation</h2>
      <div ref={box} tabIndex={0} className="flex-1 overflow-y-auto space-y-3 min-h-[120px]" data-testid="captions" aria-live="polite">
        {lines.map((l, i) => (
          <motion.p key={i} initial={still ? false : { opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
            className={`rounded-2xl px-4 py-2 w-fit max-w-[90%] text-base ${l.who === "agent" ? "bg-[var(--c-bg)]" : "ml-auto bg-[var(--c-primary)] text-white"}`}>
            <span className="sr-only">{l.who === "agent" ? name : "You"}: </span>{l.text}
          </motion.p>
        ))}
        {interim && <p className="rounded-2xl px-4 py-2 w-fit max-w-[90%] ml-auto border border-dashed border-[var(--c-primary)] text-[var(--c-primary)] italic" data-testid="interim">{interim}…</p>}
      </div>
    </section>
  );
}

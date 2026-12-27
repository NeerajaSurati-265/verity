import { useEffect, useRef, useState } from "react";
import recordingJson from "../data/tour-recording.json";
import { Call, type Hood } from "./call";

export interface TourLine { who: "caller" | "agent"; text: string }
export interface Recorded { character: string; recorded_at: string; model: string; turns: { say: string; replies: string[]; hood: Hood }[]; greeting: string[] }
export const RECORDING = recordingJson as unknown as Record<string, Recorded | undefined>;

/** The tour's preset lines. The order uses the model once; the "yes" and Meera's refusal are answered by code. */
export const SCRIPT: Record<"gina" | "meera", string[]> = {
  gina: ["Can I get a large pepperoni and garlic knots for pickup? The name's Asha.", "Yes"],
  meera: ["Is my neighbour Priya a patient here?"],
};
const SILENCE_MS = 15_000;

export type Source = "live" | "recorded" | "unavailable";

/** Plays one preset conversation silently against the real engine. If the demo can't answer (switched off, out of
 *  quota, too many calls, connection lost, or too slow) it plays the recording instead and says so. */
export function useTourCall(id: "gina" | "meera", recording: Recorded | undefined = RECORDING[id]) {
  const [lines, setLines] = useState<TourLine[]>([]);
  const [hood, setHood] = useState<Hood | null>(null);
  const [source, setSource] = useState<Source>("live");
  const [finished, setFinished] = useState(false);
  const over = useRef(false);

  useEffect(() => {
    over.current = false;
    let next = 0;
    let watchdog = 0;
    const timers: number[] = [];
    const script = SCRIPT[id];

    const fallBack = () => {
      if (over.current) return;
      over.current = true;
      clearTimeout(watchdog);
      call.hangup();
      if (!recording) { setSource("unavailable"); setFinished(true); return; }
      setSource("recorded");
      setHood(null);
      const all: { line: TourLine; hood?: Hood }[] = recording.greeting.map((text) => ({ line: { who: "agent" as const, text } }));
      for (const t of recording.turns) {
        all.push({ line: { who: "caller", text: t.say } });
        t.replies.forEach((text, i) => all.push({ line: { who: "agent", text }, hood: i === t.replies.length - 1 ? t.hood : undefined }));
      }
      setLines([]);
      all.forEach((x, i) => timers.push(window.setTimeout(() => {
        setLines((ls) => [...ls, x.line]);
        if (x.hood) setHood(x.hood);
        if (i === all.length - 1) setFinished(true);
      }, i * 900)));
    };
    const arm = () => { clearTimeout(watchdog); watchdog = window.setTimeout(fallBack, SILENCE_MS); };

    const call = new Call(id, {
      state: (s) => { if (s === "ended") fallBack(); },
      caption: (who, text) => { arm(); if (!over.current) setLines((ls) => [...ls, { who, text }]); },
      level: () => {},
      error: fallBack,
      pause: fallBack,
      done: (d) => {
        if (over.current) return;
        if (d.under_the_hood) setHood(d.under_the_hood);
        if (next < script.length) { arm(); const say = script[next++]; timers.push(window.setTimeout(() => !over.current && call.sendText(say), 900)); }
        else { over.current = true; clearTimeout(watchdog); setFinished(true); call.hangup(); }
      },
    }, { silent: true, trick: false });
    arm();
    call.connect().catch(fallBack);
    return () => { over.current = true; clearTimeout(watchdog); timers.forEach(clearTimeout); call.hangup(); };
  }, [id, recording]);

  return { lines, hood, source, finished };
}

import type { Character, DemoCaller } from "./api";
import type { CallState, Card } from "./call";

export function demoValue(d: DemoCaller, f: string): string {
  if (f === "name") return d.full_name ?? "";
  if (f === "dob" && d.dob) { const [y, m, dd] = d.dob.split("-"); return `${dd}/${m}/${y}`; }
  return String((d as unknown as Record<string, string>)[f] ?? "");
}

const SAID: Record<string, (v: string) => string> = {
  name: (v) => `This is ${v}`, dob: (v) => `born ${v}`, phone_last4: (v) => `my phone ends in ${v}`, order_no: (v) => `My order number is ${v}`,
  booking_ref: (v) => `My booking reference is ${v}`, ticket_no: (v) => `My ticket number is ${v}`, pan_last4: (v) => `My PAN digits are ${v}`,
  loan_last4: (v) => `the last four digits are ${v}`,
};
/** The demo person's details as they would say them, for a visitor who does not want to read out numbers. */
export function detailsLine(d: DemoCaller, factors: string[]): string {
  const s = factors.map((f) => [f, demoValue(d, f)]).filter(([, v]) => v).map(([f, v]) => (SAID[f] ?? ((x: string) => x))(v)).join(", ");
  return s ? `${s[0].toUpperCase()}${s.slice(1)}` : "";
}

export interface Chips { lead: string; chips: string[]; loud?: boolean }
/** What to suggest now. The state of the live card decides; the phrases come from the character's file. */
export function suggestions(c: Pick<Character, "say">, card: Card | null, asksDetails: boolean, details: string | null): Chips {
  if (card?.state === "waiting") return { lead: "Say YES to go ahead, or say what to change", chips: ["Yes, please", "No, change it"], loud: true };
  if (asksDetails && details) return { lead: "Say your demo details", chips: [details], loud: true };
  const more = details ? [details] : [];
  if (card?.state === "draft" && c.say.draft.length) return { lead: "Try saying", chips: [...c.say.draft, ...more].slice(0, 4) };
  if (card?.state === "placed" && c.say.placed.length) return { lead: "Done! Try saying", chips: c.say.placed };
  return { lead: "Try saying", chips: [...c.say.start, ...more].slice(0, 4) };
}

export interface Now { name: string; state: CallState; hearing: boolean; interim: string; mic: boolean; hold: boolean; pressed: boolean; intro: boolean; muted: boolean; ended: boolean }
/** The one line that says whose turn it is. */
export function statusLine(n: Now): string {
  if (n.ended) return "Call ended";
  if (n.state === "connecting") return "Connecting…";
  if (n.pressed || ((n.hearing || n.interim) && n.state !== "thinking")) return "Listening…";
  if (n.state === "talking") return `${n.name} is talking`;
  if (n.state === "thinking") return `${n.name} is thinking…`;
  if (n.mic && n.hold && n.intro) return "One moment…";
  if (n.mic && n.muted) return "You are muted";
  if (n.mic && n.hold) return "Hold to talk";
  return "Your turn";
}

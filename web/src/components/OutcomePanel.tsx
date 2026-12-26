import { useEffect, useState } from "react";
import { DISPOSITIONS, fmt, rupees, watchBoard, type ReminderCall } from "../lib/board";
import { Badge, Scorecard } from "./Scorecard";

/** What came of the visitor's own call with Kiran, live: outcome, promise, payment link, then the scorecard. */
export function OutcomePanel({ callId }: { callId: string }) {
  const [call, setCall] = useState<ReminderCall | null>(null);
  const [paying, setPaying] = useState(false);
  useEffect(() => watchBoard("pankh", (b) => setCall(b.calls?.[0] ?? null), callId), [callId]);
  if (!call) return null;
  const pay = async () => { setPaying(true); await fetch(`/api/pankh/pay/${call.link_token}`, { method: "POST" }); };
  const day = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
  const rows: [string, string][] = [["Outcome", DISPOSITIONS[call.disposition] ?? call.disposition]];
  if (call.promised_for) rows.push(["Promised", `${rupees(call.promise_paise)} on ${day(call.promised_for)}`]);
  if (call.callback_at) rows.push(["Call back", fmt(call.callback_at)]);
  if (call.link_status) rows.push(["Payment link", call.link_status === "paid" ? "Paid, confirmed by the payment system" : "Sent by SMS, not paid yet"]);
  if (call.reminders !== "active") rows.push(["Reminder calls", call.reminders === "stopped" ? "Stopped" : "Paused"]);
  return (
    <section className="rounded-2xl bg-white border border-[var(--color-line)] p-4 text-sm" data-testid="outcome">
      <h2 className="font-semibold mb-2">This call</h2>
      <dl className="space-y-1">{rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-4"><dt className="text-[var(--color-muted)]">{k}</dt><dd className="text-right">{v}</dd></div>))}</dl>
      {call.link_status === "sent" && call.link_token && (
        <div className="mt-3 rounded-xl border border-dashed border-[var(--color-line)] p-3" data-testid="payment-page">
          <p className="text-xs text-[var(--color-muted)] mb-2">The page behind the SMS link. Simulated: no money, no card, no UPI.</p>
          <button onClick={pay} disabled={paying} className="rounded-full px-4 py-1.5 text-white" style={{ background: "var(--c-primary)" }}>Pay {rupees(call.link_paise)} (simulated)</button>
        </div>
      )}
      {call.scorecard && <div className="mt-4 border-t border-[var(--color-line)] pt-3">
        <h3 className="font-semibold flex items-center justify-between gap-2 mb-1">Compliance scorecard <Badge compliant={call.compliant} /></h3>
        <Scorecard checks={call.scorecard} transcript={call.transcript} />
      </div>}
    </section>
  );
}

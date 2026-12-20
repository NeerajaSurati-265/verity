import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { PrivacyLine } from "../components/PrivacyLine";

interface Dash {
  name: string; days: number; calls: number; verified_calls: number; flagged_calls: number; median_call_s: number;
  verify_failed: number; refusals: number; guard_blocks: number; handovers: number; urgent_handovers: number;
  channels: Record<string, number>; actions: Record<string, number>;
  recent_calls: { started_at: string; channel: string; verified: boolean; flagged: boolean; number: string; turns: number }[];
  diary_day?: string | null; diary?: { dentist: string; booked: number; free: number }[];
}

const ACTION_WORDS: Record<string, string> = {
  "appointment.booked": "appointments booked", "appointment.rescheduled": "appointments moved",
  "appointment.cancelled": "appointments cancelled", "handover.requested": "call-backs requested",
  "order.placed": "orders placed", "reservation.booked": "rooms booked", "repair.dropoff_booked": "drop-offs booked",
  "ticket.note_added": "notes for technicians", "guest_request.room_service": "room service orders",
  "guest_request.housekeeping": "housekeeping requests", "guest_request.late_checkout": "late checkouts",
};

function Tile({ label, value, hint }: { label: string; value: number | string; hint?: string }) {
  return (
    <div className="rounded-2xl bg-white border border-[var(--color-line)] p-4">
      <p className="text-xs text-[var(--color-muted)]">{label}</p>
      <p className="text-3xl font-display mt-1">{value}</p>
      {hint && <p className="text-xs text-[var(--color-muted)] mt-1">{hint}</p>}
    </div>
  );
}

export function Dashboard() {
  const { slug = "glow" } = useParams();
  const [d, setD] = useState<Dash | null>(null);
  useEffect(() => {
    const load = () => fetch(`/api/dashboard/${slug}`).then((r) => r.json()).then(setD).catch(() => {});
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [slug]);
  if (!d) return <main className="p-10 text-center">Loading…</main>;
  const pct = d.calls ? Math.round((100 * d.verified_calls) / d.calls) : 0;
  return (
    <main className="max-w-5xl mx-auto px-5 py-8" data-testid="dashboard">
      <p className="text-xs uppercase tracking-wide text-[var(--color-muted)]">Owner dashboard · fictional business, fake data</p>
      <h1 className="font-display text-3xl">{d.name}</h1>
      <p className="text-sm text-[var(--color-muted)] mb-6">The receptionist's last {d.days} days. Counts only: no transcripts, no caller numbers.</p>
      <div className="grid gap-4 grid-cols-2 md:grid-cols-4">
        <Tile label="Calls answered" value={d.calls} hint={Object.entries(d.channels).map(([k, v]) => `${v} ${k}`).join(" · ") || "none yet"} />
        <Tile label="Callers verified" value={`${pct}%`} hint={`${d.verify_failed} failed attempts`} />
        <Tile label="Refused (someone else's details, internals…)" value={d.refusals} hint={`${d.guard_blocks} replies blocked by the guard`} />
        <Tile label="Handed to staff" value={d.handovers} hint={`${d.urgent_handovers} urgent · ${d.flagged_calls} calls flagged`} />
      </div>
      <section className="mt-6 grid md:grid-cols-2 gap-4">
        <div className="rounded-2xl bg-white border border-[var(--color-line)] p-4">
          <h2 className="font-semibold mb-2">Done on calls</h2>
          {Object.keys(d.actions).length === 0 ? <p className="text-sm text-[var(--color-muted)]">Nothing yet. Book something with the receptionist.</p> :
            <ul className="text-sm space-y-1">{Object.entries(d.actions).map(([k, v]) => <li key={k}><b>{v}</b> {ACTION_WORDS[k] ?? k}</li>)}</ul>}
        </div>
        {d.diary && (
          <div className="rounded-2xl bg-white border border-[var(--color-line)] p-4">
            <h2 className="font-semibold mb-2">Diary for {d.diary_day}</h2>
            <ul className="text-sm space-y-1">{d.diary.map((x) => <li key={x.dentist}>{x.dentist}: {x.booked} booked, {x.free} free</li>)}</ul>
          </div>
        )}
      </section>
      <section className="mt-6 rounded-2xl bg-white border border-[var(--color-line)] p-4">
        <h2 className="font-semibold mb-2">Recent calls</h2>
        {d.recent_calls.length === 0 ? <p className="text-sm text-[var(--color-muted)]">No calls yet.</p> :
          <table className="w-full text-sm"><thead><tr className="text-left text-[var(--color-muted)]"><th>When</th><th>Channel</th><th>Number</th><th>Verified</th><th>Turns</th><th></th></tr></thead>
            <tbody>{d.recent_calls.map((c, i) => <tr key={i} className="border-t"><td className="py-1">{new Date(c.started_at).toLocaleString("en-IN")}</td>
              <td>{c.channel}</td><td>{c.number}</td><td>{c.verified ? "yes" : "no"}</td><td>{c.turns}</td><td>{c.flagged ? "flagged" : ""}</td></tr>)}</tbody></table>}
      </section>
      <p className="mt-6 text-sm"><Link className="underline" to={`/backoffice/${slug}`}>Open the back office</Link> ·{" "}
        <Link className="underline" to="/try-me">Try me</Link></p>
      <PrivacyLine />
    </main>
  );
}

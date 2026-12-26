import { useEffect, useState } from "react";
import { DISPOSITIONS, fmt, ownCalls, rupees, watchBoard, type Board, type ReminderCall } from "../lib/board";
import { Badge, Scorecard } from "./Scorecard";

const COLUMNS: [string, string[]][] = [["Paid", ["paid"]], ["Promise to pay", ["promise_to_pay"]], ["Callback", ["callback"]], ["Handover", ["handover"]],
  ["Wrong party", ["wrong_party"]], ["Opt out", ["opt_out"]], ["No outcome yet", ["none", "link_sent"]]];

const isoDay = (iso?: string) => (iso ? new Date(iso) : new Date()).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });

/** Pankh Finance's staff screen: a compliance summary, one column per outcome, and a scorecard for every call. */
export function CollectionsBoard() {
  const [b, setB] = useState<Board | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [mine, setMine] = useState<Record<number, ReminderCall>>({});
  const [range, setRange] = useState<{ start: string; end: string } | null>(null);
  useEffect(() => watchBoard("pankh", setB), []);
  useEffect(() => {
    const stops = ownCalls().map((id) => watchBoard("pankh", (x) => x.calls?.[0] && setMine((m) => ({ ...m, [x.calls![0].id]: x.calls![0] })), id));
    return () => stops.forEach((s) => s());
  }, []);
  if (!b?.calls) return <p className="text-sm text-[var(--color-muted)] mb-4">Loading the calls…</p>;
  const calls = b.calls, sum = b.compliance, days = range ?? { start: isoDay(calls[calls.length - 1]?.started_at), end: isoDay(calls[0]?.started_at) };
  const chosen = calls.find((c) => c.id === open);
  const link = (f: string) => `/api/backoffice/pankh/compliance?start=${days.start}&end=${days.end}&format=${f}`;
  return (
    <div className="mb-6 flex flex-col gap-4" data-testid="collections">
      {sum && <section className="rounded-2xl bg-white border border-[var(--color-line)] p-4" aria-labelledby="compliance-h">
        <h2 id="compliance-h" className="font-semibold mb-2">Compliance today</h2>
        <p className="text-sm">{sum.calls_today === 0 ? "No finished calls today. Answer one of Kiran's calls and it appears here."
          : <><b className="tabular-nums">{sum.calls_today}</b> {sum.calls_today === 1 ? "call" : "calls"}, <b className="tabular-nums">{sum.percent}%</b> with no failed check.</>}</p>
        {sum.failures.some((f) => f.count > 0) && <ul className="mt-2 text-sm text-[var(--color-block)]">{sum.failures.filter((f) => f.count > 0).map((f) =>
          <li key={f.id}>{f.title}: {f.count} failed</li>)}</ul>}
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <label>From <input type="date" value={days.start} onChange={(e) => setRange({ ...days, start: e.target.value })} className="border rounded px-2 py-1" /></label>
          <label>to <input type="date" value={days.end} onChange={(e) => setRange({ ...days, end: e.target.value })} className="border rounded px-2 py-1" /></label>
          <a className="underline" href={link("csv")} download>Export CSV</a><a className="underline" href={link("json")} download>Export JSON</a>
        </div>
      </section>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {COLUMNS.map(([title, kinds]) => {
          const rows = calls.filter((c) => kinds.includes(c.disposition));
          return (
            <section key={title} className="rounded-2xl bg-white border border-[var(--color-line)] p-3" data-testid={`column-${kinds[0]}`}>
              <h3 className="font-semibold text-sm mb-2">{title} <span className="text-xs text-[var(--color-muted)]">({rows.length})</span></h3>
              <ul className="space-y-2">{rows.map((c) => (
                <li key={c.id}><button onClick={() => setOpen(open === c.id ? null : c.id)} aria-pressed={open === c.id}
                  className={`w-full text-left text-xs rounded-xl border p-2 space-y-1 ${open === c.id ? "border-[var(--color-ink)]" : "border-[var(--color-line)]"}`}>
                  <span className="block font-medium">{c.borrower}</span>
                  <span className="block text-[var(--color-muted)]">{detail(c)}</span>
                  <Badge compliant={c.compliant} /></button></li>))}</ul>
            </section>);
        })}
      </div>
      {chosen && <section className="rounded-2xl bg-white border border-[var(--color-line)] p-4" data-testid="call-detail">
        <h2 className="font-semibold mb-2">Call to {chosen.borrower}, {fmt(chosen.started_at)}</h2>
        {chosen.scorecard ? <Scorecard key={chosen.id} checks={chosen.scorecard} transcript={mine[chosen.id]?.transcript} /> : <p className="text-sm">The scorecard is written when the call ends.</p>}
      </section>}
    </div>
  );
}

function detail(c: ReminderCall): string {
  if (c.disposition === "paid") return `${rupees(c.link_paise)}, confirmed`;
  if (c.promised_for) return `${rupees(c.promise_paise)} on ${c.promised_for}`;
  if (c.callback_at) return `Call at ${fmt(c.callback_at)}`;
  if (c.link_status) return `Link ${c.link_status}, ${rupees(c.link_paise)}`;
  return `${DISPOSITIONS[c.disposition] ?? c.disposition}, ${fmt(c.started_at)}`;
}

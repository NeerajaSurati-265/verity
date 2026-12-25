import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import { SECTIONS, describe, moveRecord, watchBoard, type Board } from "../lib/board";

/** Live staff board for one business. `compact` is the "see what the kitchen sees" side panel. */
export function BoardView({ slug, compact = false, callId }: { slug: string; compact?: boolean; callId?: string }) {
  const [b, setB] = useState<Board | null>(null);
  const [onlyCalls, setOnlyCalls] = useState(compact);
  useEffect(() => watchBoard(slug, setB, callId), [slug, callId]);
  if (!b) return <p className="text-sm text-[var(--color-muted)]">Connecting to the back office…</p>;

  const sections = SECTIONS.filter((s) => Array.isArray(b[s.key]) && (!callId || (b[s.key] as unknown[]).length > 0));
  return (
    <div className="flex flex-col gap-4" data-testid="board">
      {!compact && <label className="text-xs flex gap-2 items-center"><input type="checkbox" checked={onlyCalls}
        onChange={(e) => setOnlyCalls(e.target.checked)} />Only records made on a call (hide seed data)</label>}
      {sections.map((s) => {
        const rows = (b[s.key] as Board["orders"])!.filter((r) => !onlyCalls || r.from_call !== false);
        return (
          <section key={s.key} className="rounded-2xl bg-white border border-[var(--color-line)] p-4">
            <h3 className="font-semibold mb-2">{s.title} <span className="text-xs text-[var(--color-muted)]">({rows.length})</span></h3>
            {rows.length === 0 && <p className="text-xs text-[var(--color-muted)]">Nothing yet. Place one on a call and it appears here.</p>}
            <ul className="space-y-2">
              {rows.slice(0, compact ? 6 : 40).map((r) => (
                <motion.li key={r.id} layout
                  className="text-sm border border-[var(--color-line)] rounded-xl p-2 flex flex-wrap items-center gap-2" data-testid={`row-${s.key}`}>
                  <span className="flex-1 min-w-[12rem]">{describe(s.key, r)}</span>
                  <span className="text-xs rounded-full px-2 py-0.5 bg-[var(--color-paper)] border">{r.status.replace(/_/g, " ")}</span>
                  {s.kind && (b.transitions[s.kind]?.[r.status] ?? []).map((to) => (
                    <button key={to} onClick={() => moveRecord(slug, s.kind!, r.id, to)}
                      className="text-xs rounded-full px-2 py-0.5 text-white" style={{ background: "var(--c-primary)" }}>
                      → {to.replace(/_/g, " ")}</button>
                  ))}
                </motion.li>
              ))}
            </ul>
          </section>
        );
      })}
      {!compact && (
        <section className="rounded-2xl bg-white border border-[var(--color-line)] p-4 text-xs">
          <h3 className="font-semibold mb-2 text-sm">Outbox (events sent to the business's own system)</h3>
          <ul className="space-y-1">{b.outbox.slice(0, 12).map((o) => (
            <li key={o.id} className={o.status === "failed" ? "text-[var(--color-block)]" : ""}>
              {o.event_type} · {o.status}{o.attempts ? ` after ${o.attempts} tries` : ""}{o.last_error ? ` · ${o.last_error}` : ""}</li>
          ))}</ul>
        </section>
      )}
    </div>
  );
}

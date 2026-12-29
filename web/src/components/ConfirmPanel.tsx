import { motion, useReducedMotion } from "framer-motion";
import { useState } from "react";
import type { Card } from "../lib/call";
import { BoardView } from "./BoardView";

const STAFF: Record<string, string> = { cornerslice: "Kitchen ticket", glow: "Front-desk calendar", kensington: "Reservations board",
  fixit: "Repair board", maple: "CA inbox" };
const LOOK = {
  draft: "border-dashed border-[var(--color-line)]",
  waiting: "border-[var(--c-accent)]",
  placed: "border-[var(--c-primary)]",
};

/** What this caller is putting together: draft, waiting for a yes, then placed with its reference.
 *  The server builds every word on it (verity/cards.py). On a phone it is a sheet at the bottom of the screen. */
export function ConfirmPanel({ card, slug, callId }: { card: Card | null; slug: string; callId: string | null }) {
  const [open, setOpen] = useState(true);
  const still = useReducedMotion();
  if (!card) return null;
  return (
    <motion.section layout={still ? false : "position"} initial={still ? false : { opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }}
      aria-label={`${card.title}: ${card.status}`} data-testid="confirm-panel" data-state={card.state}
      className={`rounded-2xl bg-white border-2 p-4 text-sm ${LOOK[card.state]} max-lg:fixed max-lg:inset-x-0 max-lg:bottom-[var(--bar,0px)] max-lg:z-30 max-lg:rounded-b-none max-lg:shadow-2xl max-lg:max-h-[55vh] max-lg:overflow-y-auto`}>
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="w-full flex items-center gap-2 text-left">
        <span className="font-semibold flex-1">{card.title}</span>
        <motion.span key={card.status} role="status" initial={still ? false : { scale: 0.7 }} animate={{ scale: 1 }}
          className="text-xs rounded-full px-2.5 py-1 font-semibold"
          style={card.state === "placed" ? { background: "var(--c-primary)", color: "white" } : { background: "var(--c-bg)", color: "var(--c-ink)" }}>
          {card.state === "placed" ? "✓ " : ""}{card.status}</motion.span>
        <span aria-hidden className="lg:hidden">{open ? "▾" : "▴"}</span>
      </button>
      {open && <>
        <dl className="mt-3 space-y-1">
          {card.rows.map((r) => (
            <div key={r.label} className={`flex justify-between gap-4 ${r.label.startsWith("Total") ? "font-semibold border-t border-[var(--color-line)] pt-1" : ""}`}>
              <dt className={r.label.startsWith("Total") ? "" : "text-[var(--color-muted)]"}>{r.label}</dt>
              <dd className="text-right">{r.value}</dd>
            </div>
          ))}
        </dl>
        {card.ref && <p className="mt-3">Reference <b data-testid="card-ref">{card.ref}</b></p>}
        {card.state === "waiting" && <p className="mt-3 text-xs text-[var(--color-muted)]">Nothing is saved until you say yes.</p>}
        {card.state === "placed" && callId && slug !== "pankh" && (
          <div className="mt-4 border-t border-[var(--color-line)] pt-3" data-testid="staff-copy">
            <p className="text-xs text-[var(--color-muted)] mb-2">{STAFF[slug] ?? "Staff screen"}, live. The staff see yours like this:</p>
            <BoardView slug={slug} compact callId={callId} />
          </div>
        )}
      </>}
    </motion.section>
  );
}

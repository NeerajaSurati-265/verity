import { useState } from "react";
import type { Check } from "../lib/board";

const LOOK = {
  pass: { mark: "✓", word: "Pass", cls: "text-[#1f6b43]" },
  fail: { mark: "✕", word: "Fail", cls: "text-[var(--color-block)] font-semibold" },
  not_applicable: { mark: "–", word: "Not applicable", cls: "text-[var(--color-muted)]" },
};

export function Badge({ compliant }: { compliant: boolean | null }) {
  if (compliant === null) return <span className="text-xs rounded-full px-2 py-0.5 border">Call in progress</span>;
  return <span data-testid="badge" className="text-xs rounded-full px-2 py-0.5 font-semibold text-white" style={{ background: compliant ? "#1f6b43" : "var(--color-block)" }}>
    {compliant ? "✓ All checks passed" : "✕ Check failed"}</span>;
}

/** One call's compliance checks, written by code after the call. Choosing a check marks the turns that show it. */
export function Scorecard({ checks, transcript }: { checks: Check[]; transcript?: { who: string; text: string }[] | null }) {
  const [on, setOn] = useState<string | null>(null);
  const turns = checks.find((c) => c.id === on)?.turns ?? [];
  const choose = (c: Check) => {
    setOn(on === c.id ? null : c.id);
    if (on !== c.id && c.turns.length) setTimeout(() => document.getElementById(`turn-${c.turns[0]}`)?.scrollIntoView?.({ block: "nearest", behavior: "smooth" }), 0);
  };
  return (
    <div data-testid="scorecard">
      <ol className="divide-y divide-[var(--color-line)]">
        {checks.map((c, i) => (
          <li key={c.id}>
            <button onClick={() => choose(c)} aria-pressed={on === c.id} data-testid={`check-${c.id}`} data-result={c.result}
              className={`w-full text-left py-2 px-1 grid grid-cols-[1.25rem_1fr_auto] gap-x-2 text-sm ${on === c.id ? "bg-[var(--color-paper)]" : ""}`}>
              <span className="text-[var(--color-muted)] tabular-nums">{i + 1}</span>
              <span>{c.title}</span>
              <span className={`text-xs ${LOOK[c.result].cls}`}><span aria-hidden>{LOOK[c.result].mark} </span>{LOOK[c.result].word}</span>
              <span className="col-start-2 col-span-2 text-xs text-[var(--color-muted)]">{c.evidence}</span>
            </button>
          </li>
        ))}
      </ol>
      {transcript ? (
        <ol className="mt-3 max-h-72 overflow-y-auto space-y-1 text-xs border-t border-[var(--color-line)] pt-3" aria-label="Transcript">
          {transcript.map((t, i) => (
            <li key={i} id={`turn-${i + 1}`} data-highlight={turns.includes(i + 1)}
              className={`rounded-lg px-2 py-1 ${turns.includes(i + 1) ? "bg-[#fbe7b8] outline outline-2 outline-[#c98a16]" : ""}`}>
              <b className="tabular-nums">{i + 1} {t.who === "agent" ? "Kiran" : "Person"}:</b> {t.text}</li>
          ))}
        </ol>
      ) : <p className="mt-2 text-xs text-[var(--color-muted)]">The words of a call are shown only to the visitor who had it.</p>}
      <p className="mt-3 text-xs text-[var(--color-muted)]">Written by code from the call's log, not by the AI. A demo, not legal advice.</p>
    </div>
  );
}

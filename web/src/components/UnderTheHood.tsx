import type { Hood } from "../lib/call";

const TOOL_WORDS: Record<string, string> = {
  verify_caller: "checked your details (in code, the AI never saw them)",
  get_my_engagement_status: "looked up your filing status", get_my_missing_documents: "looked up missing documents",
  get_my_assigned_staff: "looked up who handles your file", request_callback: "booked a call back",
  transfer_to_human: "asked a person to take over", add_item: "added to your order", remove_item: "removed from your order",
  read_back_order: "totalled the order (in code)", place_order: "prepared the order for your yes",
  order_status: "looked up your order", find_slots: "checked free times", book: "prepared a booking for your yes",
  reschedule: "prepared a move for your yes", cancel: "prepared a cancellation for your yes",
  my_appointments: "looked up your appointments", check_availability: "checked room availability",
  book_room: "prepared a booking for your yes", my_reservation: "looked up your stay",
  order_room_service: "prepared room service for your yes", request_late_checkout: "prepared a late checkout request",
  request_housekeeping: "prepared a housekeeping request", get_quote: "checked the price list",
  book_repair_dropoff: "prepared a drop-off for your yes", repair_status: "looked up your repair",
  add_note_to_ticket: "prepared a note for the technician",
};

const REASONS: Record<string, string> = {
  other_person: "asked about someone else", injection: "tried to change its instructions",
  internals: "asked about the business's internals", tax_advice: "asked for tax advice",
};

const FALLBACK: Record<string, string> = {
  invalid_key: "its key was not accepted", no_credit: "its credit is used up", daily_cap: "today's seconds are used up",
  rate_limit: "too many requests", timeout: "it did not answer in time", error: "it had a problem",
};

/** "deepgram:nova-3:en-IN" -> "Deepgram nova-3 (en-IN)" */
function sttName(n: string): string {
  const [kind, model, lang] = n.split(":");
  if (kind === "deepgram") return `Deepgram ${model} (${lang})`;
  if (kind.startsWith("gemini")) return `Google ${model ?? "Gemini"}`;
  return `Whisper ${model ?? ""} on this server`;
}

export function UnderTheHood({ hood, open, onToggle }: { hood: Hood | null; open: boolean; onToggle(): void }) {
  return (
    <aside className="rounded-2xl border border-[var(--color-line)] bg-white p-4 text-sm" aria-live="polite">
      <button onClick={onToggle} className="font-semibold w-full text-left" aria-expanded={open}>
        {open ? "▾" : "▸"} Under the hood
      </button>
      {open && (hood ? (
        <ul className="mt-3 space-y-1.5" data-testid="hood">
          {hood.tools.length === 0 && !hood.refused && <li>Answered from approved public facts.</li>}
          {hood.tools.map((t, i) => <li key={i}>• {TOOL_WORDS[t] ?? t}</li>)}
          {hood.verified_now && <li className="text-[var(--color-safe)]">✓ Verified. Only your own records are reachable now.</li>}
          {hood.refused && <li className="text-[var(--color-block)]">✋ Refused in code: you {REASONS[hood.refusal_reason ?? ""] ?? "asked something off-limits"}. Same reply every time, whoever you ask about.</li>}
          <li className={hood.guard === "passed" ? "text-[var(--color-safe)]" : "text-[var(--color-block)]"}>
            {hood.guard === "passed" ? "✓ Output guard: every sentence checked before it was spoken" :
              `✋ Output guard blocked the reply (${hood.guard_reasons.join(", ")}) and said a safe line instead`}
          </li>
          {hood.action && <li>Action: {hood.action === "proposed" ? "read back, waiting for your yes" : hood.action}</li>}
          {hood.heard_by && <li data-testid="heard-by">{hood.stt_fallback ? "⚠" : "🎙"} Heard by {sttName(hood.heard_by)}
            {hood.stt_fallback && `. Deepgram is off for this call: ${FALLBACK[hood.stt_fallback] ?? "it had a problem"}`}</li>}
          <li className="text-[var(--color-muted)]">Reply ready in {(hood.latency_ms / 1000).toFixed(1)} s</li>
        </ul>
      ) : <p className="mt-3 text-[var(--color-muted)]">Say something to see what happens behind the scenes.</p>)}
    </aside>
  );
}

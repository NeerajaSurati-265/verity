export type Row = Record<string, unknown> & { id: number; status: string };
export interface Board {
  business: string; name: string; fictional: boolean;
  transitions: Record<string, Record<string, string[]>>;
  orders?: Row[]; appointments?: Row[]; reservations?: Row[]; requests?: Row[]; tickets?: Row[];
  callbacks?: Row[]; handovers?: Row[];
  outbox: { id: number; event_type: string; status: string; attempts: number; last_error: string | null }[];
}

/** Which board lists are staff-movable, and under which kind name the server knows them. */
export const SECTIONS: { key: keyof Board; kind: string | null; title: string }[] = [
  { key: "orders", kind: "order", title: "Orders" },
  { key: "appointments", kind: "appointment", title: "Appointments" },
  { key: "reservations", kind: null, title: "Reservations" },
  { key: "requests", kind: "request", title: "Guest requests" },
  { key: "tickets", kind: "ticket", title: "Repair tickets" },
  { key: "callbacks", kind: "callback", title: "Callbacks" },
  { key: "handovers", kind: "handover", title: "Handover tickets" },
];

export const rupees = (paise: unknown) =>
  typeof paise === "number" ? `₹${(paise / 100).toLocaleString("en-IN", { maximumFractionDigits: 0 })}` : "";

/** One line that says what a record is, for a staff card. */
export function describe(key: string, r: Row): string {
  const items = Array.isArray(r.items) ? (r.items as { qty?: number; name?: string; size?: string }[])
    .map((i) => `${i.qty ?? 1} x ${i.size ? i.size + " " : ""}${i.name ?? ""}`).join(", ") : "";
  switch (key) {
    case "orders": return `${r.order_no} · ${r.customer_name ?? ""} · ${items} · ${r.fulfilment} · ${rupees(r.total_paise)}`;
    case "appointments": return `${r.patient} · ${r.treatment} · ${r.dentist} · ${fmt(r.starts_at)}`;
    case "reservations": return `${r.booking_ref} · ${r.guest} · ${r.room_type} ${r.room_no ?? ""} · ${r.check_in} to ${r.check_out}`;
    case "requests": return `${String(r.kind).replace("_", " ")} · room ${r.room_no ?? "?"} · ${r.guest} ${r.total_paise ? "· " + rupees(r.total_paise) : ""}`;
    case "tickets": return `${r.ticket_no} · ${r.customer} · ${r.device}: ${r.issue}`;
    case "callbacks": return `${r.caller} · ${r.reason}`;
    case "handovers": return `${r.urgency === "urgent" ? "URGENT · " : ""}${r.reason}${r.summary ? " · " + r.summary : ""}`;
  }
  return String(r.id);
}

function fmt(v: unknown): string {
  if (typeof v !== "string") return "";
  const d = new Date(v);
  return d.toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
}

/** `callId`: only the records that call wrote (the server filters), for the copy beside a conversation. */
export function watchBoard(slug: string, on: (b: Board) => void, callId?: string): () => void {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/backoffice/${slug}${callId ? `?call=${encodeURIComponent(callId)}` : ""}`);
  ws.onmessage = (m) => on(JSON.parse(m.data));
  return () => ws.close();
}

export async function moveRecord(slug: string, kind: string, id: number, to: string): Promise<boolean> {
  const r = await fetch(`/api/backoffice/${slug}/move`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind, id, to }),
  });
  return r.ok;
}

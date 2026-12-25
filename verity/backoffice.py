"""Staff screens' data and status moves (/backoffice/<slug>). Fictional businesses, fake data.

What the receptionist committed shows up here at once; staff move it through its states, and the new
state is what the verified caller hears next time (the agent's tools read these same rows). Every move
is checked against the allowed transitions and recorded as an outbox event (the trail of staff moves), sent to the business's webhook via the outbox.

Demo only: there is no staff login. A real deployment needs one (docs/self-host.md).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import psycopg
from psycopg.types.json import Jsonb

# kind -> (table, {from_status: {allowed to_status}})
TRANSITIONS: dict[str, tuple[str, dict[str, set[str]]]] = {
    "order": ("orders", {"new": {"preparing", "cancelled"}, "preparing": {"ready", "cancelled"},
                         "ready": {"done"}, "done": set(), "cancelled": set()}),
    "appointment": ("appointments", {"booked": {"confirmed", "rejected", "cancelled"},
                                     "confirmed": {"completed", "cancelled"}, "rejected": set(),
                                     "cancelled": set(), "completed": set()}),
    "request": ("guest_requests", {"new": {"in_progress", "declined"}, "in_progress": {"done"},
                                   "done": set(), "declined": set()}),
    "ticket": ("repair_tickets", {"received": {"diagnosing"}, "diagnosing": {"waiting_for_parts", "ready_for_pickup"},
                                  "waiting_for_parts": {"ready_for_pickup"}, "ready_for_pickup": {"collected"},
                                  "collected": set()}),
    "handover": ("handover_tickets", {"open": {"called_back", "closed"}, "called_back": {"closed"}, "closed": set()}),
    "callback": ("callbacks", {"pending": {"completed", "cancelled"}, "completed": set(), "cancelled": set()}),
}
_HAS_UPDATED = {"orders", "appointments", "guest_requests", "repair_tickets"}

BUSINESSES = {"cornerslice", "glow", "kensington", "fixit", "maple"}


class TransitionError(ValueError):
    pass


def _firm(conn, slug: str) -> tuple[int, str]:
    if slug == "maple":
        row = conn.execute("SELECT id, name FROM firms WHERE name = 'Maple & Co. Chartered Accountants'").fetchone()
    else:
        row = conn.execute("SELECT id, name FROM firms WHERE slug = %s", (slug,)).fetchone()
    if row is None:
        raise KeyError(slug)
    return row


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def _rows(conn, sql: str, args) -> list[dict]:
    cur = conn.execute(sql, args)
    cols = [d.name for d in cur.description]
    return [{c: _iso(v) for c, v in zip(cols, r)} for r in cur.fetchall()]


_RECORD_KEYS = {"orders": "order_id", "appointments": "appointment_id", "reservations": "reservation_id",
                "requests": "request_id", "tickets": "ticket_id", "callbacks": "callback_id"}


def call_board(conn: psycopg.Connection, slug: str, call_id: str) -> dict:
    """What the staff screen shows about ONE call: only the records that call wrote. This is the copy a caller
    sees beside the conversation, so everyone else's rows never leave the server."""
    firm_id, _ = _firm(conn, slug)
    ids: dict[str, set] = {k: set() for k in _RECORD_KEYS}
    for event, p in conn.execute("SELECT event_type, payload FROM outbox WHERE firm_id = %s AND payload->>'call_id' = %s",
                                 (firm_id, call_id)).fetchall():
        for section, key in _RECORD_KEYS.items():
            if key in p and not event.startswith("handover"):
                ids[section].add(p[key])
    full = board(conn, slug, limit=None)
    out = {k: full[k] for k in ("business", "name", "fictional")}
    out |= {k: [r for r in full[k] if r["id"] in ids[k]] for k in _RECORD_KEYS if k in full}
    return out | {"transitions": {}, "outbox": []}


def board(conn: psycopg.Connection, slug: str, limit: int | None = 60) -> dict:
    """Everything one business's staff screen shows."""
    firm_id, name = _firm(conn, slug)
    out: dict = {"business": slug, "name": name, "fictional": True,
                 "transitions": {k: {f: sorted(t) for f, t in m.items()} for k, (_, m) in TRANSITIONS.items()}}
    if slug == "cornerslice":
        out["orders"] = _rows(conn, "SELECT id, order_no, customer_name, items, total_paise, fulfilment, address,"
                                    " status::text AS status, created_at, (idempotency_key NOT LIKE 'seed:%%') AS from_call"
                                    " FROM orders WHERE firm_id = %s ORDER BY created_at DESC LIMIT %s", (firm_id, limit))
    elif slug == "glow":
        out["appointments"] = _rows(conn, "SELECT a.id, c.full_name AS patient, s.starts_at, d.name AS dentist, a.treatment,"
                                          " a.status::text AS status, (a.idempotency_key NOT LIKE 'seed:%%') AS from_call"
                                          " FROM appointments a JOIN customers c ON c.id = a.customer_id"
                                          " JOIN slots s ON s.id = a.slot_id JOIN dentists d ON d.id = s.dentist_id"
                                          " WHERE a.firm_id = %s ORDER BY (a.idempotency_key NOT LIKE 'seed:%%') DESC,"
                                          " s.starts_at LIMIT %s", (firm_id, limit))
    elif slug == "kensington":
        out["reservations"] = _rows(conn, "SELECT r.id, r.booking_ref, c.full_name AS guest, t.name AS room_type, r.room_no,"
                                          " r.check_in, r.check_out, r.guests, r.total_paise, r.status::text AS status,"
                                          " (r.idempotency_key NOT LIKE 'seed:%%') AS from_call FROM reservations r"
                                          " JOIN customers c ON c.id = r.customer_id JOIN room_types t ON t.id = r.room_type_id"
                                          " WHERE r.firm_id = %s ORDER BY (r.idempotency_key NOT LIKE 'seed:%%') DESC,"
                                          " r.check_in LIMIT %s", (firm_id, limit))
        out["requests"] = _rows(conn, "SELECT g.id, g.kind::text AS kind, r.room_no, c.full_name AS guest, g.details,"
                                      " g.total_paise, g.status::text AS status, g.created_at FROM guest_requests g"
                                      " JOIN reservations r ON r.id = g.reservation_id JOIN customers c ON c.id = r.customer_id"
                                      " WHERE g.firm_id = %s ORDER BY g.created_at DESC LIMIT %s", (firm_id, limit))
    elif slug == "fixit":
        out["tickets"] = _rows(conn, "SELECT t.id, t.ticket_no, c.full_name AS customer, t.device, t.issue, t.quote_paise,"
                                     " t.status::text AS status, t.dropoff_at, t.notes, (t.idempotency_key NOT LIKE 'seed:%%')"
                                     " AS from_call FROM repair_tickets t JOIN customers c ON c.id = t.customer_id"
                                     " WHERE t.firm_id = %s ORDER BY t.updated_at DESC LIMIT %s", (firm_id, limit))
    elif slug == "maple":
        out["callbacks"] = _rows(conn, "SELECT cb.id, coalesce(c.full_name, 'Unverified caller') AS caller, cb.reason,"
                                       " cb.requested_at, cb.status::text AS status FROM callbacks cb"
                                       " LEFT JOIN clients c ON c.id = cb.client_id WHERE cb.firm_id = %s"
                                       " ORDER BY cb.requested_at DESC LIMIT %s", (firm_id, limit))
    if slug != "maple":
        out["handovers"] = _rows(conn, "SELECT id, reason, summary, urgency, callback_expected, verified,"
                                       " status::text AS status, created_at FROM handover_tickets WHERE firm_id = %s"
                                       " ORDER BY created_at DESC LIMIT %s", (firm_id, limit))
    out["outbox"] = _rows(conn, "SELECT id, event_type, status::text AS status, attempts, last_error, created_at,"
                                " delivered_at FROM outbox WHERE firm_id = %s ORDER BY id DESC LIMIT 30", (firm_id,))
    return out


def move(conn: psycopg.Connection, slug: str, kind: str, record_id: int, to: str) -> dict:
    """Move one record to a new status (staff action). `conn` is a verity_staff connection."""
    if kind not in TRANSITIONS:
        raise TransitionError(f"unknown kind {kind!r}")
    firm_id, _ = _firm(conn, slug)
    table, allowed = TRANSITIONS[kind]
    now = datetime.now(timezone.utc)
    with conn.transaction():
        row = conn.execute(f"SELECT status::text FROM {table} WHERE id = %s AND firm_id = %s FOR UPDATE",
                           (record_id, firm_id)).fetchone()
        if row is None:
            raise TransitionError("not found")
        if to not in allowed.get(row[0], set()):
            raise TransitionError(f"{row[0]} -> {to} is not allowed")
        sets = "status = %s" + (", updated_at = %s" if table in _HAS_UPDATED else "")
        args = [to] + ([now] if table in _HAS_UPDATED else [])
        conn.execute(f"UPDATE {table} SET {sets} WHERE id = %s", (*args, record_id))
        if kind == "appointment" and to in ("rejected", "cancelled"):
            conn.execute("UPDATE slots SET status = 'free' WHERE id = (SELECT slot_id FROM appointments WHERE id = %s)",
                         (record_id,))
        idem = f"staff:{kind}:{record_id}:{to}:{uuid.uuid4().hex[:8]}"
        conn.execute("INSERT INTO outbox (firm_id, event_type, payload, idempotency_key) VALUES (%s, %s, %s, %s)",
                     (firm_id, f"{kind}.status_changed", Jsonb({"id": record_id, "from": row[0], "to": to}), idem))
    return {"id": record_id, "from": row[0], "to": to}


def board_json(conn, slug: str) -> str:
    return json.dumps(board(conn, slug), default=str)

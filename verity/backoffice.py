"""Staff screens' data and status moves (/backoffice/<slug>). Fictional businesses, fake data.

What the receptionist committed shows up here at once; staff move it through its states, and the new
state is what the verified caller hears next time (the agent's tools read these same rows). Every move
is checked against the allowed transitions and recorded as an outbox event (the trail of staff moves), sent to the business's webhook via the outbox.

Demo only: there is no staff login. A real deployment needs one (docs/self-host.md).
"""

from __future__ import annotations

import csv
import io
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

BUSINESSES = {"cornerslice", "glow", "kensington", "fixit", "maple", "pankh"}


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


def call_board(conn: psycopg.Connection, slug: str, call_id: str, now: datetime | None = None) -> dict:
    """What the staff screen shows about ONE call: only the records that call wrote. This is the copy a caller
    sees beside the conversation, so everyone else's rows never leave the server."""
    firm_id, _ = _firm(conn, slug)
    if slug == "pankh":
        b = board(conn, slug, now=now, call_id=call_id)
        return b | {"handovers": [], "transitions": {}, "outbox": []}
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


_CALLS = """SELECT cc.id, c.full_name AS borrower, 'XXXXXX' || right(l.loan_no, 4) AS account, l.product, l.emi_paise, l.due_date, l.status AS loan_status, l.reminders,
 cc.disposition, cc.callback_at, cc.started_at, cc.compliant, cc.scorecard, p.amount_paise AS promise_paise, p.promised_for, k.status AS link_status, k.amount_paise AS link_paise{own}
 FROM collection_calls cc JOIN loans l ON l.id = cc.loan_id JOIN customers c ON c.id = l.customer_id JOIN call_logs cl ON cl.call_id = cc.call_id
 LEFT JOIN LATERAL (SELECT amount_paise, promised_for FROM promises_to_pay WHERE call_id = cc.call_id ORDER BY id DESC LIMIT 1) p ON true
 LEFT JOIN LATERAL (SELECT status, amount_paise, token FROM payment_links WHERE call_id = cc.call_id ORDER BY id DESC LIMIT 1) k ON true
 WHERE cc.firm_id = %s"""


def _collections(conn, firm_id: int, limit: int | None, now: datetime | None, call_id: str | None) -> dict:
    """Pankh Finance: the calls and their scorecards. Only whoever holds a call's id (the visitor who had that call)
    gets its transcript, its payment page and, until the borrower was verified, nothing about the account."""
    from zoneinfo import ZoneInfo
    from verity import compliance
    if call_id is None:
        rows = _rows(conn, _CALLS.format(own="") + " ORDER BY cc.id DESC LIMIT %s", (firm_id, limit))
    else:
        rows = _rows(conn, _CALLS.format(own=", cl.transcript, k.token AS link_token, (cl.verified_customer_id IS NOT NULL) AS verified") + " AND cc.call_id = %s", (firm_id, call_id))
        for r in rows:
            if not r["verified"]:
                r |= {k: None for k in ("borrower", "account", "product", "emi_paise", "due_date", "loan_status", "promise_paise", "promised_for", "link_paise", "link_status",
                                          "link_token")}
    out = {"calls": rows}
    if call_id is None:
        out["compliance"] = compliance.summary(conn, firm_id, (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("Asia/Kolkata")).date())
    return out


def compliance_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()


def reset_borrower(admin: psycopg.Connection, phone: str, now: datetime) -> None:
    """The demo's "start again" button: the borrower on this phone can be called again. Finished calls, their outcomes and
    their scorecards stay as they were."""
    with admin.transaction():
        ids = [r[0] for r in admin.execute("UPDATE loans SET status = 'due', paid_at = NULL, reminders = 'active', updated_at = %s WHERE customer_id IN"
                                           " (SELECT c.id FROM customers c JOIN firms f ON f.id = c.firm_id WHERE f.slug = 'pankh' AND c.phone = %s) RETURNING id", (now, phone))]
        for table in ("promises_to_pay", "payment_links"):
            admin.execute(f"UPDATE {table} SET cleared = true WHERE loan_id = ANY(%s)", (ids,))


def board(conn: psycopg.Connection, slug: str, limit: int | None = 60, now: datetime | None = None, call_id: str | None = None) -> dict:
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
    elif slug == "pankh":
        out |= _collections(conn, firm_id, limit, now, call_id)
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

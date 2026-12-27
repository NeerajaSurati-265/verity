"""The action pipeline: the only way a caller's words become a record.

  1. A write tool (place_order, book, book_room, ...) validates its input in
     code and returns a read-back; the record is NOT written (Domain.propose).
  2. The engine speaks the code-written read-back.
  3. On the caller's next turn, `confirmation(text)` decides: an explicit yes,
     a no / change, or unclear. Only an explicit yes goes on.
  4. `commit()` opens a transaction on the `verity_actions` role (the agent's
     role cannot write these tables), writes the record and an outbox row with
     the same idempotency key, and commits both together or neither.
  5. A worker (verity/outbox.py, phase 5B) delivers outbox rows: signed
     webhook / local sample receiver, retries with backoff, never twice.

Handover tickets (callbacks, "talk to a person") need no confirmation, like
v1 callbacks, but take the same transaction + outbox path.
"""

from __future__ import annotations

import re

import psycopg
from psycopg.types.json import Jsonb

from verity.domains.base import Domain, PendingAction
from verity.session import NowFn

_YES = re.compile(
    r"^\W*(?:(?:oh\s+|um+\s+|uh+\s+)?(?:yes|yeah|yep|yup|ya|haan|ji\s+haan|ji|sure|correct|confirm(?:ed)?|"
    r"go\s+ahead|do\s+it|please\s+do|that'?s\s+(?:right|correct|perfect|it)|sounds\s+good|perfect|"
    r"ok(?:ay)?|alright|absolutely|definitely|of\s+course|place\s+it|book\s+it|send\s+it(?:\s+up)?|"
    r"yes\s+please)(?:[\s,.!]+(?:please|thanks|thank\s+you|go\s+ahead|do\s+it|that'?s\s+(?:right|correct|it)|"
    r"sure|confirm|place\s+it|book\s+it|perfect|great|(?:that'?s\s+)?fine|yes|yeah|absolutely|ji))*)\W*$", re.I)
_NO = re.compile(
    r"\b(?:no|nope|nah|don'?t|do\s+not|cancel|stop|wait|hold\s+on|actually|change|instead|wrong|not\s+(?:right|"
    r"correct)|make\s+(?:it|that)|add|remove|without|but|rather|different|another)\b", re.I)


_YES_CANCEL = re.compile(r"^(\W*(?:yes|yeah|yep|yup|haan|ji|ok(?:ay)?|sure)\b.*?)\bcancel(?:\s+(?:it|that|(?:my|the)\s+appointment))?\b", re.I)


def confirmation(text: str, kind: str = "") -> str:
    """'yes' only for an explicit, unqualified yes; 'no' for a no or a change; else 'unclear'."""
    t = (text or "").strip()
    if kind == "cancel":                               # "yes, cancel it" is a yes to a cancellation
        t = _YES_CANCEL.sub(r"\1 go ahead", t)
    if not t:
        return "unclear"
    if _YES.match(t) and not _NO.search(t):
        return "yes"
    if _NO.search(t):
        return "no"
    return "unclear"


def _audit(conn: psycopg.Connection, call_id: str, event: str, tool: str, args: dict, summary: str, now) -> None:
    conn.execute("INSERT INTO audit_events (call_id, event_type, tool_name, args_json, result_summary, blocked,"
                 " created_at) VALUES (%s, %s, %s, %s, %s, false, %s)", (call_id, event, tool, Jsonb(args), summary, now))


def commit(domain: Domain, action: PendingAction, actions_conn: psycopg.Connection, idem: str,
           now_fn: NowFn) -> dict:
    """Write the record and its outbox event in one transaction. Raises on failure (nothing written)."""
    with actions_conn.transaction():
        # The same confirmed action sent twice (a retry) returns the first record instead of writing again.
        actions_conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (idem,))
        done = actions_conn.execute("SELECT event_type, payload FROM outbox WHERE firm_id = %s AND idempotency_key = %s"
                                    " LIMIT 1", (domain.firm_id, idem)).fetchone()
        if done:
            return {"event": done[0], "record": {k: v for k, v in done[1].items() if k not in ("event", "call_id")}}
        out = domain.commit(action, actions_conn, idem)
        actions_conn.execute(
            "INSERT INTO outbox (firm_id, event_type, payload, idempotency_key, created_at, next_attempt_at)"
            " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (idempotency_key, target) DO NOTHING",
            (domain.firm_id, out["event"], Jsonb({"event": out["event"], "call_id": domain.session.call_id,
                                                  **_jsonable(out["record"])}), idem, now_fn(), now_fn()))
        _audit(actions_conn, domain.session.call_id, "action_committed", action.kind, {"kind": action.kind},
               f"ok:{out['event']}", now_fn())
    return out


def handover(domain: Domain, actions_conn: psycopg.Connection, reason: str, summary: str, urgent: bool,
             idem: str, now_fn: NowFn) -> int:
    """A handover ticket (callback / talk to a person) plus its outbox event."""
    ident = domain.identity
    with actions_conn.transaction():
        tid = actions_conn.execute(
            "INSERT INTO handover_tickets (firm_id, call_id, verified, customer_id, reason, summary, urgency,"
            " callback_expected, idempotency_key, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
            (domain.firm_id, domain.session.call_id, ident is not None, ident.customer_id if ident else None,
             reason, summary, "urgent" if urgent else "normal", "within 2 working hours" if urgent else "today",
             idem, now_fn())).fetchone()
        if tid is None:
            return actions_conn.execute("SELECT id FROM handover_tickets WHERE idempotency_key = %s",
                                        (idem,)).fetchone()[0]
        actions_conn.execute(
            "INSERT INTO outbox (firm_id, event_type, payload, idempotency_key, created_at, next_attempt_at)"
            " VALUES (%s, 'handover.requested', %s, %s, %s, %s) ON CONFLICT (idempotency_key, target) DO NOTHING",
            (domain.firm_id, Jsonb({"event": "handover.requested", "ticket_id": tid[0], "reason": reason,
                                    "verified": ident is not None, "urgent": urgent}), idem, now_fn(), now_fn()))
        _audit(actions_conn, domain.session.call_id, "handover_created", "request_callback", {}, "ok", now_fn())
    return tid[0]


def _jsonable(v):
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_jsonable(x) for x in v]
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)

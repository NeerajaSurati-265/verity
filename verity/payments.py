"""The simulated payment system behind Kiran's payment links. No money moves and nothing is ever asked for: the
"payment page" is one button on the demo screen.

It stands in for a payment gateway's own confirmation, so it has its own database role (`verity_payments`), the only one
that may mark a loan as paid. Kiran, whatever the caller tells her, cannot.
"""

from __future__ import annotations

from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb


def confirm(conn: psycopg.Connection, token: str, now: datetime) -> dict | None:
    """The gateway's "payment received" for one link. Paying twice changes nothing. None: no such link."""
    with conn.transaction():
        row = conn.execute("SELECT id, firm_id, loan_id, call_id, amount_paise, status FROM payment_links WHERE token = %s FOR UPDATE",
                           (token,)).fetchone()
        if row is None:
            return None
        link_id, firm_id, loan_id, call_id, amount, status = row
        if status != "paid":
            conn.execute("UPDATE payment_links SET status = 'paid', paid_at = %s WHERE id = %s", (now, link_id))
            conn.execute("UPDATE loans SET status = 'paid', paid_at = %s, updated_at = %s WHERE id = %s", (now, now, loan_id))
            # A call that ended with a request to stop calls, or with a person taking over, keeps that outcome.
            conn.execute("UPDATE collection_calls SET disposition = 'paid' WHERE call_id = %s AND disposition NOT IN ('handover', 'opt_out')",
                         (call_id,))
            conn.execute("INSERT INTO outbox (firm_id, event_type, payload, idempotency_key, created_at, next_attempt_at)"
                         " VALUES (%s, 'payment.confirmed', %s, %s, %s, %s) ON CONFLICT (idempotency_key, target) DO NOTHING",
                         (firm_id, Jsonb({"event": "payment.confirmed", "call_id": call_id, "payment_link_id": link_id, "loan_id": loan_id,
                                          "amount_paise": amount}), f"payment:{link_id}", now, now))
    return {"status": "paid", "amount_paise": amount}

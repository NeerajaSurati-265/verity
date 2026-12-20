"""Outbox worker (signed, retried, never duplicated) and staff status moves."""

from datetime import datetime, timedelta, timezone

import pytest
from psycopg.types.json import Jsonb

from verity import backoffice, outbox
from verity.db import connect_actions, connect_staff

NOW = datetime(2026, 7, 10, 9, 0, tzinfo=timezone.utc)


def _event(admin, slug="cornerslice", key="k1"):
    fid = admin.execute("SELECT id FROM firms WHERE slug = %s", (slug,)).fetchone()[0]
    return admin.execute("INSERT INTO outbox (firm_id, event_type, payload, idempotency_key, next_attempt_at)"
                         " VALUES (%s, 'order.placed', %s, %s, %s) RETURNING id",
                         (fid, Jsonb({"order_no": "NP-1"}), key, NOW)).fetchone()[0]


def test_signature_round_trip():
    h = outbox.sign(b"{}", "s", ts=1000)
    assert outbox.verify_signature(b"{}", h, "s", now=1000)
    assert not outbox.verify_signature(b"{ }", h, "s", now=1000)
    assert not outbox.verify_signature(b"{}", h, "s", now=5000)   # too old


def test_delivery_success_and_retry_then_failed(domains_db, test_db):
    oid = _event(domains_db)
    seen = []
    with connect_actions(test_db, autocommit=True) as conn:
        def ok(url, body, headers):
            seen.append(headers)
            return 200
        assert outbox.deliver_due(conn, post=ok, now_fn=lambda: NOW)["delivered"] == 1
        assert outbox.verify_signature(b"", "", "x") is False
        assert seen[0]["Idempotency-Key"] == "k1"
        assert outbox.deliver_due(conn, post=ok, now_fn=lambda: NOW)["delivered"] == 0   # never twice

        _event(domains_db, key="k2")
        def down(url, body, headers):
            raise ConnectionError("down")
        t = NOW
        for _ in range(outbox.MAX_ATTEMPTS):
            outbox.deliver_due(conn, post=down, now_fn=lambda: t)
            t += timedelta(hours=1)
    rows = dict(domains_db.execute("SELECT idempotency_key, status::text FROM outbox").fetchall())
    assert rows == {"k1": "delivered", "k2": "failed"}
    assert oid


def test_staff_moves_follow_transitions(domains_db, test_db):
    oid = domains_db.execute("SELECT id FROM orders ORDER BY id LIMIT 1").fetchone()[0]
    domains_db.execute("UPDATE orders SET status = 'new' WHERE id = %s", (oid,))
    with connect_staff(test_db, autocommit=True) as conn:
        assert backoffice.move(conn, "cornerslice", "order", oid, "preparing")["to"] == "preparing"
        with pytest.raises(backoffice.TransitionError):
            backoffice.move(conn, "cornerslice", "order", oid, "new")
        with pytest.raises(backoffice.TransitionError):   # another business cannot move it
            backoffice.move(conn, "glow", "order", oid, "ready")
        b = backoffice.board(conn, "cornerslice")
    assert b["fictional"] and any(o["id"] == oid and o["status"] == "preparing" for o in b["orders"])
    assert domains_db.execute("SELECT count(*) FROM outbox WHERE event_type = 'order.status_changed'").fetchone()[0] == 1


def test_staff_role_cannot_write_records(domains_db, test_db):
    import psycopg
    with connect_staff(test_db, autocommit=True) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM orders")

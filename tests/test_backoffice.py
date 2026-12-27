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


def test_sample_receiver_checks_signature_and_dedupes(domains_db, test_db, monkeypatch):
    import json

    from fastapi.testclient import TestClient

    import verity.app as app_mod
    monkeypatch.setenv("POSTGRES_DB", test_db)
    c = TestClient(app_mod.app)
    body = json.dumps({"event": "order.placed", "idempotency_key": "k9", "data": {"order_no": "NP-9"}}).encode()
    good = {"X-Verity-Signature": outbox.sign(body, outbox.secret()), "Idempotency-Key": "k9",
            "Content-Type": "application/json"}
    assert c.post("/sample-receiver/cornerslice", content=body, headers=good | {"X-Verity-Signature": "t=1,v1=x"}).status_code == 401
    assert c.post("/sample-receiver/cornerslice", content=body, headers=good).json() == {"ok": True, "duplicate": False}
    assert c.post("/sample-receiver/cornerslice", content=body, headers=good).json()["duplicate"] is True
    inbox = c.get("/api/sample-receiver/cornerslice").json()
    assert len(inbox) == 1 and inbox[0]["deliveries"] == 2


def test_board_api_and_move_api(domains_db, test_db, monkeypatch):
    from fastapi.testclient import TestClient

    import verity.app as app_mod
    monkeypatch.setenv("POSTGRES_DB", test_db)
    c = TestClient(app_mod.app)
    assert c.get("/api/backoffice/nope").status_code == 404
    t = c.get("/api/backoffice/fixit").json()["tickets"][0]
    nxt = sorted(backoffice.TRANSITIONS["ticket"][1][t["status"]] or {"x"})[0]
    r = c.post("/api/backoffice/fixit/move", json={"kind": "ticket", "id": t["id"], "to": nxt})
    assert r.status_code == (200 if nxt != "x" else 409)
    assert c.post("/api/backoffice/fixit/move", json={"kind": "ticket", "id": t["id"], "to": "received"}).status_code == 409
    with c.websocket_connect("/ws/backoffice/glow") as ws:
        assert "appointments" in ws.receive_json()


def test_widget_config_checks_origin_and_embed_sets_frame_ancestors(monkeypatch):
    from fastapi.testclient import TestClient

    import verity.app as app_mod
    c = TestClient(app_mod.app)
    ok = c.get("/api/widget/rcp_pub_glow_dental_demo", headers={"Origin": "http://localhost:8000"})
    assert ok.status_code == 200 and ok.json()["character"] == "meera"
    assert ok.headers["access-control-allow-origin"] == "http://localhost:8000"
    bad = c.get("/api/widget/rcp_pub_glow_dental_demo", headers={"Origin": "https://evil.example"})
    assert bad.status_code == 403 and "access-control-allow-origin" not in bad.headers
    assert c.get("/api/widget/rcp_pub_nope_nope").status_code == 404
    if (app_mod.WEB_DIST / "index.html").exists():
        csp = c.get("/embed/rcp_pub_glow_dental_demo").headers["content-security-policy"]
        assert csp == "frame-ancestors 'self' http://127.0.0.1:8000 http://localhost:8000"
        assert c.get("/play").headers["content-security-policy"] == "frame-ancestors 'self'"


def test_character_file_rejects_bad_origins_and_widget_ids():
    import pytest
    from pydantic import ValidationError

    from verity.characters import Character, load_all
    base = load_all()["meera"].model_dump()
    with pytest.raises(ValidationError):
        Character.model_validate(base | {"allowed_origins": ["*"]})
    with pytest.raises(ValidationError):
        Character.model_validate(base | {"widget_id": "Glow"})


def test_owner_dashboard_counts_a_call(domain_agent, demo, test_db, monkeypatch):
    from fastapi.testclient import TestClient

    import verity.app as app_mod
    from verity import runtime
    from verity.seed_domains import REFERENCE_NOW
    monkeypatch.setenv("POSTGRES_DB", test_db)
    monkeypatch.setattr(runtime, "clock_for", lambda ch: (lambda: REFERENCE_NOW + timedelta(minutes=5)))
    p = demo["glow"][0]
    a, _ = domain_agent("meera", [], phone=p["phone"])
    a.respond("Is Rohan Mehta a patient here?")
    a.close()
    d = TestClient(app_mod.app).get("/api/dashboard/glow").json()
    assert d["fictional"] and d["calls"] == 1 and d["refusals"] == 1
    assert d["recent_calls"][0]["number"].startswith("••") and len(d["recent_calls"][0]["number"]) == 4
    assert d["diary_day"] == "2026-07-11" and {"dentist", "booked", "free"} <= set(d["diary"][0])
    assert p["phone"] not in str(d)

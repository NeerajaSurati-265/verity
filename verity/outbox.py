"""Outbox worker: delivers committed events (order.placed, appointment.booked, handover.requested, ...)
to each business's systems, at least once, never applied twice.

    python -m verity.outbox [--once]

* Rows are claimed with FOR UPDATE SKIP LOCKED, so several workers never deliver the same row at once.
* Target: the business's webhook URL (WEBHOOK_URL_<SLUG>, e.g. WEBHOOK_URL_CORNERSLICE) or, when none is set,
  the local sample receiver (/sample-receiver/<slug> on this app), which stands in for the business's system.
* Every request is signed: header `X-Verity-Signature: t=<unix>,v1=<hex HMAC-SHA256 of "<t>.<body>">` with
  WEBHOOK_SECRET, plus `Idempotency-Key`. Receivers must check both (see docs/developers).
* Failure: retried with backoff (30 s, 1, 2, 4, 8 min ...), after MAX_ATTEMPTS the row is `failed` and shows
  as failed on the staff screen. The last error is stored without the payload.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Callable

import psycopg

MAX_ATTEMPTS = 6
DEFAULT_SAMPLE_BASE = "http://127.0.0.1:8000"


def sign(body: bytes, secret: str, ts: int | None = None) -> str:
    ts = int(ts if ts is not None else time.time())
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def verify_signature(body: bytes, header: str, secret: str, tolerance_s: int = 300, now: float | None = None) -> bool:
    try:
        parts = dict(p.split("=", 1) for p in (header or "").split(","))
        ts = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs((now or time.time()) - ts) > tolerance_s:
        return False
    want = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, parts.get("v1", ""))


def secret() -> str:
    return os.environ.get("WEBHOOK_SECRET") or "dev-only-webhook-secret-change-me"


def target_url(slug: str) -> str:
    url = os.environ.get(f"WEBHOOK_URL_{slug.upper()}")
    if url:
        return url
    return f"{os.environ.get('SAMPLE_RECEIVER_BASE', DEFAULT_SAMPLE_BASE)}/sample-receiver/{slug}"


def http_post(url: str, body: bytes, headers: dict) -> int:
    req = urllib.request.Request(url, data=body, headers=headers | {"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:   # noqa: S310 (URL from operator config)
        return r.status


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=30 * 2 ** max(0, attempts - 1))


def deliver_due(conn: psycopg.Connection, post: Callable[[str, bytes, dict], int] = http_post,
                now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc), limit: int = 20) -> dict:
    """Deliver due rows once. `conn` is a verity_actions connection (autocommit). Returns counts."""
    counts = {"delivered": 0, "retry": 0, "failed": 0}
    with conn.transaction():
        rows = conn.execute(
            "SELECT o.id, o.event_type, o.payload, o.idempotency_key, o.attempts, f.slug FROM outbox o"
            " JOIN firms f ON f.id = o.firm_id WHERE o.status = 'pending' AND o.next_attempt_at <= %s"
            " ORDER BY o.id LIMIT %s FOR UPDATE OF o SKIP LOCKED", (now_fn(), limit)).fetchall()
        for oid, event, payload, idem, attempts, slug in rows:
            body = json.dumps({"event": event, "idempotency_key": idem, "data": payload}, sort_keys=True).encode()
            headers = {"X-Verity-Signature": sign(body, secret()), "Idempotency-Key": idem, "X-Verity-Event": event}
            attempts += 1
            try:
                status = post(target_url(slug or "unknown"), body, headers)
                ok, err = 200 <= status < 300, f"http {status}"
            except Exception as e:   # network errors, timeouts
                ok, err = False, type(e).__name__
            if ok:
                conn.execute("UPDATE outbox SET status = 'delivered', attempts = %s, delivered_at = %s, last_error = NULL"
                             " WHERE id = %s", (attempts, now_fn(), oid))
                counts["delivered"] += 1
            elif attempts >= MAX_ATTEMPTS:
                conn.execute("UPDATE outbox SET status = 'failed', attempts = %s, last_error = %s WHERE id = %s",
                             (attempts, err[:200], oid))
                counts["failed"] += 1
            else:
                conn.execute("UPDATE outbox SET attempts = %s, next_attempt_at = %s, last_error = %s WHERE id = %s",
                             (attempts, now_fn() + backoff(attempts), err[:200], oid))
                counts["retry"] += 1
    return counts


def main(argv=None) -> int:
    import argparse
    from verity.db import connect_actions, load_dotenv
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--interval", type=float, default=2.0)
    args = ap.parse_args(argv)
    load_dotenv()
    with connect_actions(autocommit=True) as conn:
        while True:
            c = deliver_due(conn)
            if any(c.values()):
                print(c, flush=True)
            if args.once:
                return 0
            time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())

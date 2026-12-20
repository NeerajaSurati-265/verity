"""Sample receiver for Verity webhooks (about 50 lines). Run:

    WEBHOOK_SECRET=... uvicorn examples.webhook_receiver:app --port 9000
    WEBHOOK_URL_GLOW=http://127.0.0.1:9000/verity python -m verity.outbox

Checks the signature and timestamp, then applies each event once (by Idempotency-Key). A real system
would store the keys in its database; this sample keeps them in memory.
"""

import hashlib
import hmac
import json
import os
import time

from fastapi import FastAPI, HTTPException, Request

app = FastAPI()
SECRET = os.environ.get("WEBHOOK_SECRET", "")
TOLERANCE_S = 300
seen: set[str] = set()


def valid(body: bytes, header: str) -> bool:
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        ts = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs(time.time() - ts) > TOLERANCE_S:
        return False
    want = hmac.new(SECRET.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, parts.get("v1", ""))


@app.post("/verity")
async def receive(request: Request):
    body = await request.body()
    if not SECRET or not valid(body, request.headers.get("X-Verity-Signature", "")):
        raise HTTPException(401, "bad signature")
    event = json.loads(body)
    key = request.headers.get("Idempotency-Key", "")
    if key != event.get("idempotency_key"):
        raise HTTPException(400, "idempotency key mismatch")
    if key in seen:                       # a retry of something already applied
        return {"ok": True, "duplicate": True}
    seen.add(key)
    handle(event["event"], event["data"])
    return {"ok": True}


def handle(kind: str, data: dict) -> None:
    # Your code: create the order in the POS, put the appointment in the calendar, page the duty manager...
    print(kind, json.dumps(data))

"""Back-office HTTP routes (fictional businesses, fake data).

GET  /api/backoffice/{slug}             board for one business (staff screen data)
POST /api/backoffice/{slug}/move        {"kind", "id", "to"}: staff status move (checked transitions)
WS   /ws/backoffice/{slug}              pushes the board whenever it changes (server checks every second);
                                        ?call=<call id>: only the records that call wrote (the caller's own copy)
POST /sample-receiver/{slug}            stands in for the business's own system: verifies the signature,
                                        stores each idempotency key once (redelivery is counted, not re-applied)
GET  /api/sample-receiver/{slug}        what the sample receiver got (the "kitchen" view)

Demo only: no staff login. docs/self-host.md says a real deployment must put these behind one.
"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from verity import backoffice, outbox
from verity.db import connect, connect_staff

router = APIRouter()


def _check(slug: str) -> None:
    if slug not in backoffice.BUSINESSES:
        raise HTTPException(404, "unknown business")


def _board(slug: str, call_id: str | None = None) -> dict:
    with connect_staff(autocommit=True) as conn:
        if call_id is not None:
            return backoffice.call_board(conn, slug, call_id)
        return backoffice.board(conn, slug)


@router.get("/api/backoffice/{slug}")
def get_board(slug: str):
    _check(slug)
    return _board(slug)


@router.post("/api/backoffice/{slug}/move")
async def post_move(slug: str, request: Request):
    _check(slug)
    body = await request.json()
    try:
        kind, rid, to = str(body["kind"]), int(body["id"]), str(body["to"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "kind, id and to are required")

    def run():
        with connect_staff(autocommit=True) as conn:
            return backoffice.move(conn, slug, kind, rid, to)
    try:
        return await run_in_threadpool(run)
    except backoffice.TransitionError as e:
        raise HTTPException(409, str(e))


@router.websocket("/ws/backoffice/{slug}")
async def ws_board(ws: WebSocket, slug: str):
    if slug not in backoffice.BUSINESSES:
        await ws.close(code=4404)
        return
    await ws.accept()
    last = None
    try:
        while True:
            board = await run_in_threadpool(_board, slug, ws.query_params.get("call"))
            text = json.dumps(board, default=str, sort_keys=True)
            if text != last:
                await ws.send_text(text)
                last = text
            await asyncio.sleep(1.0)
    except (WebSocketDisconnect, RuntimeError):
        return


@router.post("/sample-receiver/{slug}")
async def sample_receiver(slug: str, request: Request):
    body = await request.body()
    if not outbox.verify_signature(body, request.headers.get("X-Verity-Signature", ""), outbox.secret()):
        raise HTTPException(401, "bad signature")
    try:
        msg = json.loads(body)
        key, event = str(msg["idempotency_key"]), str(msg["event"])
    except (ValueError, KeyError):
        raise HTTPException(400, "bad body")
    if request.headers.get("Idempotency-Key") != key:
        raise HTTPException(400, "idempotency key mismatch")

    def store():
        with connect(autocommit=True) as conn:
            row = conn.execute(
                "INSERT INTO webhook_inbox (business, event_type, idempotency_key, payload) VALUES (%s, %s, %s, %s)"
                " ON CONFLICT (idempotency_key) DO UPDATE SET deliveries = webhook_inbox.deliveries + 1"
                " RETURNING deliveries", (slug, event, key, Jsonb(msg.get("data", {})))).fetchone()
            return row[0]
    deliveries = await run_in_threadpool(store)
    return {"ok": True, "duplicate": deliveries > 1}


@router.get("/api/sample-receiver/{slug}")
def sample_inbox(slug: str):
    _check(slug)
    with connect(autocommit=True) as conn:
        cur = conn.execute("SELECT event_type, payload, received_at, deliveries FROM webhook_inbox"
                           " WHERE business = %s ORDER BY id DESC LIMIT 30", (slug,))
        return [{"event": e, "data": p, "received_at": r.isoformat(), "deliveries": d} for e, p, r, d in cur]


def _clock_for_slug(slug: str):
    from verity import characters
    from verity.runtime import clock_for
    for ch in characters.load_all().values():
        if (ch.business.slug or ("maple" if ch.id == "verity" else None)) == slug:
            return clock_for(ch)
    raise HTTPException(404, "unknown business")


@router.get("/api/dashboard/{slug}")
def dashboard(slug: str):
    """Owner dashboard: this week's counts (no transcripts, no caller numbers)."""
    from verity.business_dashboard import metrics
    _check(slug)
    now = _clock_for_slug(slug)()
    with connect_staff(autocommit=True) as conn:
        return metrics(conn, slug, now)

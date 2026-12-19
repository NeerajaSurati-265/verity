"""Staff dashboard (localhost only): calls, summaries, flagged calls, audit
events, open callbacks. Jinja2 autoescaping is on, so caller-influenced text
(summaries, callback reasons, audit args) is always escaped (security review C3).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape

from verity.db import connect_agent

TEMPLATES = Environment(loader=FileSystemLoader(Path(__file__).resolve().parent / "templates"),
                        autoescape=select_autoescape(["html"]))


def _local(dt: datetime | None, tz: str, fmt: str = "%Y-%m-%d %H:%M") -> str:
    """A database time in the firm's own time zone, labelled (e.g. "2026-03-10 14:00 EDT")."""
    return dt.astimezone(ZoneInfo(tz)).strftime(fmt + " %Z") if dt else ""


TEMPLATES.filters["local"] = _local
LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}

router = APIRouter()


def _local_only(request: Request) -> None:
    host = request.client.host if request.client else ""
    if host not in LOCAL:
        raise HTTPException(status_code=403, detail="dashboard is available on localhost only")


def _render(name: str, **ctx) -> HTMLResponse:
    return HTMLResponse(TEMPLATES.get_template(name).render(**ctx))


def _conn():
    return connect_agent(autocommit=True)


@router.get("/dashboard", response_class=HTMLResponse)
def calls(request: Request, flagged: bool = False):
    _local_only(request)
    with _conn() as conn:
        rows = conn.execute(
            "SELECT c.call_id, c.caller_number, c.started_at, c.ended_at, c.flagged, c.summary,"
            " cl.full_name, (SELECT count(*) FROM audit_events a WHERE a.call_id = c.call_id AND a.blocked),"
            " f.timezone FROM call_logs c JOIN firms f ON f.id = c.firm_id"
            " LEFT JOIN clients cl ON cl.id = c.verified_client_id"
            " WHERE (%s = false OR c.flagged) ORDER BY c.flagged DESC, c.started_at DESC LIMIT 200",
            (flagged,)).fetchall()
        open_cb = conn.execute(
            "SELECT cb.requested_at, cb.phone, cb.reason, cl.full_name, f.timezone FROM callbacks cb"
            " JOIN firms f ON f.id = cb.firm_id LEFT JOIN clients cl ON cl.id = cb.client_id WHERE cb.status = 'pending'"
            " ORDER BY cb.requested_at DESC LIMIT 100").fetchall()
        n_flagged = conn.execute("SELECT count(*) FROM call_logs WHERE flagged").fetchone()[0]
    return _render("calls.html", calls=rows, callbacks=open_cb, only_flagged=flagged, n_flagged=n_flagged)


@router.get("/dashboard/calls/{call_id}", response_class=HTMLResponse)
def call_detail(request: Request, call_id: str):
    _local_only(request)
    with _conn() as conn:
        call = conn.execute(
            "SELECT c.call_id, c.caller_number, c.started_at, c.ended_at, c.flagged, c.summary, cl.full_name,"
            " f.timezone FROM call_logs c JOIN firms f ON f.id = c.firm_id"
            " LEFT JOIN clients cl ON cl.id = c.verified_client_id WHERE c.call_id = %s",
            (call_id,)).fetchone()
        if call is None:
            raise HTTPException(status_code=404, detail="no such call")
        events = conn.execute(
            "SELECT created_at, event_type, tool_name, args_json, result_summary, blocked FROM audit_events"
            " WHERE call_id = %s ORDER BY id", (call_id,)).fetchall()
    return _render("call.html", call=call, events=events)

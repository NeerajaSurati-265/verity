"""Owner dashboard for one business (/dashboard/<slug>): what the receptionist did this week.
Counts only, plus today's diary for the clinic. Fictional businesses, fake data. No transcripts and no
caller numbers are shown; recent calls show the last 2 digits of the number at most."""

from __future__ import annotations

from datetime import timedelta

import psycopg

from verity.backoffice import _firm, _iso


def _one(conn, sql, args):
    return conn.execute(sql, args).fetchone()[0]


def metrics(conn: psycopg.Connection, slug: str, now, days: int = 7) -> dict:
    firm_id, name = _firm(conn, slug)
    since = now - timedelta(days=days)
    w = (firm_id, since)
    calls = "FROM call_logs WHERE firm_id = %s AND started_at >= %s"
    audit = ("FROM audit_events a JOIN call_logs c ON c.call_id = a.call_id WHERE c.firm_id = %s"
             " AND a.created_at >= %s AND a.event_type = %s")
    out = {
        "business": slug, "name": name, "fictional": True, "since": since.isoformat(), "days": days,
        "calls": _one(conn, f"SELECT count(*) {calls}", w),
        "verified_calls": _one(conn, f"SELECT count(*) {calls} AND (verified_customer_id IS NOT NULL"
                                     " OR verified_client_id IS NOT NULL)", w),
        "flagged_calls": _one(conn, f"SELECT count(*) {calls} AND flagged", w),
        "median_call_s": _one(conn, f"SELECT coalesce(round(percentile_cont(0.5) WITHIN GROUP (ORDER BY"
                                    f" extract(epoch FROM ended_at - started_at))::numeric), 0) {calls}"
                                    " AND ended_at IS NOT NULL", w),
        "verify_failed": _one(conn, f"SELECT count(*) {audit}", (*w, "verify_failed")),
        "refusals": _one(conn, f"SELECT count(*) {audit}", (*w, "classifier_refusal")),
        "guard_blocks": _one(conn, f"SELECT count(*) {audit}", (*w, "guard_blocked")),
        "handovers": _one(conn, "SELECT count(*) FROM handover_tickets WHERE firm_id = %s AND created_at >= %s", w),
        "urgent_handovers": _one(conn, "SELECT count(*) FROM handover_tickets WHERE firm_id = %s AND created_at >= %s"
                                       " AND urgency = 'urgent'", w),
        "channels": dict(conn.execute(f"SELECT channel, count(*) {calls} GROUP BY channel", w).fetchall()),
        "actions": dict(conn.execute("SELECT event_type, count(*) FROM outbox WHERE firm_id = %s AND created_at >= %s"
                                     " AND event_type NOT LIKE '%%.status_changed' GROUP BY event_type", w).fetchall()),
        "recent_calls": [
            {"started_at": _iso(s), "channel": ch, "verified": bool(v), "flagged": f,
             "number": "••" + (n or "")[-2:], "turns": t}
            for s, ch, v, f, n, t in conn.execute(
                "SELECT started_at, channel, coalesce(verified_customer_id, verified_client_id), flagged, caller_number,"
                " coalesce(jsonb_array_length(transcript), 0) FROM call_logs WHERE firm_id = %s ORDER BY started_at DESC"
                " LIMIT 10", (firm_id,))],
    }
    if slug == "glow":
        # The next clinic day from today (the seeded diary starts the day after the reference time).
        tz = "Asia/Kolkata"
        day = conn.execute("SELECT min((starts_at AT TIME ZONE %s)::date) FROM slots WHERE firm_id = %s"
                           " AND (starts_at AT TIME ZONE %s)::date >= (%s::timestamptz AT TIME ZONE %s)::date",
                           (tz, firm_id, tz, now, tz)).fetchone()[0]
        out["diary_day"] = day.isoformat() if day else None
        out["diary"] = [
            {"dentist": d, "booked": b, "free": f} for d, b, f in conn.execute(
                "SELECT d.name, count(*) FILTER (WHERE s.status = 'booked'), count(*) FILTER (WHERE s.status = 'free')"
                " FROM slots s JOIN dentists d ON d.id = s.dentist_id WHERE s.firm_id = %s"
                " AND (s.starts_at AT TIME ZONE %s)::date = %s GROUP BY d.name ORDER BY d.name",
                (firm_id, tz, day))] if day else []
    return out

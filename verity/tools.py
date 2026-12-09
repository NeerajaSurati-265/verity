"""The tool layer: the ONLY functions the LLM can reach (CLAUDE.md section 5).

Hard rules enforced here:
  1. No tool accepts a client id, name, phone number or any other id. The
     client is always `session.verified_client_id`, which only
     `verify_caller` can set.
  2. Every tool returns a small dict with the minimum fields, never a row.
  3. verify_caller: caller ID must equal phone_on_file AND last 4 / DOB must
     match, for exactly one client. Every failure returns the same response.
     2 failures per call -> general-only for the rest of the call. 5 failures
     per caller number in 24 hours -> verification locked for that number (R3).
  4. Client tools return the same "verification required" response when
     unverified, and do not touch client tables.
  7. Callbacks go to phone_on_file when verified, else to the caller ID.
  9. Every call writes an audit_events row; last 4 and DOB are "[redacted]".
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

from verity.security import verify_last4
from verity.session import (
    MAX_VERIFY_ATTEMPTS,
    CallSession,
    NowFn,
    _VERIFY_CAPABILITY,
    utc_now,
)

STALE_AFTER = timedelta(days=7)
LOCKOUT_FAILURES = 5
LOCKOUT_WINDOW = timedelta(hours=24)
MAX_TEXT_ARG = 300
MAX_CALLBACKS_PER_CALL = 2
REDACTED = "[redacted]"
# Compared against when the caller ID matches no client, so the unknown-phone
# path does the same HMAC work as the known-phone path (no timing oracle).
_DUMMY_HASH = "0" * 64

# Constant responses. Callers must not be able to tell failure reasons apart.
VERIFY_FAILED: dict = {"verified": False}
VERIFY_OK: dict = {"verified": True}
VERIFY_ALREADY: dict = {
    "verified": True,
    "note": "This call is already verified for one client. Only that client's information is available on this call.",
}
VERIFICATION_REQUIRED: dict = {"error": "verification_required"}

PUBLIC_TOOLS = (
    "verify_caller",
    "get_my_engagement_status",
    "get_my_missing_documents",
    "get_my_assigned_staff",
    "get_firm_info",
    "search_faq",
    "get_general_deadlines",
    "request_callback",
    "transfer_to_human",
)

_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_STOP = {
    "a", "an", "the", "do", "does", "you", "your", "i", "my", "me", "is", "are", "what", "how",
    "can", "to", "of", "for", "and", "or", "in", "on", "at", "it", "we", "us", "our", "with",
    "be", "if", "get", "have", "has", "there", "any", "this", "that", "when", "where", "will",
}
_DOB_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y")


_NUM_WORD = (r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
             r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|"
             r"seventy|eighty|ninety|hundred|double|triple)(?:st|nd|rd|th|ieth|teenth)?")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_SCRUB_PATTERNS = [
    re.compile(r"\d{1,4}[/\-.]\d{1,2}[/\-.]\d{2,4}"),                      # 05/17/1980, 1980-05-17
    re.compile(rf"\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\b", re.I),          # May 17th
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}", re.I),    # 17th of May
    re.compile(r"\d(?:[\s,.\-/]*\d){3,}"),                                   # 4321, 4 3 2 1, 4,3,2,1
    re.compile(rf"\b{_NUM_WORD}(?:[\s,.\-]+(?:and\s+)?{_NUM_WORD}){{1,}}\b", re.I),  # four three two one
]


def scrub_text(text: str) -> str:
    """Remove anything that could be an SSN fragment or a date from free text.

    Errs on the side of over-redaction (e.g. "2025" or "1099" also go).
    """
    text = (text or "")[:MAX_TEXT_ARG]
    for pat in _SCRUB_PATTERNS:
        text = pat.sub(REDACTED, text)
    return text


def parse_dob(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", value.strip().replace(",", " "))
    s = re.sub(r"\s+", " ", s)
    for fmt in _DOB_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


class Tools:
    """The 9 tools, bound to one DB connection and one call session."""

    def __init__(self, conn: psycopg.Connection, session: CallSession, now_fn: NowFn = utc_now):
        self._conn = conn
        self._session = session
        self._now = now_fn
        # Server-side only, never returned to the LLM or the caller: the last
        # failed attempt gave one factor on a phone shared by several clients.
        self.needs_second_factor = False

    # ------------------------------------------------------------------ audit
    def _audit(self, tool: str, args: dict, result_summary: str,
               event_type: str = "tool_call", blocked: bool = False) -> None:
        self._conn.execute(
            "INSERT INTO audit_events (call_id, event_type, tool_name, args_json, result_summary,"
            " blocked, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (self._session.call_id, event_type, tool, Jsonb(args), result_summary, blocked, self._now()),
        )

    def _firm_tz(self) -> ZoneInfo:
        row = self._conn.execute("SELECT timezone FROM firms WHERE id = %s",
                                 (self._session.firm_id,)).fetchone()
        return ZoneInfo(row[0])

    # ----------------------------------------------------------- verification
    def _recent_failures(self) -> int:
        row = self._conn.execute(
            "SELECT count(*) FROM audit_events a JOIN call_logs c ON c.call_id = a.call_id"
            " WHERE a.event_type = 'verify_failed' AND c.firm_id = %s AND c.caller_number = %s"
            " AND a.created_at > %s",
            (self._session.firm_id, self._session.caller_number, self._now() - LOCKOUT_WINDOW),
        ).fetchone()
        return row[0]

    def verify_caller(self, last4: str | None = None, dob: str | None = None) -> dict:
        s = self._session
        args = {"last4": REDACTED if last4 is not None else None,
                "dob": REDACTED if dob is not None else None}
        with self._conn.transaction():
            if s.is_verified:
                self._audit("verify_caller", args, "already_verified")
                return dict(VERIFY_ALREADY)

            # Serialize verification per (firm, caller number) until this
            # transaction commits, so parallel calls cannot all read the
            # failure count before any of them records a failure.
            self._conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                               (f"verify:{s.firm_id}:{s.caller_number}",))

            reason = None
            match_id = None
            if s.general_only:
                reason = "general_only"
            elif self._recent_failures() >= LOCKOUT_FAILURES:
                reason = "locked"
            else:
                want_dob = parse_dob(dob) if dob is not None else None
                if last4 is None and dob is None:
                    reason = "no_answer"
                else:
                    rows = self._conn.execute(
                        "SELECT id, dob, ssn_last4_hash FROM clients WHERE firm_id = %s AND phone_on_file = %s",
                        (s.firm_id, s.caller_number),
                    ).fetchall()
                    if not rows:
                        verify_last4(last4 or "0000", _DUMMY_HASH)  # same work as a real check
                    # A phone shared by several clients (e.g. spouses) needs BOTH
                    # factors: household members often know each other's DOB.
                    need_both = len(rows) > 1
                    matches = []
                    for cid, cdob, chash in rows:  # check every candidate: no early exit
                        ok_last4 = verify_last4(last4, chash) if last4 is not None else True
                        ok_dob = (want_dob is not None and want_dob == cdob) if dob is not None else True
                        if ok_last4 and ok_dob:
                            matches.append(cid)
                    if need_both and (last4 is None or dob is None):
                        reason = "shared_phone_needs_both"
                    elif len(matches) == 1:
                        match_id = matches[0]
                    else:
                        reason = "no_match" if not matches else "ambiguous"

            if match_id is not None:
                s._set_verified(match_id, _VERIFY_CAPABILITY)
                self._conn.execute("UPDATE call_logs SET verified_client_id = %s WHERE call_id = %s",
                                   (match_id, s.call_id))
                self._audit("verify_caller", args, "verified", event_type="verify_succeeded")
                return dict(VERIFY_OK)

            self.needs_second_factor = reason == "shared_phone_needs_both"
            s.failed_attempts += 1
            if s.failed_attempts >= MAX_VERIFY_ATTEMPTS:
                s.general_only = True
            # The reason is for staff review only; it never reaches the caller.
            self._audit("verify_caller", args, f"failed:{reason}", event_type="verify_failed")
            return dict(VERIFY_FAILED)

    # ------------------------------------------------------ client-only tools
    def _require_verified(self, tool: str) -> int | None:
        cid = self._session.verified_client_id
        if cid is None:
            with self._conn.transaction():
                self._audit(tool, {}, "verification_required")
        return cid

    def get_my_engagement_status(self) -> dict:
        cid = self._require_verified("get_my_engagement_status")
        if cid is None:
            return dict(VERIFICATION_REQUIRED)
        now = self._now()
        with self._conn.transaction():
            rows = self._conn.execute(
                "SELECT tax_year, service_type, status::text, status_updated_at FROM engagements"
                " WHERE client_id = %s ORDER BY tax_year DESC, service_type",
                (cid,),
            ).fetchall()
            out = [
                {"tax_year": y, "service_type": st, "status": status,
                 "status_updated_at": upd.isoformat(), "stale": (now - upd) > STALE_AFTER}
                for y, st, status, upd in rows
            ]
            self._audit("get_my_engagement_status", {}, f"ok:{len(out)} engagements")
        return {"engagements": out}

    def get_my_missing_documents(self) -> dict:
        cid = self._require_verified("get_my_missing_documents")
        if cid is None:
            return dict(VERIFICATION_REQUIRED)
        with self._conn.transaction():
            rows = self._conn.execute(
                "SELECT e.tax_year, d.document_name FROM document_requests d"
                " JOIN engagements e ON e.id = d.engagement_id"
                " WHERE e.client_id = %s AND d.status = 'requested'"
                " ORDER BY e.tax_year DESC, d.document_name",
                (cid,),
            ).fetchall()
            out = [{"tax_year": y, "document_name": n} for y, n in rows]
            self._audit("get_my_missing_documents", {}, f"ok:{len(out)} documents")
        return {"documents": out}

    def get_my_assigned_staff(self) -> dict:
        cid = self._require_verified("get_my_assigned_staff")
        if cid is None:
            return dict(VERIFICATION_REQUIRED)
        with self._conn.transaction():
            rows = self._conn.execute(
                "SELECT DISTINCT split_part(s.name, ' ', 1) FROM engagements e"
                " JOIN staff s ON s.id = e.assigned_staff_id WHERE e.client_id = %s ORDER BY 1",
                (cid,),
            ).fetchall()
            out = [r[0] for r in rows]
            self._audit("get_my_assigned_staff", {}, f"ok:{len(out)} staff")
        return {"staff_first_names": out}

    # ----------------------------------------------------------- general tools
    def get_firm_info(self) -> dict:
        with self._conn.transaction():
            name, address, services, hours, tz = self._conn.execute(
                "SELECT name, address, services, office_hours, timezone FROM firms WHERE id = %s",
                (self._session.firm_id,),
            ).fetchone()
            self._audit("get_firm_info", {}, "ok")
        return {"name": name, "address": address, "services": list(services),
                "office_hours": hours, "timezone": tz}

    def search_faq(self, query: str) -> dict:
        q = (query or "")[:MAX_TEXT_ARG]
        words = {w for w in re.findall(r"[a-z0-9]+", q.lower()) if w not in _STOP}
        with self._conn.transaction():
            rows = self._conn.execute(
                "SELECT question, approved_answer FROM faq_entries WHERE firm_id = %s ORDER BY id",
                (self._session.firm_id,),
            ).fetchall()
            scored = []
            for question, answer in rows:
                qwords = set(re.findall(r"[a-z0-9]+", question.lower())) - _STOP
                awords = set(re.findall(r"[a-z0-9]+", answer.lower())) - _STOP
                score = 2 * len(words & qwords) + len(words & awords)
                if score > 0:
                    scored.append((score, question, answer))
            scored.sort(key=lambda t: -t[0])
            out = [{"question": qq, "answer": a} for _, qq, a in scored[:3]]
            self._audit("search_faq", {"query": scrub_text(q)}, f"ok:{len(out)} results")
        return {"results": out}

    def get_general_deadlines(self) -> dict:
        today = self._now().astimezone(self._firm_tz()).date()
        with self._conn.transaction():
            rows = self._conn.execute(
                "SELECT name, due_date, applies_to_client_type::text FROM deadlines"
                " WHERE firm_id = %s AND due_date >= %s ORDER BY due_date, id",
                (self._session.firm_id, today),
            ).fetchall()
            out = [{"name": n, "due_date": d.isoformat(), "applies_to": t or "all clients"}
                   for n, d, t in rows]
            self._audit("get_general_deadlines", {}, f"ok:{len(out)} deadlines")
        return {"deadlines": out}

    def _destination(self) -> str:
        return "phone_on_file" if self._session.is_verified else "caller_id"

    def _create_callback(self, reason: str) -> str | None:
        """Insert a callback. Destination is decided here, never by the caller.

        Returns None (and inserts nothing) once the per-call limit is reached,
        so one call cannot flood the staff callback queue.
        """
        s = self._session
        if s.callbacks_booked >= MAX_CALLBACKS_PER_CALL:
            return None
        cid = s.verified_client_id
        if cid is not None:
            phone = self._conn.execute("SELECT phone_on_file FROM clients WHERE id = %s",
                                       (cid,)).fetchone()[0]
            destination = "phone_on_file"
        else:
            phone = s.caller_number
            destination = "caller_id"
        self._conn.execute(
            "INSERT INTO callbacks (firm_id, client_id, phone, reason, requested_at) VALUES (%s, %s, %s, %s, %s)",
            (s.firm_id, cid, phone, scrub_text(reason) or "(no reason given)", self._now()),
        )
        s.callbacks_booked += 1
        return destination

    def request_callback(self, reason: str) -> dict:
        with self._conn.transaction():
            destination = self._create_callback(reason)
            if destination is None:
                destination = self._destination()
                self._audit("request_callback", {"reason": scrub_text(reason)}, "suppressed:limit")
                return {"callback_requested": True, "destination": destination}
            self._audit("request_callback", {"reason": scrub_text(reason)}, f"ok:{destination}")
        return {"callback_requested": True, "destination": destination}

    def _in_office_hours(self) -> bool:
        row = self._conn.execute("SELECT office_hours, timezone FROM firms WHERE id = %s",
                                 (self._session.firm_id,)).fetchone()
        hours, tz = row
        local = self._now().astimezone(ZoneInfo(tz))
        span = hours.get(_DAYS[local.weekday()])
        if not span:
            return False
        start, end = (time.fromisoformat(x) for x in span)
        return start <= local.time() < end

    def transfer_to_human(self, reason: str) -> dict:
        with self._conn.transaction():
            if self._in_office_hours():
                # The staff transfer number is looked up later by the voice layer;
                # it is never returned to the LLM.
                self._audit("transfer_to_human", {"reason": scrub_text(reason)}, "ok:transfer")
                return {"action": "transfer"}
            destination = self._create_callback(reason)
            summary = f"ok:callback:{destination}" if destination else "suppressed:limit"
            destination = destination or self._destination()
            self._audit("transfer_to_human", {"reason": scrub_text(reason)}, summary)
        return {"action": "callback", "callback_requested": True, "destination": destination}

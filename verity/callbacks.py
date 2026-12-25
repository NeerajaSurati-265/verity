"""Verity's one action: a call back from the CA team, or a message for them.

Same steps as every other receptionist (verity/actions.py): code works out the topic and the time, code writes the
read-back, only an explicit yes saves it, and the row and its outbox event are written in one transaction by the
`verity_actions` role. The call back always goes to the number on file, or the caller's own number.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

import psycopg

from verity.domains.base import PendingAction, spoken_date, spoken_time

_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_WEEKDAY = re.compile(r"\b(mon|tues|wednes|thurs|fri|satur|sun)day\b", re.I)
_CLOCK = re.compile(r"\b(?:at|by|after|around|make\s+it|it)?\s*(1[0-2]|[1-9])(?::([0-5]\d))?\s*(a\.?\s?m\b\.?|p\.?\s?m\b\.?|o'?clock)", re.I)
_BARE_CLOCK = re.compile(r"\b(?:at|by|after|around|make\s+it)\s+(1[0-2]|[1-9])\b(?!\s*(?:%|per|days?|hours?|minutes?))", re.I)
_PART = re.compile(r"\b(morning|afternoon|evening)\b", re.I)
_ABOUT = re.compile(r"\b(?:about|regarding|concerning)\s+(.{3,80}?)(?=[.?!,;]|\s+(?:today|tomorrow|on\s+\w+day|at\s+\d|please)\b|$)", re.I)
_HOURS = {"morning": time(10), "afternoon": time(14), "evening": time(17)}
GENERIC_TOPIC = "your question"


def topic_from(text: str) -> str:
    """What the call back is about, from words already blinded and redacted; a fixed phrase when unclear."""
    m = _ABOUT.search(text or "")
    t = re.sub(r"\s+", " ", m.group(1)).strip(" \"'") if m else ""
    t = re.sub(r"\bmy\b", "your", t, flags=re.I)
    if not t or "[" in t or re.search(r"\d", t) or re.fullmatch(r"(?:it|this|that|something)", t, re.I):
        return GENERIC_TOPIC
    return t


def mentions_time(text: str) -> bool:
    return bool(re.search(r"\b(today|tomorrow)\b", text, re.I) or _WEEKDAY.search(text) or _CLOCK.search(text) or _BARE_CLOCK.search(text) or _PART.search(text))


def when_from(text: str, now: datetime, office_hours: dict) -> tuple[date, str]:
    """The day and a spoken label ("Monday 13 July at 4 p.m."), always inside office hours."""
    def span(d: date):
        s = office_hours.get(_DAYS[d.weekday()])
        return (time.fromisoformat(s[0]), time.fromisoformat(s[1])) if s else None

    day = now.date()
    if re.search(r"\btomorrow\b", text, re.I):
        day += timedelta(days=1)
    elif m := _WEEKDAY.search(text):
        day += timedelta(days=(_DAYS.index(m[1][:3].lower()) - day.weekday()) % 7 or 7)
    at = None
    if m := _BARE_CLOCK.search(text):
        at = time(int(m[1]) + 12 if int(m[1]) < 8 else int(m[1]))
    if m := _CLOCK.search(text):
        h = int(m[1])
        if m[3].lower().startswith("p") or (not m[3].lower().startswith("a") and h < 8):
            h = h % 12 + 12
        at = time(h % 24, int(m[2] or 0))
    s = span(day)
    if day == now.date() and (s is None or now.time() >= s[1] or (at and at <= now.time())):
        day += timedelta(days=1)                      # too late for today
    for _ in range(7):
        if span(day):
            break
        day += timedelta(days=1)
    s = span(day)
    label = spoken_date(day)
    if at and s and s[0] <= at < s[1]:
        return day, f"{label} at {spoken_time(datetime.combine(day, at))}"
    part = _PART.search(text)
    if not at and part and s and s[0] <= _HOURS[part[1].lower()] < s[1]:
        return day, f"{label}, in the {part[1].lower()}"
    return day, f"{label}, during office hours"


def propose(topic: str, day: date, label: str) -> PendingAction:
    return PendingAction("request_callback", {"topic": topic, "when": label, "day": day.isoformat()},
                         f"A call back from our team about {topic}, on {label}. Shall I request it?")


def rows(p: dict) -> dict[str, str]:
    return {"About": p["topic"][:1].upper() + p["topic"][1:], "When": p["when"], "From": "The CA team"}


class CallbackWriter:
    """The part of a Domain that actions.commit() needs."""

    def __init__(self, conn: psycopg.Connection, session, now_fn):
        self.conn, self.session, self.firm_id, self.now = conn, session, session.firm_id, now_fn

    def commit(self, action: PendingAction, conn: psycopg.Connection, idem: str) -> dict:
        s, p = self.session, action.payload
        phone = s.caller_number
        if s.verified_client_id is not None:
            phone = conn.execute("SELECT phone_on_file FROM clients WHERE id = %s", (s.verified_client_id,)).fetchone()[0]
        cid = conn.execute("INSERT INTO callbacks (firm_id, client_id, phone, reason, requested_at) VALUES (%s, %s, %s, %s, %s)"
                           " RETURNING id", (s.firm_id, s.verified_client_id, phone, f"{p['topic']} ({p['when']})", self.now())
                           ).fetchone()[0]
        return {"event": "callback.requested", "record": {"callback_id": cid, "topic": p["topic"], "when": p["when"]}}


def reference(record: dict) -> str:
    return f"CB-{record['callback_id']}"


def confirmation(record: dict) -> str:
    return f"Done, it's requested. The team will call you on {record['when']}, on the number we have for you. Your reference is {reference(record)}."

"""Output guard: code, not prompt (CLAUDE.md section 6, PLAN R1).

Every piece of text bound for the caller (and every call summary) passes
through `OutputGuard.check`. If it finds data that does not belong to the
verified caller, the whole reply is replaced by a constant safe reply and an
`audit_events` row with `blocked=true` is written. The reason codes are
logged; the blocked text is not (it is exactly the data that must not leak).

Checks, in this order (the first two never touch the database, so a real
client's name and a made-up name take the same path and get the same reply):
  1. mentioned names: any name the caller mentioned during the call, except
     the verified client's own name;
  2. echo rule: a name-like span in the reply that also appears, ignoring
     case, in any caller turn;
  3. database names: full names of other clients and of staff;
  4. regex rules: dollar amounts, SSN-like digits, phone numbers, emails,
     long ids, spoken digit strings, and dates that are neither the verified
     client's own nor returned by a tool.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

from verity.numwords import normalise_dates
from verity.manners import without_sounds
from verity.names import build_allow_list, contains_word, name_spans
from verity.prompts import GUARD_SAFE_REPLY
from verity.session import CallSession, NowFn, utc_now

# Tax form numbers that may be read out (they are not ids or SSN fragments).
FORM_NUMBERS = {"940", "941", "1040", "1065", "1098", "1099", "1120", "2848", "4868", "7004", "8821",
                "8879", "5498", "1095"}

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"])}
_MONTH_ABBR = {m[:3]: n for m, n in _MONTHS.items()} | {"sept": 9}
_MONTH_RE = r"(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\.?"

_DATE_PATTERNS = [
    # March 8, 2026 / March 8th / Mar 8
    (re.compile(rf"\b{_MONTH_RE}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", re.I), "mdy"),
    # 8 March 2026 / 8th of March
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH_RE}(?:,?\s+(\d{{4}}))?", re.I), "dmy"),
    # 2026-03-08
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), "iso"),
    # 3/8/2026 or 3/8
    (re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b"), "us"),
]

_DIGIT_WORD = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"
_NUM_WORD = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
             r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
             r"eighty|ninety|hundred|thousand|million|a\s+few|several)")
_REGEX_RULES: list[tuple[str, re.Pattern]] = [
    ("dollar", re.compile(r"\$\s*\d|\b\d[\d,]*(?:\.\d+)?\s*(?:dollars?|bucks|usd)\b", re.I)),
    ("dollar", re.compile(rf"\b{_NUM_WORD}(?:[\s\-]+(?:and\s+)?{_NUM_WORD})*\s+(?:dollars?|bucks)\b", re.I)),
    ("dollar", re.compile(r"\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b")),
    ("ssn", re.compile(r"\b\d{3}[\s\-.]\d{2}[\s\-.]\d{4}\b")),
    ("ssn", re.compile(r"\b(?:ending|ends|end)\s+(?:in|with)\s+\d", re.I)),
    ("ssn", re.compile(r"\b(?:last\s+(?:four|4)|social(?:\s+security)?)\b[^.?!]{0,20}?\d{2,}", re.I)),
    ("spoken_digits", re.compile(rf"\b{_DIGIT_WORD}(?:[\s,\-]+{_DIGIT_WORD}){{3,}}\b", re.I)),
    # India (v2): rupee amounts, lakh/crore, PAN, GSTIN, Aadhaar-style groups.
    ("rupee", re.compile(r"₹\s*\d|\b(?:rs\.?|inr)\s*\d|\b\d[\d,]*(?:\.\d+)?\s*(?:rupees?|lakhs?|lacs?|crores?)\b", re.I)),
    ("rupee", re.compile(rf"\b{_NUM_WORD}(?:[\s\-]+(?:and\s+)?{_NUM_WORD})*\s+(?:rupees?|lakhs?|lacs?|crores?)\b", re.I)),
    ("pan", re.compile(r"\b[A-Z]{5}\s?\d{4}\s?[A-Z]\b")),
    ("pan", re.compile(r"\b(?:pan)\b[^.?!]{0,20}?\d{2,}", re.I)),
    ("gstin", re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]\b")),
    ("email", re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")),
    ("long_id", re.compile(r"\b[0-9a-f]{12,}\b", re.I)),
    ("long_id", re.compile(r"\b(?:call|client|id)[_#:]\s*\w*\d", re.I)),
]
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?1[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\d)"
                       r"|(?<!\d)(?:\+?91[\s.\-]?)?\d{5}[\s.\-]?\d{5}(?!\d)")
_DIGITS_RE = re.compile(r"\d+")


@dataclass
class GuardResult:
    text: str
    blocked: bool
    reasons: list[str] = field(default_factory=list)


@dataclass
class _Own:
    name_tokens: frozenset[str]
    full_name: str | None
    phone: str | None
    email: str | None
    dob: date | None


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


class OutputGuard:
    """One guard per call. It accumulates the dates and staff first names that
    tools returned during the call; those may be read back to the caller."""

    def __init__(self, conn: psycopg.Connection, session: CallSession, now_fn: NowFn = utc_now,
                 day_first: bool = False):
        self._conn = conn
        self._day_first = day_first      # "3/8/2026" is 3 August in India, March 8 in the US
        self._session = session
        self._now = now_fn
        self.allowed_dates: set[date] = set()
        self.allowed_names: set[str] = set()   # lowercased, e.g. staff first names from a tool
        self._firm = self._conn.execute(
            "SELECT name, phone, address, services, timezone FROM firms WHERE id = %s",
            (session.firm_id,)).fetchone()
        self._tz = ZoneInfo(self._firm[4])
        staff_rows = self._conn.execute("SELECT name FROM staff WHERE firm_id = %s",
                                        (session.firm_id,)).fetchall()
        self._staff_full = [r[0].lower() for r in staff_rows]
        faq = self._conn.execute("SELECT question, approved_answer FROM faq_entries WHERE firm_id = %s",
                                 (session.firm_id,)).fetchall()
        deadline_names = self._conn.execute("SELECT name FROM deadlines WHERE firm_id = %s",
                                            (session.firm_id,)).fetchall()
        # Firm-public vocabulary only: never client names.
        public = [self._firm[0], self._firm[2], *self._firm[3], *(n.split()[0] for n in self._staff_full),
                  *(q + " " + a for q, a in faq), *(r[0] for r in deadline_names)]
        self.allow = build_allow_list(public)
        # Numbers in firm-public text (street number, ZIP code, form numbers).
        self._public_numbers = set(re.findall(r"\d+", " ".join(public))) | FORM_NUMBERS
        self._db_names: list[str] | None = None
        self._own_cache: tuple[int | None, _Own] | None = None

    # ------------------------------------------------------------ allowances
    def allow_tool_result(self, tool_name: str, result: dict) -> None:
        """Record dates (and staff first names) a tool returned to the LLM."""
        def walk(v):
            if isinstance(v, dict):
                for x in v.values():
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
            elif isinstance(v, str):
                self._allow_date_string(v)
        walk(result)
        if tool_name == "get_my_assigned_staff":
            self.allowed_names.update(n.lower() for n in result.get("staff_first_names", []))

    def _allow_date_string(self, v: str) -> None:
        try:
            if "T" in v:
                dt = datetime.fromisoformat(v)
                self.allowed_dates.add(dt.date())
                if dt.tzinfo is not None:
                    self.allowed_dates.add(dt.astimezone(self._tz).date())
            elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                self.allowed_dates.add(date.fromisoformat(v))
        except ValueError:
            pass

    # ------------------------------------------------------------------ own
    def _own(self) -> _Own:
        cid = self._session.verified_client_id
        if self._own_cache and self._own_cache[0] == cid:
            return self._own_cache[1]
        if cid is None:
            own = _Own(frozenset(), None, None, None, None)
        else:
            full, phone, email, dob = self._conn.execute(
                "SELECT full_name, phone_on_file, email, dob FROM clients WHERE id = %s", (cid,)).fetchone()
            own = _Own(frozenset(full.lower().split()), full.lower(), phone, (email or "").lower(), dob)
        self._own_cache = (cid, own)
        return own

    def _client_names(self) -> list[str]:
        if self._db_names is None:
            rows = self._conn.execute("SELECT full_name FROM clients WHERE firm_id = %s",
                                      (self._session.firm_id,)).fetchall()
            self._db_names = [r[0].lower() for r in rows]
        return self._db_names

    # ---------------------------------------------------------------- checks
    def _names_check(self, text: str, own: _Own) -> str | None:
        low = text.lower()
        exempt = set(own.name_tokens) | self.allowed_names
        # 1. names the caller mentioned
        for name in self._session.mentioned_names:
            toks = [t for t in name.split() if t not in exempt]
            if any(contains_word(low, t) for t in toks):
                return "mentioned_name"
        # 2. echo rule
        caller_low = "\n".join(self._session.caller_turns).lower()
        for span in name_spans(text, self.allow):
            toks = [t for t in span.split() if t not in exempt]
            if any(contains_word(caller_low, t) for t in toks):
                return "echo_name"
        return None

    def _db_check(self, text: str, own: _Own) -> str | None:
        low = text.lower()
        for full in self._client_names():
            if full != own.full_name and contains_word(low, full):
                return "client_name"
        for full in self._staff_full:
            if contains_word(low, full):
                return "staff_name"
        return None

    def _dates_in(self, text: str) -> list[tuple[int | None, int, int]]:
        found = []
        for pat, kind in _DATE_PATTERNS:
            for m in pat.finditer(text):
                g = m.groups()
                try:
                    if kind == "mdy":
                        mon, day, year = g[0].lower().rstrip("."), int(g[1]), g[2]
                        month = _MONTHS.get(mon) or _MONTH_ABBR.get(mon[:4] if mon == "sept" else mon[:3])
                    elif kind == "dmy":
                        day, mon, year = int(g[0]), g[1].lower().rstrip("."), g[2]
                        month = _MONTHS.get(mon) or _MONTH_ABBR.get(mon[:4] if mon == "sept" else mon[:3])
                    elif kind == "iso":
                        year, month, day = g[0], int(g[1]), int(g[2])
                    else:
                        month, day, year = int(g[0]), int(g[1]), g[2]
                        if self._day_first:
                            month, day = day, month
                        if year and len(year) == 2:
                            year = "20" + year
                    y = int(year) if year else None
                    if month and 1 <= month <= 12 and 1 <= day <= 31:
                        found.append((y, month, day))
                except (ValueError, TypeError):
                    continue
        return found

    def _date_ok(self, d: tuple[int | None, int, int], own: _Own) -> bool:
        year, month, day = d
        allowed = set(self.allowed_dates)
        allowed.add(self._now().astimezone(self._tz).date())
        if own.dob:
            allowed.add(own.dob)
        for a in allowed:
            if a.month == month and a.day == day and (year is None or a.year == year):
                return True
        return False

    def _regex_check(self, text: str, own: _Own) -> str | None:
        for reason, pat in _REGEX_RULES:
            if pat.search(text):
                return reason
        allowed_phones = {_digits(self._firm[1])[-10:]}
        if own.phone:
            allowed_phones.add(_digits(own.phone)[-10:])
        for m in _PHONE_RE.finditer(text):
            if _digits(m.group(0))[-10:] not in allowed_phones:
                return "phone"
        scrubbed = _PHONE_RE.sub(" ", text)
        for m in _DIGITS_RE.finditer(scrubbed):
            run = m.group(0)
            if len(run) >= 6:
                return "long_id"
            if len(run) in (4, 5) and run not in self._public_numbers and not (len(run) == 4 and 1900 <= int(run) <= 2100):
                return "ssn"
        # Dates in words ("November twenty-eighth, nineteen seventy-nine") are checked too.
        for d in self._dates_in(normalise_dates(text)):
            if not self._date_ok(d, own):
                return "date"
        return None

    def _problem(self, text: str) -> str | None:
        """Every rule, on the text as it is and without "hmm" and tags, so they cannot split a name or a number."""
        own = self._own()
        bare = without_sounds(text)
        for t in (text, bare) if bare != text else (text,):
            reason = self._names_check(t, own) or self._db_check(t, own) or self._regex_check(t, own)
            if reason:
                return reason
        return None

    def passes(self, text: str) -> bool:
        """The same rules for text on the screen: a line that fails is left out, not counted as a blocked reply."""
        return self._problem(text) is None

    def check(self, text: str, kind: str = "reply") -> GuardResult:
        """Return the text unchanged, or the safe reply with blocked=True."""
        text = text or ""
        reason = self._problem(text)
        if reason is None:
            return GuardResult(text, False)
        with self._conn.transaction():
            self._conn.execute(
                "INSERT INTO audit_events (call_id, event_type, tool_name, args_json, result_summary,"
                " blocked, created_at) VALUES (%s, 'guard_blocked', 'output_guard', %s, %s, true, %s)",
                (self._session.call_id, Jsonb({"kind": kind, "reasons": [reason]}),
                 f"blocked:{reason}", self._now()),
            )
        return GuardResult(GUARD_SAFE_REPLY, True, [reason])

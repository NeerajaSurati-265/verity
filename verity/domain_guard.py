"""Output guard for the v2 businesses (Gina, Meera, Alistair, Max).

Same design as the CPA guard (verity/guard.py): code, not prompt; default
deny; the whole reply is replaced by one constant safe line on any hit; only
reason codes are logged, never the blocked text. Every sentence is checked
before it is spoken (streaming checks each sentence on its own).

What may be said:
  * names: the caller's own stated name and the verified customer's name;
    business-public names (staff, dentists, the receptionist);
  * money: amounts in the public price list (menu, rooms, repairs) and amounts
    a tool returned this call (an order total, a quote);
  * codes (order / booking / ticket numbers): only ones a tool returned this
    call or the caller said themselves;
  * phone numbers: the business's own; the verified caller's own;
  * dates and times: today, public facts, and ones a tool returned this call.
Everything else matching a rule is blocked: other people's names (mentioned by
the caller or found in this business's customer list), other amounts, codes,
phones, emails, long digit runs, other dates.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

from verity import hindi
from verity.manners import without_sounds
from verity.guard import _DATE_PATTERNS, _MONTH_ABBR, _MONTHS, GuardResult
from verity.numwords import normalise_dates, spoken_amounts
from verity.names import build_allow_list, contains_word, name_spans, street_spans
from verity.session import CallSession, NowFn, utc_now

_CODE_RE = re.compile(r"\b(?:NP|KG|FX)[\s\-]?[A-Z0-9]{3,6}\b", re.I)
_MONEY_RE = re.compile(
    r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*(?:\.\d+)?)|\b(\d[\d,]*(?:\.\d+)?)\s*(?:rupees?|rs\b|/-)", re.I)
_VAGUE_MONEY = re.compile(r"\b(?:a\s+few|several|some)\s+rupees\b", re.I)
# Words this guard's businesses use that the shared word list lacks (a name rule would read them as people).
_DOMAIN_WORDS = ("reference", "references", "occupancy", "concierge")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s.\-]?)?\d{5}[\s.\-]?\d{5}(?!\d)"
                       r"|(?<!\d)(?:\+?1[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\d)")
_RULES = [
    ("email", re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")),
    ("pan", re.compile(r"\b[A-Z]{5}\s?\d{4}\s?[A-Z]\b")),
    ("spoken_digits", re.compile(r"\b(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"
                                 r"(?:[\s,\-]+(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)){3,}\b", re.I)),
    ("long_id", re.compile(r"\b[0-9a-f]{12,}\b", re.I)),
    ("last4", re.compile(r"\b(?:ending|ends|end)\s+(?:in|with)\s+\d", re.I)),
]
_DIGITS_RE = re.compile(r"\d+")


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def _amount(s: str) -> int | None:
    try:
        return int(round(float(s.replace(",", ""))))
    except ValueError:
        return None


def amounts_in(texts: list[str]) -> set[int]:
    """Rupee amounts written in public text (an offer)."""
    return {a for t in texts for m in _MONEY_RE.finditer(t) if (a := _amount(m.group(1) or m.group(2))) is not None}


@dataclass
class Allowances:
    names: set[str] = field(default_factory=set)        # lowercased tokens
    amounts: set[int] = field(default_factory=set)      # rupees
    codes: set[str] = field(default_factory=set)        # normalised "NP1234"
    numbers: set[str] = field(default_factory=set)      # digit strings that may appear
    dates: set[date] = field(default_factory=set)
    phones: set[str] = field(default_factory=set)       # last 10 digits


def _norm_code(c: str) -> str:
    return re.sub(r"[\s\-]", "", c).upper()


class DomainGuard:
    def __init__(self, conn: psycopg.Connection, session: CallSession, public_text: list[str],
                 public_amounts: set[int], now_fn: NowFn = utc_now, business_phone: str = "",
                 timezone: str = "Asia/Kolkata", safe_reply: str = ""):
        self._conn = conn
        self._session = session
        self._now = now_fn
        self._tz = ZoneInfo(timezone)
        self.safe_reply = safe_reply
        self.allow = build_allow_list([*public_text, *_DOMAIN_WORDS])
        self.public = Allowances(amounts=set(public_amounts),
                                 numbers=set(re.findall(r"\d+", " ".join(public_text))),
                                 phones={_digits(business_phone)[-10:]} if business_phone else set())
        self.public_names = {t for line in public_text for t in re.findall(r"[a-z]+", line.lower())}
        self.call = Allowances()           # grows with this call's tool results
        self.own_name_tokens: frozenset[str] = frozenset()
        self.takes_addresses = False       # set by the engine for domains that deliver
        self.not_people = lambda text: []  # set by the engine: "a Dell laptop" is a thing, not a person
        self.own_phone: str | None = None
        self._customer_names: list[str] | None = None

    # ------------------------------------------------------------ allowances
    def set_own(self, full_name: str | None, phone: str | None) -> None:
        """The verified customer (or the caller's own stated name before verification)."""
        if full_name:
            self.own_name_tokens = frozenset(full_name.lower().split())
        if phone:
            self.own_phone = _digits(phone)[-10:]

    def allow_result(self, result) -> None:
        """Allow amounts, codes, dates and numbers a tool returned this call."""
        def walk(k, v):
            if isinstance(v, dict):
                for kk, vv in v.items():
                    walk(kk, vv)
            elif isinstance(v, list):
                for x in v:
                    walk(k, x)
            elif isinstance(v, bool):
                return
            elif isinstance(v, (int, float)):
                key = (k or "").lower()
                if key.endswith("_paise"):
                    self.call.amounts.add(int(round(v / 100)))
                elif key.endswith("_rupees") or key in ("price", "rate", "total", "subtotal", "gst", "fee"):
                    self.call.amounts.add(int(round(v)))
                self.call.numbers.add(str(int(v)) if float(v).is_integer() else str(v))
            elif isinstance(v, str):
                for c in _CODE_RE.findall(v):
                    self.call.codes.add(_norm_code(c))
                for m in _MONEY_RE.finditer(v):
                    a = _amount(m.group(1) or m.group(2))
                    if a is not None:
                        self.call.amounts.add(a)
                self.call.numbers.update(re.findall(r"\d+", v))
                try:
                    if "T" in v and re.match(r"\d{4}-\d{2}-\d{2}T", v):
                        dt = datetime.fromisoformat(v)
                        self.call.dates.add(dt.date())
                        if dt.tzinfo is not None:
                            self.call.dates.add(dt.astimezone(self._tz).date())
                    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                        self.call.dates.add(date.fromisoformat(v))
                except ValueError:
                    pass
        walk("", result)

    def allow_dates(self, payload: dict) -> None:
        """Allow only the ISO dates of a proposed action; its free-text fields allow nothing."""
        for v in payload.values():
            if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T[\d:.]+(?:[+-]\d{2}:\d{2})?)?", v):
                self.call.dates.add(date.fromisoformat(v[:10]))

    def allow_caller_codes(self, text: str) -> None:
        """A code the caller said themselves may be repeated back to them."""
        for c in _CODE_RE.findall(text or ""):
            self.call.codes.add(_norm_code(c))

    # ------------------------------------------------------------------ checks
    def _customer_list(self) -> list[str]:
        if self._customer_names is None:
            rows = self._conn.execute("SELECT full_name FROM customers WHERE firm_id = %s",
                                      (self._session.firm_id,)).fetchall()
            self._customer_names = [r[0].lower() for r in rows]
        return self._customer_names

    def _names(self, text: str) -> str | None:
        hi = hindi.reply_names(text, self._session.mentioned_names, self._customer_list(),
                               self.own_name_tokens | self.call.names | self.public_names)
        if hi:
            return hi
        caller_low = "\n".join(self._session.caller_turns).lower()
        full_low = _CODE_RE.sub(" ", text).lower()      # the customer list is checked on the whole text, always
        if self.takes_addresses:                # the caller's own street address may be read back word for word
            for span in street_spans(text):
                if span.lower() in caller_low:
                    text = text.replace(span, " , ")
        for span in self.not_people(text):      # only what the caller said themselves; the customer list still sees it all
            if span.lower() in caller_low:
                text = text.replace(span, " , ")
        text = _CODE_RE.sub(" ", text)          # "FX-92730" is a code (checked below), not a name
        low = text.lower()
        exempt = set(self.own_name_tokens) | self.public_names | self.call.names
        for name in self._session.mentioned_names:
            if any(contains_word(low, t) for t in name.split() if t not in exempt):
                return "mentioned_name"
        for span in name_spans(text, self.allow):
            if any(contains_word(caller_low, t) for t in span.split() if t not in exempt):
                return "echo_name"
        own_full = " ".join(sorted(self.own_name_tokens))
        for full in self._customer_list():
            if " ".join(sorted(full.split())) != own_full and contains_word(full_low, full):
                return "customer_name"
        return None

    def _dates(self, text: str) -> str | None:
        allowed = self.public.dates | self.call.dates | {self._now().astimezone(self._tz).date()}
        for pat, kind in _DATE_PATTERNS:
            if kind in ("iso", "us"):
                continue                     # spoken replies use words; numeric dates fall to the digit rules
            for m in pat.finditer(text):
                g = m.groups()
                if kind == "mdy":
                    mon, day, year = g[0].lower().rstrip("."), int(g[1]), g[2]
                else:
                    day, mon, year = int(g[0]), g[1].lower().rstrip("."), g[2]
                month = _MONTHS.get(mon) or _MONTH_ABBR.get(mon[:4] if mon == "sept" else mon[:3])
                if not month or not 1 <= day <= 31:
                    continue
                y = int(year) if year else None
                if not any(a.month == month and a.day == day and (y is None or a.year == y) for a in allowed):
                    return "date"
        return None

    def _rules(self, text: str) -> str | None:
        if hindi.DEVANAGARI.search(text):       # Hindi digits, number words, months and rupees meet the same rules
            text = hindi.normalise(text)
        for reason, pat in _RULES:
            if pat.search(text):
                return reason
        amounts = self.public.amounts | self.call.amounts
        for m in _MONEY_RE.finditer(text):
            a = _amount(m.group(1) or m.group(2))
            if a is None or a not in amounts:
                return "money"
        # Amounts in words ("forty-two thousand rupees a night") follow the same rule. Years are not amounts.
        if _VAGUE_MONEY.search(text) or any(
                v is None or (v not in amounts and str(v) not in self.public.numbers | self.call.numbers)
                for v in spoken_amounts(text)):
            return "money"
        codes = self.call.codes
        for c in _CODE_RE.findall(text):
            if _norm_code(c) not in codes:
                return "code"
        phones = self.public.phones | ({self.own_phone} if self.own_phone else set())
        for m in _PHONE_RE.finditer(text):
            if _digits(m.group(0))[-10:] not in phones:
                return "phone"
        scrubbed = _PHONE_RE.sub(" ", _CODE_RE.sub(" ", _MONEY_RE.sub(" ", text)))
        known = self.public.numbers | self.call.numbers
        for m in _DIGITS_RE.finditer(scrubbed):
            run = m.group(0)
            if len(run) >= 6:
                return "long_id"
            if len(run) in (4, 5) and run not in known and not (len(run) == 4 and 1900 <= int(run) <= 2100):
                return "digits"
        return self._dates(normalise_dates(text))     # dates in words are checked too

    def _problem(self, text: str) -> str | None:
        """Also read without "hmm" and tags, so they cannot split a name or a number."""
        bare = without_sounds(text)
        return self._names(text) or self._rules(text) or ((self._names(bare) or self._rules(bare)) if bare != text else None)

    def passes(self, text: str) -> bool:
        """The same rules for text on the screen: a line that fails is left out, not counted as a blocked reply."""
        return self._problem(text) is None

    def check(self, text: str, kind: str = "reply") -> GuardResult:
        text = text or ""
        reason = self._problem(text)
        if reason is None:
            return GuardResult(text, False)
        with self._conn.transaction():
            self._conn.execute(
                "INSERT INTO audit_events (call_id, event_type, tool_name, args_json, result_summary, blocked,"
                " created_at) VALUES (%s, 'guard_blocked', 'output_guard', %s, %s, true, %s)",
                (self._session.call_id, Jsonb({"kind": kind, "reasons": [reason]}), f"blocked:{reason}", self._now()))
        return GuardResult(self.safe_reply, True, [reason])

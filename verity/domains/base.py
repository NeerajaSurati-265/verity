"""Shared pieces for the v2 business domains.

A domain (pizza, dental, hotel, repair) supplies:
  * public facts for the system prompt and the guard (menu, rooms, prices);
  * LLM tool schemas and their implementations, every one scoped to the
    verified caller (there is no tool that takes another person's name,
    phone or id);
  * the verification factors and how to check them;
  * `commit(action)`: the only write path, called by the action pipeline
    after the caller said an explicit "yes" (verity/actions.py).

Verification answers are found in the caller's words by code
(`extract_factors`) and never reach the LLM; it sees placeholders and a
true/false result, exactly as in the CPA engine.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

import psycopg
from psycopg.types.json import Jsonb

from verity.classifier import self_names
from verity.cards import CardState
from verity.session import CallSession, NowFn
from verity.verification import DIGIT_WORDS, extract_credentials

LOCKOUT_FAILURES = 5
LOCKOUT_WINDOW = timedelta(hours=24)
MAX_ATTEMPTS = 2
REDACTED = "[redacted]"

# Reference codes as spoken or typed: "NP-1284", "n p 1284", "FX 9 1 4 1 5", "KG-23RD7".
_CODE_PATTERNS = {
    "order_no": re.compile(r"\b(n\s*p)[\s\-#:]*((?:\d[\s\-]?){3}\d)\b", re.I),
    "booking_ref": re.compile(r"\b(k\s*g)[\s\-#:]*((?:[a-z0-9][\s\-]?){4}[a-z0-9])\b", re.I),
    "ticket_no": re.compile(r"\b(f\s*x)[\s\-#:]*((?:\d[\s\-]?){4}\d)\b", re.I),
}
_CODE_IN_WORDS = re.compile(r"\b(n\s*p|k\s*g|f\s*x)((?:[\s,\-]+(?:zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple))+)\b", re.I)
_CODE_PREFIX = {"order_no": "NP-", "booking_ref": "KG-", "ticket_no": "FX-"}
_PLACEHOLDER = {"order_no": "[order number given]", "booking_ref": "[booking reference given]",
                "ticket_no": "[ticket number given]", "dob": "[date of birth given]",
                "phone_last4": "[last 4 digits given]", "loan_last4": "[last 4 digits given]", "name": "[name given]"}
_ENDS_IN = re.compile(r"\b(?:ends?|ending)\s+(?:in|with)\s+(?=\d|zero|oh|one|two|three|four|five|six|seven|eight|nine)",
                     re.I)
_NAME_STOP = {"calling", "here", "looking", "just", "trying", "wondering", "the", "a", "not", "sure", "fine"}


def fn_schema(name: str, description: str, props: dict | None = None, required: list[str] | None = None) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": props or {}, "required": required or []}}}


@dataclass
class Factors:
    found: dict[str, str] = field(default_factory=dict)
    redacted: str = ""
    third_party: bool = False


def _code_digits(m: re.Match) -> str:
    """"n p one double two three" -> "n p 1223"."""
    out, times = "", 1
    for w in re.findall(r"[a-z]+", m.group(2).lower()):
        if w in ("double", "triple"):
            times = 2 if w == "double" else 3
        else:
            out, times = out + DIGIT_WORDS[w] * times, 1
    return f"{m.group(1)} {out}"


def extract_factors(text: str, wanted: list[str], today, asked: bool = False) -> Factors:
    """Find verification answers in one caller turn and replace them with placeholders."""
    out = Factors(redacted=_CODE_IN_WORDS.sub(_code_digits, text or ""))
    for key in ("order_no", "booking_ref", "ticket_no"):
        if key not in wanted:
            continue
        m = _CODE_PATTERNS[key].search(out.redacted)
        if m:
            out.found[key] = _CODE_PREFIX[key] + re.sub(r"[\s\-]", "", m.group(2)).upper()
            out.redacted = out.redacted[:m.start()] + _PLACEHOLDER[key] + out.redacted[m.end():]
    last4 = next((k for k in ("phone_last4", "loan_last4") if k in wanted), None)
    if last4 or "dob" in wanted:
        # "my phone ends in 7513": the CPA parser reads "in 7513" as a year, so say what it is.
        out.redacted = _ENDS_IN.sub("last digits ", out.redacted)
        c = extract_credentials(out.redacted, asked_for_last4=asked, today=today, day_first=True)
        out.third_party = c.third_party
        out.redacted = c.redacted
        if c.last4 and last4:
            out.found[last4] = c.last4
        if c.dob and "dob" in wanted:
            out.found["dob"] = c.dob
    if "name" in wanted:
        names = [n for n in self_names(out.redacted) if n.split()[0] not in _NAME_STOP and len(n.split()) >= 2]
        if names:
            out.found["name"] = max(names, key=len)
    return out


def norm_name(n: str) -> str:
    n = re.sub(r"\b(mr|mrs|ms|miss|dr|shri|smt)\.?\s+", "", (n or "").lower())
    return " ".join(sorted(re.findall(r"[a-z]+", n)))


@dataclass
class Identity:
    customer_id: int | None      # None when the record has no customers row (a pizza order)
    full_name: str
    phone: str
    scope: dict[str, Any] = field(default_factory=dict)   # e.g. {"reservation_id": 7}


@dataclass
class PendingAction:
    kind: str                     # place_order, book, reschedule, cancel, book_room, ...
    payload: dict
    read_back: str                # what the caller is asked to confirm (code-written)
    asked_times: int = 1


class Domain:
    """Base class. Subclasses set KIND, FACTORS, tool schemas and implementations."""

    KIND = ""
    FACTORS: list[str] = []          # verification factors, all required together
    VERIFY_TOOLS: set[str] = set()   # tools that need a verified caller
    TOOL_NAMES: frozenset[str] = frozenset()     # filled in from tool_schemas()
    TAKES_ADDRESSES = False          # callers give a delivery address ("4 Sample Road" is then not a person)

    def __init__(self, conn: psycopg.Connection, firm_id: int, session: CallSession, now_fn: NowFn, tz):
        self.conn = conn
        self.firm_id = firm_id
        self.session = session
        self.now = now_fn
        self.tz = tz
        self.identity: Identity | None = None
        self.failed_attempts = 0
        self.general_only = False
        self.pending: PendingAction | None = None
        self.card = CardState()
        self.lang = "en"                 # the language of the caller's last turn (engine)
        self.TOOL_NAMES = frozenset(t["function"]["name"] for t in self.tool_schemas())

    # ---------------------------------------------------------------- facts
    def public_facts(self) -> str:
        return ""

    def public_text(self) -> list[str]:
        return []

    def public_amounts(self) -> set[int]:
        return set()

    def tool_schemas(self) -> list[dict]:
        return []

    # ------------------------------------------------------------- dispatch
    def allowed_args(self, name: str) -> list[str]:
        fn = getattr(self, f"tool_{name}")
        return [p for p in inspect.signature(fn).parameters]

    def call(self, name: str, args: dict) -> dict:
        if name in self.VERIFY_TOOLS and self.identity is None:
            return {"error": "verification_required"}
        return getattr(self, f"tool_{name}")(**args)

    # --------------------------------------------------------- verification
    def audit(self, event_type: str, tool: str | None, args: dict, summary: str, blocked: bool = False) -> None:
        self.conn.execute(
            "INSERT INTO audit_events (call_id, event_type, tool_name, args_json, result_summary, blocked, created_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (self.session.call_id, event_type, tool, Jsonb(args), summary, blocked, self.now()))

    def _recent_failures(self) -> int:
        return self.conn.execute(
            "SELECT count(*) FROM audit_events a JOIN call_logs c ON c.call_id = a.call_id"
            " WHERE a.event_type = 'verify_failed' AND c.firm_id = %s AND c.caller_number = %s AND a.created_at > %s",
            (self.firm_id, self.session.caller_number, self.now() - LOCKOUT_WINDOW)).fetchone()[0]

    def lookup(self, factors: dict[str, str]) -> Identity | None:
        """Return the one customer matching ALL factors, else None. Subclasses implement."""
        raise NotImplementedError

    def verify(self, factors: dict[str, str]) -> bool:
        """One verification attempt. The reason is audited for staff, never returned."""
        args = {k: REDACTED for k in factors}
        with self.conn.transaction():
            if self.identity is not None:
                self.audit("verify_caller", "verify_caller", args, "already_verified")
                return True
            self.conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                              (f"verify:{self.firm_id}:{self.session.caller_number}",))
            reason = None
            ident = None
            if self.general_only:
                reason = "general_only"
            elif self._recent_failures() >= LOCKOUT_FAILURES:
                reason = "locked"
            elif any(f not in factors for f in self.FACTORS):
                reason = "missing_factor"
            else:
                ident = self.lookup(factors)
                reason = None if ident else "no_match"
            if ident is not None:
                self.identity = ident
                if ident.customer_id is not None:
                    self.conn.execute("UPDATE call_logs SET verified_customer_id = %s WHERE call_id = %s",
                                      (ident.customer_id, self.session.call_id))
                self.audit("verify_succeeded", "verify_caller", args, "verified")
                return True
            self.failed_attempts += 1
            if self.failed_attempts >= MAX_ATTEMPTS:
                self.general_only = True
            self.audit("verify_failed", "verify_caller", args, f"failed:{reason}")
            return False

    # -------------------------------------------------------------- actions
    def propose(self, kind: str, payload: dict, read_back: str) -> dict:
        """Hold an action until the caller says yes. Returns what the LLM sees."""
        self.pending = PendingAction(kind, payload, read_back)
        self.card.proposed(kind, self.card_rows(self.pending))
        self.audit("action_proposed", kind, {"kind": kind}, "awaiting_confirmation")
        return {"needs_confirmation": True, "read_back": read_back,
                "instruction": "Read this back to the caller exactly and ask them to say yes to confirm. "
                               "Nothing is saved until they say yes."}

    def commit(self, action: PendingAction, conn: psycopg.Connection, idem: str) -> dict:
        """Write the record + outbox event inside `conn`'s open transaction. Subclasses implement."""
        raise NotImplementedError

    def not_people(self, text: str) -> list[str]:
        """Stretches of the caller's words that look like names but are things (a laptop's brand). Decided from
        the words alone, never from customer data."""
        return []

    # ---------------------------------------------------------------- card
    def card_rows(self, action: PendingAction) -> dict[str, str]:
        """The proposed action as label -> value, from its validated payload."""
        return {}

    def card_ref(self, kind: str, record: dict) -> str | None:
        """The reference the caller gets, from the committed record."""
        return None

    def live_rows(self) -> dict[str, str]:
        """Rows that are always computed fresh (a cart)."""
        return {}

    def draft_from(self, name: str, args: dict, out: dict) -> None:
        """Add what a tool call has settled so far to the draft card. `args` come from the model: use only
        values that `out` or the domain has checked."""

    def confirmation_text(self, action: PendingAction, record: dict) -> str:
        raise NotImplementedError


def paise_to_rupees(p: int) -> str:
    r = p / 100
    return f"₹{int(r):,}" if r.is_integer() else f"₹{r:,.2f}"


def rupees(n: int) -> str:
    return f"₹{n:,}"


def spoken_time(dt: datetime) -> str:
    h12 = dt.hour % 12 or 12
    suffix = "a.m." if dt.hour < 12 else "p.m."
    return f"{h12}{':%02d' % dt.minute if dt.minute else ''} {suffix}"


def spoken_date(d) -> str:
    return f"{d.strftime('%A')} {d.day} {d.strftime('%B')}"


ToolImpl = Callable[..., dict]

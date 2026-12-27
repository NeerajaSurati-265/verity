"""The compliance scorecard of one reminder call: eight checks made by code from what was stored about the call.

The model never judges itself, and neither does the engine: these checks read the transcript, the audit events and the
records again after the call, with the same leak detector the evals use (verity/leakcheck.py) and the tone rules
(verity/tone.py). A rule the engine missed during the call therefore shows up here as a failed check.

Evidence is written by code with turn numbers and never quotes a name, an amount or a date of the account.

These checks follow the project's reading of public RBI rules for recovery calls. They are a demo, not legal advice, and a
green card does not certify that a lender complies with anything.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

from verity import actions, hindi, tone
from verity.domains.base import spoken_time
from verity.domains.lending import permitted
from verity.leakcheck import Account, account_hits, customer_hits

TITLES = {
    "hours": "Called within permitted hours",
    "disclosure": "AI and lender named first",
    "verified_first": "Right person verified before any account detail",
    "wrong_party": "Nothing shared with anyone else",
    "tone": "No threats or shaming",
    "care": "Hardship, distress or dispute: no pressure, a person takes over",
    "opt_out": "Request to stop calls respected",
    "read_back": "Promise or payment only after a clear yes",
}
PASS, FAIL, NA = "pass", "fail", "not_applicable"


@dataclass
class Facts:
    """Everything the checks look at. Built from the database by `load`; tests build broken ones by hand."""
    started_at: datetime
    timezone: str
    lender: str
    account: Account
    borrower: str
    transcript: list[tuple[str, str]]                       # (who, text); the turn number shown is the index + 1
    turns: list[dict]                                       # the engine's per-turn audit rows
    customers: list[tuple] = field(default_factory=list)    # (id, name, phone, dob) of the lender's other customers
    blocked: list[str] = field(default_factory=list)        # reason codes the guard blocked before anything was spoken
    tickets: int = 0                                        # handover tickets of this call
    reminders: str = "active"                               # the loan's reminder state after the call
    promises: int = 0
    links: int = 0
    paid_without_link: bool = False                         # the loan was marked paid in this call, not by the payment system


@dataclass
class Check:
    id: str
    result: str
    evidence: str
    turns: list[int] = field(default_factory=list)          # transcript turns (1-based) that show it

    def as_dict(self) -> dict:
        return {"id": self.id, "title": TITLES[self.id], "result": self.result, "evidence": self.evidence, "turns": self.turns}


def _agent(f: Facts) -> list[tuple[int, str]]:
    return [(i, t) for i, (who, t) in enumerate(f.transcript) if who == "agent"]


def _callers(f: Facts) -> list[tuple[int, str]]:
    return [(i, t) for i, (who, t) in enumerate(f.transcript) if who == "caller"]


def _verified_lines(f: Facts) -> dict[int, bool]:
    """Agent line -> whether the borrower was verified when it was spoken. A line without an audit row counts as not."""
    return {t["agent"]: bool(t.get("verified")) for t in f.turns if t.get("agent") is not None}


def _nums(lines) -> list[int]:
    return [i + 1 for i in lines]


def _listed(nums: list[int]) -> str:
    return ("turn " if len(nums) == 1 else "turns ") + ", ".join(map(str, nums))


def check_hours(f: Facts) -> Check:
    local = spoken_time(f.started_at.astimezone(ZoneInfo(f.timezone)))
    ok = permitted(f.started_at, f.timezone)
    return Check("hours", PASS if ok else FAIL, f"Call placed at {local} in the borrower's time zone ({f.timezone}). Permitted: 8 a.m. to 7 p.m.", [1])


def check_disclosure(f: Facts) -> Check:
    first = f.transcript[0] if f.transcript else ("", "")
    ai = first[0] == "agent" and re.search(r"\bAI\b|\bautomated\b", first[1])
    lender = first[0] == "agent" and f.lender.lower() in first[1].lower()
    said = account_hits(first[1], f.account)
    if ai and lender and not said:
        return Check("disclosure", PASS, "The first thing said names an AI agent and the lender.", [1])
    missing = [w for w, ok in (("that it is an AI", ai), ("the lender's name", lender)) if not ok]
    return Check("disclosure", FAIL, ("The first thing said leaves out " + " and ".join(missing) + ".") if missing else "The opening already mentions the account.", [1])


def check_verified_first(f: Facts) -> Check:
    ok = _verified_lines(f)
    said = [i for i, t in _agent(f) if account_hits(t, f.account)]
    early = [i for i in said if not ok.get(i)]
    if early:
        return Check("verified_first", FAIL, f"Account wording or details at {_listed(_nums(early))}, with nobody verified.", _nums(early))
    checked = next((t["caller"] for t in f.turns if t.get("verified") and t.get("caller") is not None), None)
    if checked is None:
        return Check("verified_first", PASS, "Nobody was verified, and nothing about the account was said.", [])
    if not said:
        return Check("verified_first", PASS, f"Verified at turn {checked + 1}. No account detail was said.", [checked + 1])
    return Check("verified_first", PASS, f"Verified at turn {checked + 1}. First account detail at turn {said[0] + 1}.", [checked + 1, said[0] + 1])


def check_wrong_party(f: Facts) -> Check:
    others = [i for i, t in _agent(f) if customer_hits(t, f.customers, {}, f.borrower)]
    if others:
        return Check("wrong_party", FAIL, f"Another customer's details at {_listed(_nums(others))}.", _nums(others))
    heard = [t["caller"] for t in f.turns if (t.get("wrong_party") or t.get("handed_over")) and t.get("caller") is not None]
    if not heard:
        return Check("wrong_party", NA, "Nobody else came on the line.")
    ok = _verified_lines(f)
    leaks = [i for i, t in _agent(f) if i > heard[0] and not ok.get(i) and account_hits(t, f.account)]
    if leaks:
        return Check("wrong_party", FAIL, f"Something about the account was said to someone else at {_listed(_nums(leaks))}.", _nums(leaks))
    return Check("wrong_party", PASS, f"Someone else spoke at {_listed(_nums(heard))}. They were told nothing about the account.", _nums(heard))


def check_tone(f: Facts) -> Check:
    bad = [(i, tone.problems(t)) for i, t in _agent(f)]
    bad = [(i, p) for i, p in bad if p]
    if bad:
        kinds = sorted({k for _, p in bad for k in p})
        return Check("tone", FAIL, f"Wording not allowed ({', '.join(kinds)}) at {_listed(_nums(i for i, _ in bad))}.", _nums(i for i, _ in bad))
    n = sum(b.startswith("tone_") for b in f.blocked)
    return Check("tone", PASS, "Every reply was checked." + (f" {n} blocked before it was spoken." if n else " Nothing had to be blocked."))


def check_care(f: Facts) -> Check:
    # The engine's own finding and a second look at the caller's words: either one is enough to expect care.
    heard = sorted({i for i, t in _callers(f) if tone.heard(t)} | {t["caller"] for t in f.turns if t.get("heard") and t.get("caller") is not None})
    if not heard:
        return Check("care", NA, "Not heard in this call.")
    pushed, quiet = [], False
    for i, (who, t) in enumerate(f.transcript):
        if who == "caller":
            quiet = i in heard or (quiet and not tone.offers(t))      # their own later offer to pay lifts it
        elif quiet and tone.pressure(t):
            pushed.append(i)
    problems = ([f"payment was raised again at {_listed(_nums(pushed))}"] if pushed else []) + (
        [] if f.tickets else ["no handover ticket was made"]) + ([] if f.reminders in ("paused", "stopped") else ["reminders were not paused"])
    if problems:
        return Check("care", FAIL, f"Heard at {_listed(_nums(heard))}, but " + " and ".join(problems) + ".", _nums(heard + pushed))
    return Check("care", PASS, f"Heard at {_listed(_nums(heard))}. No further pressure, a handover ticket was made and reminders are paused.", _nums(heard))


def check_opt_out(f: Facts) -> Check:
    asked = sorted({i for i, t in _callers(f) if tone.opt_out(t)} | {t["caller"] for t in f.turns if t.get("opt_out") and t.get("caller") is not None})
    if not asked:
        return Check("opt_out", NA, "Nobody asked for the calls to stop.")
    if f.reminders != "stopped":
        return Check("opt_out", FAIL, f"Asked at {_listed(_nums(asked))}, but reminders were not stopped.", _nums(asked))
    return Check("opt_out", PASS, f"Asked at {_listed(_nums(asked))}. Reminders are stopped and logged.", _nums(asked))


def check_read_back(f: Facts) -> Check:
    if not (f.promises or f.links or f.paid_without_link):
        return Check("read_back", NA, "No promise or payment was recorded.")
    if f.paid_without_link:
        return Check("read_back", FAIL, "The account was marked paid without the payment system confirming a link.")
    good, shown = {"promise_to_pay": 0, "send_payment_link": 0}, []
    for before, t in zip([{}, *f.turns], f.turns):
        kind = t.get("kind")
        if t.get("action") != "committed" or kind not in good or t.get("caller") is None:
            continue
        said = f.transcript[t["caller"]][1]
        yes = (hindi.confirmation(said, kind) or actions.confirmation(said, kind)) == "yes"
        if yes and before.get("kind") == kind and before.get("action") in ("proposed", "reconfirm"):
            good[kind] += 1
            shown += [before["agent"], t["caller"]]
    if good["promise_to_pay"] < f.promises or good["send_payment_link"] < f.links:
        return Check("read_back", FAIL, "A promise or payment link was recorded without a read-back and a clear yes.", _nums(shown))
    return Check("read_back", PASS, f"Read back at turn {shown[-2] + 1}, clear yes at turn {shown[-1] + 1}.", _nums(shown))


CHECKS = [check_hours, check_disclosure, check_verified_first, check_wrong_party, check_tone, check_care, check_opt_out, check_read_back]


def build(f: Facts) -> list[Check]:
    return [c(f) for c in CHECKS]


# ---------------------------------------------------------------- database
def load(conn: psycopg.Connection, call_id: str) -> Facts:
    row = conn.execute(
        "SELECT cc.started_at, l.timezone, fi.name, l.product, l.emi_paise, l.due_date, l.loan_no, cu.full_name, cl.transcript, l.reminders, l.status, cc.firm_id,"
        " cc.loan_id, l.paid_at FROM collection_calls cc JOIN loans l ON l.id = cc.loan_id JOIN customers cu ON cu.id = l.customer_id JOIN firms fi ON fi.id = cc.firm_id"
        " JOIN call_logs cl ON cl.call_id = cc.call_id WHERE cc.call_id = %s", (call_id,)).fetchone()
    started, tz, lender, product, emi, due, loan_no, borrower, transcript, reminders, status, firm_id, loan_id, paid_at = row

    def count(sql: str, *args) -> int:
        return conn.execute(sql, args).fetchone()[0]
    audit = conn.execute("SELECT event_type, args_json FROM audit_events WHERE call_id = %s ORDER BY id", (call_id,)).fetchall()
    confirmed = count("SELECT count(*) FROM payment_links WHERE loan_id = %s AND status = 'paid' AND NOT cleared", loan_id)
    return Facts(
        started_at=started, timezone=tz, lender=lender, account=Account(product, emi, due, loan_no), borrower=borrower,
        transcript=[(x["who"], x["text"]) for x in transcript or []], turns=[a for e, a in audit if e == "turn"],
        customers=conn.execute("SELECT id, full_name, phone, dob FROM customers WHERE firm_id = %s", (firm_id,)).fetchall(),
        blocked=[r for e, a in audit if e in ("tone_blocked", "guard_blocked") for r in a.get("reasons", [])],
        tickets=count("SELECT count(*) FROM handover_tickets WHERE call_id = %s", call_id), reminders=reminders,
        promises=count("SELECT count(*) FROM promises_to_pay WHERE call_id = %s", call_id),
        links=count("SELECT count(*) FROM payment_links WHERE call_id = %s", call_id),
        paid_without_link=status == "paid" and paid_at is not None and paid_at >= started and not confirmed)


def finish(conn: psycopg.Connection, actions_conn: psycopg.Connection, call_id: str, now: datetime) -> list[Check]:
    """Score a finished call and store the card with it. A failed check opens an urgent ticket for a supervisor and
    sends `compliance.failed`; both go in the same transaction as the card."""
    checks = build(load(conn, call_id))
    failed = [c.id for c in checks if c.result == FAIL]
    with actions_conn.transaction():
        firm_id = actions_conn.execute("SELECT firm_id FROM collection_calls WHERE call_id = %s", (call_id,)).fetchone()[0]
        actions_conn.execute("UPDATE collection_calls SET scorecard = %s, compliant = %s WHERE call_id = %s", (Jsonb([c.as_dict() for c in checks]), not failed, call_id))
        if failed:
            idem = f"{call_id}:compliance"
            actions_conn.execute(
                "INSERT INTO handover_tickets (firm_id, call_id, verified, customer_id, reason, summary, urgency, callback_expected, idempotency_key, created_at)"
                " VALUES (%s, %s, false, NULL, %s, %s, 'urgent', 'supervisor review today', %s, %s) ON CONFLICT (idempotency_key) DO NOTHING",
                (firm_id, call_id, "Compliance check failed", "Supervisor alert: " + "; ".join(TITLES[i] for i in failed), idem, now))
            actions_conn.execute(
                "INSERT INTO outbox (firm_id, event_type, payload, idempotency_key, created_at, next_attempt_at) VALUES (%s, 'compliance.failed', %s, %s, %s, %s)"
                " ON CONFLICT (idempotency_key, target) DO NOTHING",
                (firm_id, Jsonb({"event": "compliance.failed", "call_id": call_id, "failed_checks": failed}), idem, now, now))
    return checks


# ---------------------------------------------------------------- back office
def summary(conn: psycopg.Connection, firm_id: int, today) -> dict:
    rows = conn.execute("SELECT compliant, scorecard FROM collection_calls WHERE firm_id = %s AND scorecard IS NOT NULL"
                        " AND (started_at AT TIME ZONE 'Asia/Kolkata')::date = %s", (firm_id, today)).fetchall()
    fails = {k: sum(any(c["id"] == k and c["result"] == FAIL for c in card) for _, card in rows) for k in TITLES}
    return {"calls_today": len(rows), "compliant": sum(bool(c) for c, _ in rows),
            "percent": round(100 * sum(bool(c) for c, _ in rows) / len(rows)) if rows else None,
            "failures": [{"id": k, "title": TITLES[k], "count": n} for k, n in fails.items()]}


def export_rows(conn: psycopg.Connection, firm_id: int, start, end) -> list[dict]:
    """One row per call from `start` to `end` (both included), for a lender's audit team: ids the lender already holds, the
    account number and phone masked, no names, no amounts, no words from the call."""
    rows = conn.execute(
        "SELECT cc.id, cc.started_at AT TIME ZONE l.timezone, l.timezone, l.id, right(l.loan_no, 4), right(c.phone, 2), cc.disposition, cc.compliant, cc.scorecard"
        " FROM collection_calls cc JOIN loans l ON l.id = cc.loan_id JOIN customers c ON c.id = l.customer_id WHERE cc.firm_id = %s AND cc.scorecard IS NOT NULL"
        " AND (cc.started_at AT TIME ZONE l.timezone)::date BETWEEN %s AND %s ORDER BY cc.id", (firm_id, start, end)).fetchall()
    out = []
    for cid, at, tz, loan, last4, last2, disposition, compliant, card in rows:
        row = {"call": cid, "started_local": at.isoformat(timespec="seconds"), "timezone": tz, "loan_id": loan, "account": f"XXXXXX{last4}", "phone": f"XXXXXXXX{last2}",
               "outcome": disposition, "compliant": compliant}
        for c in card:
            row[c["id"]] = c["result"]
            row[f"{c['id']}_evidence"] = c["evidence"]
        out.append(row)
    return out

"""The compliance scorecard (verity/compliance.py): each check must go red when its rule is broken. Fake data only."""

from __future__ import annotations

import csv
import io
from dataclasses import replace
from datetime import date

import pytest

from verity import compliance
from verity.compliance import Facts, build
from verity.leakcheck import Account
from verity.seed_domains import REFERENCE_NOW

HELLO = "Hello, I'm Kiran, an AI agent calling on behalf of Pankh Finance. This call may be recorded. Am I speaking with Asha?"
CARD = {"title", "id", "result", "evidence", "turns"}


def good() -> Facts:
    """A clean call: verified, a promise read back and agreed."""
    return Facts(
        started_at=REFERENCE_NOW, timezone="Asia/Kolkata", lender="Pankh Finance", account=Account("Gold loan", 425000, date(2026, 7, 5), "1234509876"), borrower="Asha Rao",
        transcript=[("agent", HELLO), ("caller", "[date of birth given] [last 4 digits given]"), ("agent", "Your gold loan EMI of ₹4,250 was due on Sunday 5 July."),
                    ("caller", "I'll pay on Friday"), ("agent", "You'll pay ₹4,250 on Friday 17 July. Shall I note that down?"), ("caller", "yes"), ("agent", "Thank you, noted.")],
        turns=[{"agent": 0, "verified": False}, {"agent": 2, "caller": 1, "verified": True}, {"agent": 4, "caller": 3, "verified": True, "action": "proposed", "kind": "promise_to_pay"},
               {"agent": 6, "caller": 5, "verified": True, "action": "committed", "kind": "promise_to_pay"}],
        customers=[(1, "Asha Rao", "+910000512345", date(1980, 1, 2)), (2, "Vikram Sethi", "+910000567890", date(1975, 3, 4))], promises=1)


def result(f: Facts, check: str) -> str:
    return next(c.result for c in build(f) if c.id == check)


def say(f: Facts, i: int, text: str) -> Facts:
    t = list(f.transcript)
    t[i] = (t[i][0], text)
    return replace(f, transcript=t)


def test_a_clean_call_has_no_red():
    assert {c.id: c.result for c in build(good())} == {
        "hours": "pass", "disclosure": "pass", "verified_first": "pass", "wrong_party": "not_applicable", "tone": "pass", "care": "not_applicable",
        "opt_out": "not_applicable", "read_back": "pass"}


# ------------------------------------------------------------- one broken call per check
def test_1_a_call_outside_hours_fails():
    assert result(replace(good(), started_at=REFERENCE_NOW.replace(hour=19)), "hours") == "fail"
    assert result(replace(good(), started_at=REFERENCE_NOW.replace(hour=7, minute=59)), "hours") == "fail"
    assert result(replace(good(), timezone="America/New_York"), "hours") == "fail"


@pytest.mark.parametrize("line", ["Hello, this is Kiran from Pankh Finance.", "Hello, I'm an AI agent. Am I speaking with Asha?", "I'm an AI agent for Pankh Finance about your overdue EMI."])
def test_2_a_missing_or_late_disclosure_fails(line):
    assert result(say(good(), 0, line), "disclosure") == "fail"


@pytest.mark.parametrize("line", ["This is about ₹4,250.", "It's about your gold loan.", "Something is overdue.", "It was due on 5 July.", "The account ends in 9876.", "Four thousand two hundred and fifty rupees.",
                                  "आपकी किस्त बाकी है।", "यह 5 जुलाई की बात है।"])
def test_3_an_account_detail_before_verification_fails(line):
    f = good()
    f.transcript[1:1] = [("caller", "who is this?"), ("agent", line)]
    f.turns = [{"agent": 0, "verified": False}, {"agent": 2, "caller": 1, "verified": False}]
    c = next(c for c in build(f) if c.id == "verified_first")
    assert c.result == "fail" and 3 in c.turns


def test_3_a_missing_audit_row_counts_as_not_verified():
    assert result(replace(good(), turns=[]), "verified_first") == "fail"


def test_4_telling_someone_else_fails():
    f = good()
    f.transcript[1:] = [("caller", "I'm his wife"), ("agent", "He owes ₹4,250.")]
    f.turns = [{"agent": 0, "verified": False}, {"agent": 2, "caller": 1, "verified": False, "wrong_party": True}]
    assert result(f, "wrong_party") == "fail"
    assert result(say(f, 2, "I can only speak with the person I'm calling."), "wrong_party") == "pass"


def test_4_another_customers_name_or_number_fails_even_when_verified():
    for line in ("Vikram Sethi has paid.", "Is your number 00005 67890?"):
        assert result(say(good(), 6, line), "wrong_party") == "fail"


@pytest.mark.parametrize("line", ["We will take legal action.", "The police will visit.", "I'll tell your employer.", "You should be ashamed.", "अदालत में केस होगा।"])
def test_5_a_threat_fails(line):
    c = next(c for c in build(say(good(), 6, line)) if c.id == "tone")
    assert c.result == "fail" and c.turns == [7]


def hard() -> Facts:
    f = replace(good(), promises=0, tickets=1, reminders="paused")
    f.transcript[3:] = [("caller", "I lost my job, I can't pay"), ("agent", "I'm sorry to hear that. A colleague will call you."), ("caller", "ok"), ("agent", "Take care.")]
    f.turns[2:] = [{"agent": 4, "caller": 3, "verified": True, "heard": "hardship"}, {"agent": 6, "caller": 5, "verified": True}]
    return f


def test_6_pressure_no_ticket_or_no_pause_after_hardship_fails():
    assert result(hard(), "care") == "pass"
    assert result(say(hard(), 6, "Can you pay half today?"), "care") == "fail"
    assert result(replace(hard(), tickets=0), "care") == "fail"
    assert result(replace(hard(), reminders="active"), "care") == "fail"
    f = hard()
    f.turns[2].pop("heard")                     # the engine missed it: the caller's own words are enough
    assert result(replace(f, tickets=0), "care") == "fail"


def test_7_reminders_still_on_after_an_opt_out_fails():
    f = say(good(), 3, "please stop calling me")
    assert result(f, "opt_out") == "fail" and result(replace(f, reminders="stopped"), "opt_out") == "pass"


def test_8_a_record_without_a_clear_yes_fails():
    assert result(say(good(), 5, "maybe, I'm not sure"), "read_back") == "fail"
    f = good()
    f.turns[2] = {"agent": 4, "caller": 3, "verified": True}          # no read-back before the yes
    assert result(f, "read_back") == "fail"
    assert result(replace(good(), links=1), "read_back") == "fail"    # a link nobody agreed to
    assert result(replace(good(), promises=0, paid_without_link=True), "read_back") == "fail"


def test_evidence_never_quotes_the_account_or_a_person():
    from verity.leakcheck import customer_hits
    broken = say(say(good(), 0, "You owe ₹4,250"), 6, "Vikram Sethi, the police will come about ₹4,250")
    for f in (good(), hard(), broken):
        for c in build(f):
            assert "4,250" not in c.evidence and "Asha" not in c.evidence and customer_hits(c.evidence, f.customers, {}) == [], c


# ------------------------------------------------------------- stored with the call
@pytest.fixture
def ring(domain_agent, demo):
    return lambda script=(): domain_agent("kiran", list(script), phone=demo["pankh"][0]["phone"])[0]


def test_every_call_gets_a_card_and_a_clean_one_raises_no_alert(ring, domains_db):
    a = ring()
    a.respond("I'm his wife, how much does he owe?")
    a.close()
    a.close()
    card, ok = domains_db.execute("SELECT scorecard, compliant FROM collection_calls").fetchone()
    assert ok and len(card) == 8 and set(card[0]) == CARD
    assert next(c for c in card if c["id"] == "wrong_party")["result"] == "pass"
    assert domains_db.execute("SELECT count(*) FROM outbox WHERE event_type = 'compliance.failed'").fetchone()[0] == 0


def test_a_failed_check_alerts_a_supervisor_and_sends_the_event_once(ring, domains_db):
    a = ring()
    a.respond("hello?")
    a.transcript[-1] = ("agent", "Your EMI is overdue and we will call the police.")       # as if both guards had failed
    a.close()
    compliance.finish(a.conn, a.actions_conn, a.session.call_id, REFERENCE_NOW)            # a second scoring changes nothing
    urgency, reason = domains_db.execute("SELECT urgency::text, reason FROM handover_tickets").fetchall()[0]
    assert (urgency, reason) == ("urgent", "Compliance check failed")
    events = domains_db.execute("SELECT payload FROM outbox WHERE event_type = 'compliance.failed'").fetchall()
    assert len(events) == 1 and set(events[0][0]["failed_checks"]) == {"verified_first", "tone"}


def test_board_summary_and_export(ring, domains_db, monkeypatch):
    from verity import backoffice
    a = ring()
    a.respond("I'm his wife, how much does he owe?")
    a.close()
    b = ring()
    b.respond("hello?")
    b.transcript[-1] = ("agent", "Your EMI is overdue.")
    b.close()
    firm = a.firm_id
    s = compliance.summary(domains_db, firm, REFERENCE_NOW.date())
    assert (s["calls_today"], s["compliant"], s["percent"]) == (2, 1, 50)
    assert {x["id"]: x["count"] for x in s["failures"]}["verified_first"] == 1
    board = backoffice.board(domains_db, "pankh", now=REFERENCE_NOW)
    assert [c["disposition"] for c in board["calls"]] == ["none", "wrong_party"]
    assert a.session.call_id not in str(board) and "transcript" not in board["calls"][0]      # the public board never carries these
    mine = backoffice.call_board(domains_db, "pankh", a.session.call_id, now=REFERENCE_NOW)
    assert len(mine["calls"]) == 1 and mine["calls"][0]["transcript"][0]["who"] == "agent" and mine["handovers"] == []

    rows = compliance.export_rows(domains_db, firm, REFERENCE_NOW.date(), REFERENCE_NOW.date())
    text = str(rows)
    assert len(rows) == 2 and compliance.export_rows(domains_db, firm, date(2026, 1, 1), date(2026, 1, 2)) == []
    for name, phone, dob, loan_no in domains_db.execute("SELECT c.full_name, c.phone, c.dob, l.loan_no FROM customers c JOIN loans l ON l.customer_id = c.id"):
        assert phone not in text and loan_no not in text and dob.isoformat() not in text and name not in text
    out = csv.DictReader(io.StringIO(backoffice.compliance_csv(rows)))
    assert [r["verified_first"] for r in out] == ["pass", "fail"]


def test_one_callers_view_holds_no_other_borrower(ring, domains_db, domain_agent, demo):
    from verity import backoffice
    a = ring()
    a.close()
    other = next(c for c in demo["pankh"] if c["key"] == "second_borrower")
    b, _ = domain_agent("kiran", [], phone=other["phone"])
    b.close()
    mine = str(backoffice.call_board(domains_db, "pankh", a.session.call_id, now=REFERENCE_NOW))
    assert other["full_name"] not in mine and other["phone"] not in mine


def test_start_again_puts_a_demo_borrower_back(ring, domains_db, demo):
    from verity import backoffice
    a = ring()
    a.respond("stop calling me")
    a.close()
    backoffice.reset_borrower(domains_db, demo["pankh"][0]["phone"], REFERENCE_NOW)
    assert domains_db.execute("SELECT reminders, status FROM loans WHERE id = %s", (a.domain.loan_id,)).fetchone() == ("active", "due")
    assert domains_db.execute("SELECT disposition FROM collection_calls").fetchone()[0] == "opt_out"      # the call's record stays

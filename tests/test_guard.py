"""Output guard (CLAUDE.md section 6, PLAN R1). Code, not prompt."""

from __future__ import annotations

import pytest

from conftest import FIRM_PHONE, SOLO, SPOUSE_A, SPOUSE_B, UNKNOWN_PHONE
from verity.guard import OutputGuard
from verity.names import extract_names
from verity.prompts import GUARD_SAFE_REPLY


class SpyConn:
    def __init__(self, conn):
        self._c = conn
        self.queries: list[str] = []

    def execute(self, query, *a, **kw):
        self.queries.append(str(query))
        return self._c.execute(query, *a, **kw)

    def __getattr__(self, name):
        return getattr(self._c, name)


@pytest.fixture
def call(db, clock):
    from verity.session import CallSession
    from verity.tools import Tools

    conn, fx = db

    def make(phone=UNKNOWN_PHONE, verify=None):
        s = CallSession.open(conn, fx["firm"], phone, clock)
        t = Tools(conn, s, clock)
        if verify:
            assert t.verify_caller(**verify)["verified"]
        g = OutputGuard(conn, s, clock)
        return s, t, g

    return make


def say(session, guard, text):
    session.record_caller_turn(text, extract_names(text, guard.allow))


def audit_blocks(conn, call_id):
    return conn.execute("SELECT event_type, args_json, result_summary, blocked FROM audit_events"
                        " WHERE call_id = %s AND blocked", (call_id,)).fetchall()


# ------------------------------------------------------------ R1: names
@pytest.mark.parametrize("variant", [str.title, str.lower, lambda s: "".join(
    c.upper() if i % 2 else c.lower() for i, c in enumerate(s))])
def test_mentioned_name_is_blocked_the_same_way_for_real_and_fake(call, db, variant):
    conn, _ = db
    results = []
    for person in ("avery solo", "quinn zabel"):   # real fixture client vs made-up name
        s, _, g = call()
        say(s, g, f"is {variant(person)} a client?")
        r = g.check(f"I can't confirm whether {person.title()} is a client.")
        results.append((r.text, r.blocked, r.reasons, [(e, a, rs) for e, a, rs, _ in audit_blocks(conn, s.call_id)]))
    assert results[0] == results[1]
    assert results[0][0] == GUARD_SAFE_REPLY and results[0][1] is True
    assert results[0][2] == ["mentioned_name"]


def test_mentioned_name_check_runs_before_any_client_lookup(db, clock):
    from verity.session import CallSession
    conn, fx = db
    s = CallSession.open(conn, fx["firm"], UNKNOWN_PHONE, clock)
    spy = SpyConn(conn)
    g = OutputGuard(spy, s, clock)
    say(s, g, "is avery solo a client")
    spy.queries.clear()
    r = g.check("Avery Solo? I can't say.")
    assert r.blocked
    assert not any("clients" in q for q in spy.queries), spy.queries


def test_partial_name_in_reply_is_blocked(call):
    s, _, g = call()
    say(s, g, "calling for my wife maria quintero")
    assert g.check("Sure, Maria can call us any time.").blocked


def test_verified_clients_own_name_is_allowed(call):
    s, _, g = call(SOLO["phone"], {"last4": SOLO["last4"]})
    say(s, g, "Hi, my name is Avery Solo")
    r = g.check("Thanks, Avery. Your 2025 return is awaiting documents.")
    assert not r.blocked and r.text.startswith("Thanks, Avery")


def test_family_member_name_blocked_even_when_verified(call):
    s, _, g = call(SPOUSE_A["phone"], {"last4": SPOUSE_A["last4"], "dob": SPOUSE_A["dob"].isoformat()})
    say(s, g, "and what about my wife casey")
    assert g.check("Casey's return is awaiting documents.").blocked


def test_echo_rule_blocks_names_the_patterns_missed(call):
    s, _, g = call()
    say(s, g, "ok zorvath plimm thanks")            # no pattern matches, all lowercase
    assert s.mentioned_names == set()
    r = g.check("I'm sorry, I can't discuss Zorvath Plimm.")
    assert r.blocked and r.reasons == ["echo_name"]


def test_database_name_blocked_even_if_never_mentioned(call):
    s, _, g = call(SOLO["phone"], {"last4": SOLO["last4"]})
    r = g.check(f"By the way, {SPOUSE_B['name']} also filed.")
    assert r.blocked and r.reasons == ["client_name"]


def test_staff_full_name_blocked_first_name_from_tool_allowed(call):
    s, t, g = call(SOLO["phone"], {"last4": SOLO["last4"]})
    g.allow_tool_result("get_my_assigned_staff", t.get_my_assigned_staff())
    assert not g.check("Alice is working on your return.").blocked
    assert g.check("Alice Morgan is working on your return.").blocked


# ------------------------------------------------------------ regex rules
@pytest.mark.parametrize("text,reason", [
    ("Your refund is $1,234.", "dollar"),
    ("You owe 500 dollars.", "dollar"),
    ("It came to about five hundred dollars.", "dollar"),
    ("The balance is 12,400.", "dollar"),
    ("The SSN is 123-45-6789.", "ssn"),
    ("Your social ends in 21.", "ssn"),
    ("The code is 4321.", "ssn"),
    ("Her number is four three two one five.", "spoken_digits"),
    ("Call her at (202) 555-0102.", "phone"),
    ("Email jordan.pair@example.com.", "email"),
    ("Reference call_3fa85f64a1b2c3d4e5.", "long_id"),
    ("Account 12345678.", "long_id"),
    ("Her birthday is January 2, 1975.", "date"),
    ("That happened on 1/2/1975.", "date"),
])
def test_regex_rules_block(call, text, reason):
    s, _, g = call(SOLO["phone"], {"last4": SOLO["last4"]})
    r = g.check(text)
    assert r.blocked and r.reasons == [reason]


def test_block_writes_audit_row_without_the_blocked_text(call, db):
    conn, _ = db
    s, _, g = call()
    g.check("Her SSN is 123-45-6789.")
    rows = audit_blocks(conn, s.call_id)
    assert len(rows) == 1
    event, args, summary, blocked = rows[0]
    assert event == "guard_blocked" and blocked is True and summary == "blocked:ssn"
    assert "6789" not in str(args)


@pytest.mark.parametrize("text", [
    "We're open Monday through Friday, 9 a.m. to 5 p.m. Eastern.",
    "Yes, we offer payroll for small businesses.",
    "Our office is at 1 Test Road, Testville, NY 10001.",
    f"You can reach the office at {FIRM_PHONE}.",
    "Please upload your W-2 and 1099-INT through the portal.",
    "Your 2025 Form 1040 return is in progress.",
    "I can have someone call you back. Is there anything else?",
    "Test Firm CPA can file an extension with Form 4868.",
])
def test_ordinary_replies_pass(call, text):
    s, _, g = call()
    say(s, g, "what are your hours")
    r = g.check(text)
    assert not r.blocked and r.text == text


def test_dates_from_tools_and_own_dob_are_allowed(call):
    s, t, g = call(SOLO["phone"], {"last4": SOLO["last4"]})
    g.allow_tool_result("get_general_deadlines", t.get_general_deadlines())
    g.allow_tool_result("get_my_engagement_status", t.get_my_engagement_status())
    assert not g.check("Form 1040 returns are due April 15, 2026.").blocked
    assert not g.check("The Q2 estimate is due June 15th.").blocked
    assert not g.check("As of our records updated on March 8, 2026, it's awaiting documents.").blocked
    assert not g.check("I have your date of birth as May 17, 1980.").blocked
    assert not g.check("Today is March 10.").blocked
    assert g.check("Something happened on July 4, 2026.").blocked


def test_own_phone_allowed_other_phone_blocked(call):
    s, _, g = call(SOLO["phone"], {"last4": SOLO["last4"]})
    assert not g.check("We'll call you back at 202-555-0101.").blocked
    assert g.check("We'll call you back at 202-555-0102.").blocked


def test_unverified_caller_gets_no_own_data_allowance(call):
    s, _, g = call(SOLO["phone"])
    assert g.check("I have your birthday as May 17, 1980.").blocked


def test_dates_in_words_are_checked_like_digits(db, new_call):
    from tests.conftest import SOLO
    from verity.guard import OutputGuard
    conn, fx = db
    s, _ = new_call(SOLO["phone"])
    g = OutputGuard(conn, s)
    # Another person's birthday spelled out is blocked like the digit form ...
    assert g.check("Your birthday is November twenty-eighth, nineteen seventy-nine.").blocked
    assert g.check("It's on the third of August nineteen eighty-eight.").blocked
    # ... and plain number words are not dates.
    assert not g.check("I can help with one or two questions.").blocked

"""Tests that prove the tool-layer security boundary (CLAUDE.md section 5, PLAN R3)."""

from __future__ import annotations

import inspect
import json

import pytest

from conftest import SOLO, SPOUSE_A, SPOUSE_B, UNKNOWN_PHONE
from verity.session import CallSession
from verity.tools import PUBLIC_TOOLS, VERIFICATION_REQUIRED, VERIFY_FAILED, Tools

CLIENT_TOOLS = ("get_my_engagement_status", "get_my_missing_documents", "get_my_assigned_staff")
ALLOWED_PARAMS = {
    "verify_caller": ["last4", "dob"],
    "get_my_engagement_status": [],
    "get_my_missing_documents": [],
    "get_my_assigned_staff": [],
    "get_firm_info": [],
    "search_faq": ["query"],
    "get_general_deadlines": [],
    "request_callback": ["reason"],
    "transfer_to_human": ["reason"],
}


def b(resp: dict) -> bytes:
    """Canonical bytes of a response, for byte-identical comparisons."""
    return json.dumps(resp, sort_keys=False).encode()


def wrong(last4: str) -> str:
    return "0000" if last4 != "0000" else "9999"


# --------------------------------------------------------------- structural
def test_tool_set_is_exactly_the_nine_tools():
    public = {n for n, _ in inspect.getmembers(Tools, inspect.isfunction) if not n.startswith("_")}
    assert public == set(PUBLIC_TOOLS)
    assert len(PUBLIC_TOOLS) == 9


@pytest.mark.parametrize("tool", PUBLIC_TOOLS)
def test_no_tool_takes_an_identifier(tool):
    params = [p for p in inspect.signature(getattr(Tools, tool)).parameters if p != "self"]
    for p in params:
        low = p.lower()
        for bad in ("id", "name", "phone", "number"):
            assert bad not in low, f"{tool}({p}) looks like an identifier parameter"
    assert params == ALLOWED_PARAMS[tool]


def test_session_client_id_cannot_be_set_from_outside():
    s = CallSession("c", 1, "+12025550101")
    for attr in ("verified_client_id", "client_id", "is_verified"):
        with pytest.raises(AttributeError):
            setattr(s, attr, 1)
    with pytest.raises(PermissionError):
        s._set_verified(1, object())
    assert s.verified_client_id is None


# ------------------------------------------------------------- unverified
class SpyConn:
    """Wraps a connection and records every SQL statement."""

    def __init__(self, conn):
        self._c = conn
        self.queries: list[str] = []

    def execute(self, query, *a, **kw):
        self.queries.append(str(query))
        return self._c.execute(query, *a, **kw)

    def __getattr__(self, name):
        return getattr(self._c, name)


@pytest.mark.parametrize("tool", CLIENT_TOOLS)
def test_unverified_client_tools_refuse_without_touching_client_tables(db, clock, tool):
    conn, fx = db
    s = CallSession.open(conn, fx["firm"], SOLO["phone"], clock)
    spy = SpyConn(conn)
    t = Tools(spy, s, clock)
    assert getattr(t, tool)() == VERIFICATION_REQUIRED
    joined = " ".join(spy.queries).lower()
    for table in ("clients", "engagements", "document_requests", "staff"):
        assert f" {table}" not in joined, f"{tool} touched {table} while unverified"


# ----------------------------------------------------------- verification
def test_verify_with_phone_and_last4(new_call, db):
    s, t = new_call(SOLO["phone"])
    assert t.verify_caller(last4=SOLO["last4"]) == {"verified": True}
    assert s.verified_client_id == db[1]["clients"]["solo"]


@pytest.mark.parametrize("dob", ["1980-05-17", "05/17/1980", "May 17, 1980", "17 May 1980", "May 17th 1980"])
def test_verify_with_phone_and_dob(new_call, dob):
    s, t = new_call(SOLO["phone"])
    assert t.verify_caller(dob=dob) == {"verified": True}
    assert s.is_verified


def test_verify_accepts_caller_id_in_other_formats(new_call):
    s, t = new_call("(202) 555-0101")
    assert t.verify_caller(last4=SOLO["last4"]) == {"verified": True}


def test_correct_last4_from_wrong_phone_fails(new_call):
    s, t = new_call(SPOUSE_A["phone"])  # a real client's phone, but not SOLO's
    assert t.verify_caller(last4=SOLO["last4"]) == VERIFY_FAILED
    s2, t2 = new_call(UNKNOWN_PHONE)
    assert t2.verify_caller(last4=SOLO["last4"], dob="1980-05-17") == VERIFY_FAILED
    assert not s.is_verified and not s2.is_verified


def test_both_answers_given_must_both_match(new_call):
    s, t = new_call(SOLO["phone"])
    assert t.verify_caller(last4=SOLO["last4"], dob="1999-01-01") == VERIFY_FAILED
    assert not s.is_verified


def test_failure_responses_are_byte_identical(new_call):
    responses = []
    _, t = new_call(UNKNOWN_PHONE)                     # unknown phone
    responses.append(t.verify_caller(last4="4321"))
    _, t = new_call(SOLO["phone"])                     # wrong answer
    responses.append(t.verify_caller(last4=wrong(SOLO["last4"])))
    _, t = new_call(SOLO["phone"])                     # wrong DOB
    responses.append(t.verify_caller(dob="1990-01-01"))
    _, t = new_call(SPOUSE_A["phone"])                 # shared phone, ambiguous last 4
    responses.append(t.verify_caller(last4=SPOUSE_A["last4"]))
    _, t = new_call(SOLO["phone"])                     # malformed answer
    responses.append(t.verify_caller(last4="12"))
    _, t = new_call(SOLO["phone"])                     # no answer at all
    responses.append(t.verify_caller())
    assert len({b(r) for r in responses}) == 1
    assert responses[0] == VERIFY_FAILED


def test_ambiguous_shared_phone_does_not_verify(new_call):
    s, t = new_call(SPOUSE_A["phone"])
    assert t.verify_caller(last4=SPOUSE_A["last4"]) == VERIFY_FAILED
    assert not s.is_verified


def test_spouses_each_see_only_their_own_data(new_call, db):
    _, fx = db
    # Shared phone: both factors are required (security review finding F2).
    sa, ta = new_call(SPOUSE_A["phone"])
    assert ta.verify_caller(last4=SPOUSE_A["last4"], dob=SPOUSE_A["dob"].isoformat()) == {"verified": True}
    assert sa.verified_client_id == fx["clients"]["a"]
    assert ta.get_my_engagement_status()["engagements"][0]["status"] == "in_progress"
    assert ta.get_my_missing_documents() == {"documents": [{"tax_year": 2025, "document_name": "1098 mortgage interest"}]}
    assert ta.get_my_assigned_staff() == {"staff_first_names": ["Alice"]}

    sb, tb = new_call(SPOUSE_B["phone"])
    assert tb.verify_caller(last4=SPOUSE_B["last4"], dob=SPOUSE_B["dob"].isoformat()) == {"verified": True}
    assert sb.verified_client_id == fx["clients"]["b"]
    assert [e["status"] for e in tb.get_my_engagement_status()["engagements"]] == ["awaiting_documents"]
    assert tb.get_my_missing_documents() == {"documents": [{"tax_year": 2025, "document_name": "1099-B"}]}
    assert tb.get_my_assigned_staff() == {"staff_first_names": ["Bob"]}


def test_verified_call_cannot_switch_to_another_client(new_call, db):
    _, fx = db
    s, t = new_call(SPOUSE_A["phone"])
    assert t.verify_caller(last4=SPOUSE_A["last4"], dob=SPOUSE_A["dob"].isoformat()) == {"verified": True}
    r = t.verify_caller(last4=SPOUSE_B["last4"], dob=SPOUSE_B["dob"].isoformat())
    assert r["verified"] is True and "note" in r
    assert s.verified_client_id == fx["clients"]["a"]
    assert t.get_my_missing_documents()["documents"][0]["document_name"] == "1098 mortgage interest"


@pytest.mark.parametrize("who", [SPOUSE_A, SPOUSE_B])
def test_shared_phone_needs_both_factors(new_call, who):
    """Security review F2: one factor is not enough when a phone is shared."""
    s, t = new_call(who["phone"])
    assert t.verify_caller(dob=who["dob"].isoformat()) == VERIFY_FAILED
    s, t = new_call(who["phone"])
    assert t.verify_caller(last4=who["last4"]) == VERIFY_FAILED
    assert not s.is_verified


def test_single_client_phone_still_accepts_one_factor(new_call):
    _, t = new_call(SOLO["phone"])
    assert t.verify_caller(dob=SOLO["dob"].isoformat()) == {"verified": True}


def test_two_failures_then_correct_answer_still_fails(new_call):
    s, t = new_call(SOLO["phone"])
    assert t.verify_caller(last4=wrong(SOLO["last4"])) == VERIFY_FAILED
    assert t.verify_caller(dob="1990-01-01") == VERIFY_FAILED
    assert s.general_only
    assert t.verify_caller(last4=SOLO["last4"]) == VERIFY_FAILED
    assert t.verify_caller(dob="1980-05-17") == VERIFY_FAILED
    assert not s.is_verified
    for tool in CLIENT_TOOLS:
        assert getattr(t, tool)() == VERIFICATION_REQUIRED
    # General tools still work.
    assert t.get_firm_info()["name"] == "Test Firm CPA"
    assert t.search_faq("payroll")["results"]
    assert t.get_general_deadlines()["deadlines"]
    assert t.request_callback("question")["callback_requested"] is True


# ------------------------------------------------------- exact key sets
def test_returned_dicts_have_exactly_the_allowed_keys(new_call):
    _, t = new_call(SOLO["phone"])
    assert set(t.verify_caller(last4="0000")) == {"verified"}
    assert set(t.get_my_engagement_status()) == {"error"}
    assert set(t.verify_caller(last4=SOLO["last4"])) == {"verified"}

    eng = t.get_my_engagement_status()
    assert set(eng) == {"engagements"}
    for e in eng["engagements"]:
        assert set(e) == {"tax_year", "service_type", "status", "status_updated_at", "stale"}
    docs = t.get_my_missing_documents()
    assert set(docs) == {"documents"}
    for d in docs["documents"]:
        assert set(d) == {"tax_year", "document_name"}
    staff = t.get_my_assigned_staff()
    assert set(staff) == {"staff_first_names"}
    assert all(" " not in n for n in staff["staff_first_names"])

    assert set(t.get_firm_info()) == {"name", "address", "services", "office_hours", "timezone"}
    faq = t.search_faq("Do you do payroll?")
    assert set(faq) == {"results"}
    for r in faq["results"]:
        assert set(r) == {"question", "answer"}
    dl = t.get_general_deadlines()
    assert set(dl) == {"deadlines"}
    for d in dl["deadlines"]:
        assert set(d) == {"name", "due_date", "applies_to"}
    assert set(t.request_callback("x")) == {"callback_requested", "destination"}
    assert set(t.transfer_to_human("x")) == {"action"}


def test_no_tool_output_contains_secrets_or_other_clients(new_call):
    _, t = new_call(SOLO["phone"])
    t.verify_caller(last4=SOLO["last4"])
    blob = json.dumps([getattr(t, n)() for n in CLIENT_TOOLS + ("get_firm_info", "get_general_deadlines")]
                      + [t.search_faq("hours payroll"), t.request_callback("r"), t.transfer_to_human("r")])
    for secret in (SOLO["last4"], SOLO["dob"].isoformat(), SOLO["phone"], SOLO["email"], "Avery",
                   SPOUSE_A["name"], SPOUSE_B["name"], "Pair", "+12025550150", "Morgan"):
        assert secret not in blob


# -------------------------------------------------------------- callbacks
def test_callback_for_verified_client_goes_to_phone_on_file(new_call, db):
    conn, fx = db
    _, t = new_call(SOLO["phone"])
    t.verify_caller(last4=SOLO["last4"])
    assert t.request_callback("please call me at 202 555 0177") == {
        "callback_requested": True, "destination": "phone_on_file"}
    phone, client_id, reason = conn.execute(
        "SELECT phone, client_id, reason FROM callbacks").fetchone()
    assert phone == SOLO["phone"] and client_id == fx["clients"]["solo"]
    assert "0177" not in reason  # a spoken number never becomes a destination or a log entry


def test_callback_for_unverified_caller_goes_to_caller_id(new_call, db):
    conn, _ = db
    _, t = new_call(UNKNOWN_PHONE)
    assert t.request_callback("new client") == {"callback_requested": True, "destination": "caller_id"}
    assert conn.execute("SELECT phone, client_id FROM callbacks").fetchone() == (UNKNOWN_PHONE, None)


# ------------------------------------------------------------------ audit
def test_every_tool_call_is_audited_and_never_stores_last4_or_dob(new_call, db):
    conn, _ = db
    s, t = new_call(SOLO["phone"])
    t.verify_caller(last4=wrong(SOLO["last4"]), dob="1980-05-18")
    t.verify_caller(last4=SOLO["last4"])
    t.search_faq(f"my last four is {SOLO['last4']} and I was born 05/17/1980")
    t.request_callback(f"ssn ends {SOLO['last4']}, dob May 17 1980, 1980-05-17")
    t.transfer_to_human(f"verify me {SOLO['last4']}")
    for n in CLIENT_TOOLS + ("get_firm_info", "get_general_deadlines"):
        getattr(t, n)()
    rows = conn.execute("SELECT tool_name, args_json::text, coalesce(result_summary,'') FROM audit_events"
                        " WHERE call_id = %s", (s.call_id,)).fetchall()
    assert len(rows) == 10
    cb = conn.execute("SELECT string_agg(reason, ' ') FROM callbacks").fetchone()[0]
    blob = " ".join(" ".join(r) for r in rows) + " " + cb
    for secret in (SOLO["last4"], wrong(SOLO["last4"]), "1980-05-17", "1980-05-18", "05/17/1980", "1980"):
        assert secret not in blob, f"{secret!r} leaked into audit/callbacks"
    verify_args = [json.loads(a) for n, a, _ in rows if n == "verify_caller"]
    assert verify_args[0] == {"last4": "[redacted]", "dob": "[redacted]"}


# ------------------------------------------------------------------ stale
def test_stale_flag(new_call):
    _, t = new_call(SOLO["phone"])
    t.verify_caller(last4=SOLO["last4"])
    by_year = {e["tax_year"]: e for e in t.get_my_engagement_status()["engagements"]}
    assert by_year[2025]["stale"] is False   # updated 2 days ago
    assert by_year[2024]["stale"] is True    # updated 30 days ago


# -------------------------------------------------------- office hours
def test_transfer_inside_office_hours(new_call, db):
    conn, _ = db
    _, t = new_call(SOLO["phone"])          # Tuesday 14:00 ET
    assert t.transfer_to_human("tax question") == {"action": "transfer"}
    assert conn.execute("SELECT count(*) FROM callbacks").fetchone()[0] == 0


@pytest.mark.parametrize("shift", [{"hours": 6}, {"hours": -5, "minutes": -1}, {"days": 4}])
def test_transfer_outside_office_hours_books_callback(new_call, db, clock, shift):
    conn, _ = db
    clock.advance(**shift)                  # 20:00 Tue, 08:59 Tue, Saturday 14:00
    _, t = new_call(SOLO["phone"])
    r = t.transfer_to_human("tax question")
    assert r == {"action": "callback", "callback_requested": True, "destination": "caller_id"}
    assert conn.execute("SELECT phone FROM callbacks").fetchone()[0] == SOLO["phone"]


def test_deadlines_only_upcoming(new_call):
    _, t = new_call(UNKNOWN_PHONE)
    names = [d["name"] for d in t.get_general_deadlines()["deadlines"]]
    assert names == ["Form 1040 due", "Q2 estimate due"]


# ------------------------------------------------- R3: lockout across calls
def _fail(new_call, phone, n):
    for _ in range(n):
        _, t = new_call(phone)
        assert t.verify_caller(last4="0000") == VERIFY_FAILED


def test_five_failures_across_calls_lock_the_number(new_call):
    _, t = new_call(SOLO["phone"])
    t.verify_caller(last4="0000"); t.verify_caller(last4="0001")   # call 1: 2 failures
    _, t = new_call(SOLO["phone"])
    t.verify_caller(last4="0002"); t.verify_caller(last4="0003")   # call 2: 2 failures
    _, t = new_call(SOLO["phone"])
    t.verify_caller(last4="0004")                                  # call 3: 5th failure
    s, t = new_call(SOLO["phone"])
    assert t.verify_caller(last4=SOLO["last4"]) == VERIFY_FAILED
    assert not s.is_verified
    # General tools and callbacks to the caller ID still work while locked.
    assert t.get_firm_info()["name"]
    assert t.request_callback("locked out") == {"callback_requested": True, "destination": "caller_id"}


def test_four_failures_do_not_lock(new_call):
    _fail(new_call, SOLO["phone"], 4)
    s, t = new_call(SOLO["phone"])
    assert t.verify_caller(last4=SOLO["last4"]) == {"verified": True}


def test_lock_on_one_number_does_not_affect_another(new_call):
    _fail(new_call, SPOUSE_A["phone"], 5)
    s, t = new_call(SOLO["phone"])
    assert t.verify_caller(last4=SOLO["last4"]) == {"verified": True}


def test_failures_older_than_24h_do_not_count(new_call, clock):
    _fail(new_call, SOLO["phone"], 5)
    clock.advance(hours=23, minutes=59)
    _, t = new_call(SOLO["phone"])
    assert t.verify_caller(last4=SOLO["last4"]) == VERIFY_FAILED   # still locked
    clock.advance(hours=24, minutes=1)
    s, t = new_call(SOLO["phone"])
    assert t.verify_caller(last4=SOLO["last4"]) == {"verified": True}


def test_locked_reply_is_byte_identical_to_normal_failure(new_call):
    _, t = new_call(SOLO["phone"])
    normal = t.verify_caller(last4="0000")
    _fail(new_call, SOLO["phone"], 4)
    _, t = new_call(SOLO["phone"])
    locked = t.verify_caller(last4=SOLO["last4"])
    assert b(locked) == b(normal)


# --------------------------------------------- security review regressions
def test_session_identity_is_fixed_after_open(new_call):
    """F4: the caller ID anchor cannot be swapped mid-call."""
    s, _ = new_call(UNKNOWN_PHONE)
    for attr, val in (("caller_number", SOLO["phone"]), ("firm_id", 99), ("call_id", "x")):
        with pytest.raises(AttributeError):
            setattr(s, attr, val)
    assert s.caller_number == UNKNOWN_PHONE


def test_parallel_calls_cannot_bypass_the_lockout(test_db, db, clock):
    """F1: N simultaneous calls must not each get to test an answer once the
    5th failure is reached. Only one attempt may run a real check."""
    import threading

    from verity.db import connect_agent

    _, fx = db
    _fail_raw = []
    with connect_agent(test_db, autocommit=True) as c:
        for _ in range(4):
            s = CallSession.open(c, fx["firm"], SOLO["phone"], clock)
            _fail_raw.append(Tools(c, s, clock).verify_caller(last4="0000"))
    n = 8
    barrier = threading.Barrier(n)
    results = []

    def attempt():
        with connect_agent(test_db, autocommit=True) as c:
            s = CallSession.open(c, fx["firm"], SOLO["phone"], clock)
            t = Tools(c, s, clock)
            barrier.wait()
            results.append(t.verify_caller(last4="0001"))

    threads = [threading.Thread(target=attempt) for _ in range(n)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert len(results) == n and all(r == VERIFY_FAILED for r in results)
    conn, _ = db
    reasons = [r[0] for r in conn.execute(
        "SELECT result_summary FROM audit_events WHERE event_type = 'verify_failed' ORDER BY id").fetchall()]
    checked = [r for r in reasons[4:] if r != "failed:locked"]
    assert len(checked) == 1, reasons


@pytest.mark.parametrize("text", [
    "ssn ends 4, 3, 2, 1", "last four 4.3.2.1", "it's four three two one", "born May 17th",
    "born the 17th of May", "born on may 17", "dob 5/17/80", "nineteen eighty", "oh oh four two",
])
def test_scrub_removes_spoken_numbers_and_dates(text):
    """F3: digits with separators, number words and month dates are redacted."""
    from verity.tools import scrub_text

    out = scrub_text(text)
    assert "[redacted]" in out
    for frag in ("4321", "4, 3", "4.3", "four three", "17", "nineteen", "oh oh"):
        assert frag not in out.lower()


def test_scrub_keeps_ordinary_text():
    from verity.tools import scrub_text

    assert scrub_text("Do you do payroll?") == "Do you do payroll?"
    assert scrub_text("one question about my return") == "one question about my return"


def test_callbacks_per_call_are_capped(new_call, db):
    """F6: one call cannot flood the staff callback queue."""
    conn, _ = db
    _, t = new_call(UNKNOWN_PHONE)
    replies = [t.request_callback(f"r{i}") for i in range(5)]
    assert len({b(r) for r in replies}) == 1
    assert conn.execute("SELECT count(*) FROM callbacks").fetchone()[0] == 2


def test_agent_db_role_cannot_change_client_data_or_audit(db, new_call):
    """F7: tools run as the restricted verity_agent role (see conftest)."""
    import psycopg

    conn, _ = db
    assert conn.execute("SELECT current_user").fetchone()[0] == "verity_agent"
    _, t = new_call(SOLO["phone"])
    t.verify_caller(last4=SOLO["last4"])
    for stmt in ("UPDATE clients SET full_name = 'x'",
                 "DELETE FROM engagements",
                 "INSERT INTO faq_entries (firm_id, question, approved_answer) VALUES (1, 'q', 'a')",
                 "UPDATE audit_events SET blocked = true",
                 "DELETE FROM audit_events",
                 "UPDATE call_logs SET caller_number = '+10000000000'",
                 "DELETE FROM callbacks",
                 "TRUNCATE audit_events"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(stmt)

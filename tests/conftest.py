"""Test fixtures. Tests run against a separate database (default `verity_test`),
recreated from db/schema.sql once per test run, with small hand-made fixture
data reloaded before every test. They never depend on the random seed data.
"""

from __future__ import annotations

import fcntl
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb

from scripts.db_reset import apply_schema
from verity.db import connect, connect_agent, conninfo, load_dotenv

TEST_PEPPER = "t" * 64
# Unit tests never touch the real usage counter or a real provider.
os.environ["USAGE_DISABLED"] = "1"
os.environ["VOICE_STT"] = "local"
TZ = ZoneInfo("America/New_York")
# Tuesday 10 March 2026, 2 pm Eastern: inside office hours.
REF = datetime(2026, 3, 10, 14, 0, tzinfo=TZ)


class Clock:
    """Frozen, movable clock passed to sessions and tools as now_fn."""

    def __init__(self, t: datetime = REF):
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kw) -> None:
        self.t = self.t + timedelta(**kw)


# Fixture people. Phones use the fictional 555-01xx block.
SOLO = dict(name="Avery Solo", phone="+12025550101", dob=date(1980, 5, 17), last4="4321",
            email="avery.solo@example.com")
SPOUSE_A = dict(name="Jordan Pair", phone="+12025550102", dob=date(1975, 1, 2), last4="1111",
                email="jordan.pair@example.com")
# Same phone AND same last 4 as SPOUSE_A, so a last-4-only answer is ambiguous.
SPOUSE_B = dict(name="Casey Pair", phone="+12025550102", dob=date(1977, 3, 4), last4="1111",
                email="casey.pair@example.com")
UNKNOWN_PHONE = "+12025550199"
FIRM_PHONE = "+12025550100"

# India (v2): a second fixture firm for the `verity` character. +91 00000 numbers
# can never reach a real person. PAN digits = the 4-digit block inside a PAN.
IN_TZ = ZoneInfo("Asia/Kolkata")
IN_REF = datetime(2026, 7, 10, 14, 0, tzinfo=IN_TZ)
IN_CLIENT = dict(name="Aarav Shah", phone="+910000011111", dob=date(1988, 8, 3), last4="5678",
                 email="aarav.shah@example.com")
IN_OTHER = dict(name="Meenal Joshi", phone="+910000022222", dob=date(1990, 1, 20), last4="9012",
                email="meenal.joshi@example.com")
IN_FIRM_PHONE = "+910000010000"


def _test_dbname() -> str:
    load_dotenv()
    return os.environ.get("POSTGRES_TEST_DB", "verity_test")


@pytest.fixture(scope="session")
def test_db() -> str:
    os.environ["SSN_PEPPER"] = TEST_PEPPER
    name = _test_dbname()
    if name == os.environ.get("POSTGRES_DB"):
        pytest.exit("POSTGRES_TEST_DB must differ from POSTGRES_DB", 2)
    with connect(autocommit=True) as admin:
        exists = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
        if not exists:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    # Roles belong to the whole Postgres server, so parallel test runs set theirs up one after the other.
    with open(Path(tempfile.gettempdir()) / "verity-test-schema.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with connect(name) as conn:
            apply_schema(conn)
    return name


def _load_fixtures(conn: psycopg.Connection) -> dict:
    from verity.security import hash_last4

    conn.execute(
        "TRUNCATE webhook_inbox, audit_events, call_logs, callbacks, deadlines, faq_entries, document_requests,"
        " engagements, clients, staff, firms RESTART IDENTITY CASCADE"
    )
    hours = {d: ["09:00", "17:00"] for d in ("mon", "tue", "wed", "thu", "fri")} | {"sat": None, "sun": None}
    firm = conn.execute(
        "INSERT INTO firms (name, phone, address, services, office_hours, timezone)"
        " VALUES ('Test Firm CPA', %s, '1 Test Road, Testville, NY 10001',"
        " ARRAY['Individual tax returns','Payroll'], %s, 'America/New_York') RETURNING id",
        (FIRM_PHONE, Jsonb(hours)),
    ).fetchone()[0]
    alice = conn.execute(
        "INSERT INTO staff (firm_id, name, role, transfer_number) VALUES (%s, 'Alice Morgan', 'CPA',"
        " '+12025550150') RETURNING id", (firm,)).fetchone()[0]
    bob = conn.execute(
        "INSERT INTO staff (firm_id, name, role, transfer_number) VALUES (%s, 'Bob Chen', 'Associate',"
        " '+12025550151') RETURNING id", (firm,)).fetchone()[0]

    ids = {}
    for key, p in (("solo", SOLO), ("a", SPOUSE_A), ("b", SPOUSE_B)):
        ids[key] = conn.execute(
            "INSERT INTO clients (firm_id, full_name, phone_on_file, email, dob, ssn_last4_hash, client_type)"
            " VALUES (%s, %s, %s, %s, %s, %s, 'individual') RETURNING id",
            (firm, p["name"], p["phone"], p["email"], p["dob"], hash_last4(p["last4"])),
        ).fetchone()[0]

    def eng(client, year, status, staff, updated):
        return conn.execute(
            "INSERT INTO engagements (client_id, tax_year, service_type, status, assigned_staff_id,"
            " status_updated_at) VALUES (%s, %s, 'Individual return (Form 1040)', %s, %s, %s) RETURNING id",
            (client, year, status, staff, updated),
        ).fetchone()[0]

    def doc(e, name, status):
        conn.execute("INSERT INTO document_requests (engagement_id, document_name, status, requested_at)"
                     " VALUES (%s, %s, %s, %s)", (e, name, status, REF - timedelta(days=20)))

    e_solo_25 = eng(ids["solo"], 2025, "awaiting_documents", alice, REF - timedelta(days=2))
    eng(ids["solo"], 2024, "filed", alice, REF - timedelta(days=30))  # stale
    doc(e_solo_25, "W-2", "requested")
    doc(e_solo_25, "1099-INT", "received")

    e_a = eng(ids["a"], 2025, "in_progress", alice, REF - timedelta(days=1))
    doc(e_a, "1098 mortgage interest", "requested")
    e_b = eng(ids["b"], 2025, "awaiting_documents", bob, REF - timedelta(days=3))
    doc(e_b, "1099-B", "requested")
    doc(e_b, "K-1 schedule", "waived")

    conn.execute("INSERT INTO faq_entries (firm_id, question, approved_answer) VALUES"
                 " (%s, 'Do you do payroll?', 'Yes, we offer payroll for small businesses.'),"
                 " (%s, 'What are your office hours?', 'Monday to Friday, 9 to 5 Eastern.')", (firm, firm))
    conn.execute("INSERT INTO deadlines (firm_id, name, due_date, applies_to_client_type) VALUES"
                 " (%s, 'Old deadline', '2026-01-15', 'estimated_payer'),"
                 " (%s, 'Form 1040 due', '2026-04-15', NULL),"
                 " (%s, 'Q2 estimate due', '2026-06-15', 'estimated_payer')", (firm, firm, firm))
    india = _load_india(conn)
    return {"firm": firm, "clients": ids, "staff": {"alice": alice, "bob": bob}, "india": india}


def _load_india(conn: psycopg.Connection) -> dict:
    from verity.security import hash_last4
    hours = {d: ["09:30", "18:30"] for d in ("mon", "tue", "wed", "thu", "fri")} | {"sat": ["10:00", "14:00"], "sun": None}
    firm = conn.execute(
        "INSERT INTO firms (name, phone, address, services, office_hours, timezone)"
        " VALUES ('Test CA Firm', %s, '1 Test Marg, Pune 411001', ARRAY['ITR filing','GST returns'], %s,"
        " 'Asia/Kolkata') RETURNING id", (IN_FIRM_PHONE, Jsonb(hours))).fetchone()[0]
    staff = conn.execute("INSERT INTO staff (firm_id, name, role, transfer_number) VALUES (%s, 'Ishita Rao', 'CA',"
                         " '+910000020001') RETURNING id", (firm,)).fetchone()[0]
    ids = {}
    for key, p in (("aarav", IN_CLIENT), ("meenal", IN_OTHER)):
        ids[key] = conn.execute(
            "INSERT INTO clients (firm_id, full_name, phone_on_file, email, dob, ssn_last4_hash, client_type)"
            " VALUES (%s, %s, %s, %s, %s, %s, 'individual') RETURNING id",
            (firm, p["name"], p["phone"], p["email"], p["dob"], hash_last4(p["last4"]))).fetchone()[0]
    e = conn.execute("INSERT INTO engagements (client_id, tax_year, service_type, status, assigned_staff_id,"
                     " status_updated_at) VALUES (%s, 2026, 'ITR-1 (Sahaj)', 'awaiting_documents', %s, %s)"
                     " RETURNING id", (ids["aarav"], staff, IN_REF - timedelta(days=2))).fetchone()[0]
    conn.execute("INSERT INTO document_requests (engagement_id, document_name, status, requested_at)"
                 " VALUES (%s, 'Form 16 from your employer', 'requested', %s)", (e, IN_REF - timedelta(days=9)))
    conn.execute("INSERT INTO faq_entries (firm_id, question, approved_answer) VALUES"
                 " (%s, 'Do you do GST returns?', 'Yes, we file monthly and quarterly GST returns.')", (firm,))
    conn.execute("INSERT INTO deadlines (firm_id, name, due_date, applies_to_client_type) VALUES"
                 " (%s, 'ITR filing for individuals (AY 2026-27)', '2026-07-31', NULL),"
                 " (%s, 'Advance tax, second instalment', '2026-09-15', 'estimated_payer')", (firm, firm))
    return {"firm": firm, "clients": ids, "staff": staff}


@pytest.fixture
def db(test_db):
    """Fixtures are loaded as the admin user; the test then gets a connection
    restricted to the verity_agent role, like the real agent runtime."""
    with psycopg.connect(conninfo(test_db), autocommit=True) as admin:
        fx = _load_fixtures(admin)
    with connect_agent(test_db, autocommit=True) as conn:
        yield conn, fx


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def new_call(db, clock):
    """Factory: new_call(phone) -> (session, tools)."""
    from verity.session import CallSession
    from verity.tools import Tools

    conn, fx = db

    def make(phone: str):
        s = CallSession.open(conn, fx["firm"], phone, clock)
        return s, Tools(conn, s, clock)

    return make


@pytest.fixture
def make_agent(db, clock):
    """A CPA Agent on the fixture firm with a scripted FakeProvider (already opened)."""
    from verity.agent import Agent
    from verity.llm import FakeProvider
    conn, fx = db

    def make(script, phone=UNKNOWN_PHONE, classifier=True, character=None, india=False):
        from verity import characters
        fake = FakeProvider(script)
        if india:
            clock.t = IN_REF
            character = character or characters.get("verity")
        firm = fx["india"]["firm"] if india else fx["firm"]
        a = Agent(conn, firm, phone, fake, clock, classifier=classifier, character=character)
        a.open()
        return a, fake

    return make


# ---------------------------------------------------------------- v2 businesses
@pytest.fixture
def domains_db(db, test_db):
    """The four v2 businesses (seed_domains, fixed clock), loaded after the CPA fixtures.
    Yields an admin connection for assertions on what was written."""
    from verity import seed_domains
    with psycopg.connect(conninfo(test_db), autocommit=True) as admin:
        with admin.transaction():
            out = seed_domains.seed_into(admin, seed_domains.REFERENCE_NOW)
        admin.info  # keep the connection open for the test
        _DOMAINS_SEED.clear()
        _DOMAINS_SEED.update(out)
        yield admin


_DOMAINS_SEED: dict = {}


@pytest.fixture
def demo(domains_db) -> dict:
    """Demo callers of the seeded businesses, by business slug."""
    return _DOMAINS_SEED["callers"]


@pytest.fixture
def domain_agent(db, test_db, clock):
    """Factory: domain_agent(character_id, script, phone=...) -> (DomainAgent, FakeProvider)."""
    from verity import characters, seed_domains
    from verity.db import connect_actions
    from verity.engine import agent_class
    from verity.llm import FakeProvider
    conn, _ = db
    clock.t = seed_domains.REFERENCE_NOW
    opened = []
    act = connect_actions(test_db, autocommit=True)

    def make(character_id, script, phone="+910000999999"):
        fake = FakeProvider(script)
        ch = characters.get(character_id)
        a = agent_class(ch)(conn, ch, phone, fake, clock, actions_conn=act)
        a.open()
        opened.append(a)
        return a, fake

    yield make
    act.close()


@pytest.fixture(autouse=True)
def _own_usage_file(tmp_path, monkeypatch):
    """Never read or write the real daily counters: a used-up quota must not change a test."""
    monkeypatch.setenv("USAGE_FILE", str(tmp_path / "usage.json"))

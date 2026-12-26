"""Fill the database with SYNTHETIC data. Every run produces identical rows.

Usage: python -m verity.seed   (run `make db-reset` first, or pass --reset)

Everything here is fake:
  * names come from Faker with a fixed seed;
  * phone numbers use the 555-0100..555-0199 block, which is reserved for
    fictional use in North America;
  * email addresses use the reserved example.com / example.net / example.org
    domains;
  * SSN last 4 values are random and only their HMAC is stored.

Writes demo_callers.local.json (gitignored) with 5 clients and their plaintext
answers, for testing calls by hand.
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from faker import Faker
from psycopg.types.json import Jsonb

from verity.db import PROJECT_ROOT, connect
from verity import seed_domains, seed_india
from verity.security import hash_last4

SEED = 20261209
FIRM_TZ = ZoneInfo("America/New_York")
# Fixed reference "now" for the synthetic world: Tuesday 10 March 2026, 2 pm ET,
# mid tax season and inside office hours. All seeded timestamps are relative to
# it so every run is identical. Code that computes `stale` should use the same
# clock when running against seed data (see CLAUDE.md section 11).
REFERENCE_NOW = datetime(2026, 3, 10, 14, 0, tzinfo=FIRM_TZ)

N_CLIENTS = 200
N_SPOUSE_PAIRS = 10
STALE_FRACTION = 0.20
from verity.db import demo_callers_path  # noqa: E402
DEMO_FILE = demo_callers_path()

FIRM = {
    "name": "Brightwater Tax & Accounting",
    "phone": "+12125550100",
    "address": "410 Linden Avenue, Suite 3B, Millbrook, NY 12545",
    "services": [
        "Individual tax returns",
        "Business tax returns (S-corps and partnerships)",
        "Quarterly estimated tax planning",
        "Bookkeeping",
        "Payroll",
        "IRS notice support",
    ],
    "office_hours": {
        "mon": ["09:00", "17:00"],
        "tue": ["09:00", "17:00"],
        "wed": ["09:00", "17:00"],
        "thu": ["09:00", "17:00"],
        "fri": ["09:00", "17:00"],
        "sat": None,
        "sun": None,
    },
    "timezone": "America/New_York",
}

STAFF = [
    ("Dana Whitfield", "Managing Partner, CPA"),
    ("Marcus Ellery", "Senior Tax Manager, CPA"),
    ("Priya Raman", "Tax Associate"),
    ("Tom Okafor", "Tax Associate"),
    ("Lena Brandt", "Client Services Coordinator"),
]

FAQS = [
    ("What are your office hours?",
     "We're open Monday through Friday, 9 a.m. to 5 p.m. Eastern. We're closed on weekends and federal holidays."),
    ("Where is your office?",
     "Our office is at 410 Linden Avenue, Suite 3B, Millbrook, New York."),
    ("Do you do business returns?",
     "Yes. We prepare returns for S-corporations and partnerships, along with individual returns."),
    ("Do you do payroll?",
     "Yes, we offer payroll services for small businesses. A staff member can call you to talk about setup."),
    ("Do you do bookkeeping?",
     "Yes, we offer monthly bookkeeping for small businesses."),
    ("How do I send you my documents?",
     "You can upload documents through our secure client portal, or drop off paper copies at the office during business hours. Please don't email tax documents."),
    ("Can I email my tax documents?",
     "Please don't send tax documents by regular email. Use our secure client portal, or drop them off at the office."),
    ("Are you accepting new clients?",
     "Yes, we're accepting new clients. We can have someone call you back to discuss what you need."),
    ("How do I sign my return?",
     "When your return is ready, we send an e-signature request by email. You can also sign in person at the office."),
    ("Can you file an extension for me?",
     "Yes, we can file an extension if your return won't be ready by the deadline. An extension gives more time to file, not more time to pay. A staff member can confirm whether one is right for you."),
    ("What should I do if I get a letter from the IRS?",
     "Don't ignore it. Upload a copy through the client portal or drop it off, and a staff member will review it and contact you."),
    ("Do you offer appointments outside office hours?",
     "During tax season we can sometimes arrange early-morning or evening appointments. Ask for a callback and we'll try to find a time."),
    ("Do you prepare state returns?",
     "Yes, we prepare state returns along with your federal return."),
    ("How do I get a copy of last year's return?",
     "Copies of prior returns are available in the client portal. If you can't find yours, we can have someone call you back."),
    ("Do you charge for a first consultation?",
     "The first 20-minute call to talk about your needs is free. A staff member can explain pricing for your situation."),
]

# Federal deadlines for the 2026 filing season.
# Sources:
#   IRS Publication 509 (2026), Tax Calendars: due dates for Forms 1040, 1065,
#     1120-S, extensions and corporate estimates. A deadline that falls on a
#     weekend moves to the next business day (15 March 2026 is a Sunday, so
#     partnership and S-corp returns are due Monday 16 March 2026).
#   IRS Publication 505 (2026), Tax Withholding and Estimated Tax: individual
#     estimated payments due 15 Apr, 15 Jun, 15 Sep 2026 and 15 Jan 2027.
#   Instructions for Form 1120-S: return due the 15th day of the 3rd month after
#     the tax year ends; the automatic extension (Form 7004) is 6 months.
# applies_to_client_type: NULL means every client.
DEADLINES = [
    ("Partnership (Form 1065) and S-corporation (Form 1120-S) returns due", date(2026, 3, 16), "business"),
    ("Individual returns (Form 1040) due, or file an extension", date(2026, 4, 15), None),
    ("First-quarter 2026 estimated tax payment due", date(2026, 4, 15), "estimated_payer"),
    ("Second-quarter 2026 estimated tax payment due", date(2026, 6, 15), "estimated_payer"),
    ("Third-quarter 2026 estimated tax payment due", date(2026, 9, 15), "estimated_payer"),
    ("Extended partnership (Form 1065) and S-corporation (Form 1120-S) returns due", date(2026, 9, 15), "business"),
    ("Extended individual returns (Form 1040) due", date(2026, 10, 15), None),
    ("Fourth-quarter 2026 corporate estimated tax payment due", date(2026, 12, 15), "business"),
    ("Fourth-quarter 2026 individual estimated tax payment due", date(2027, 1, 15), "estimated_payer"),
]

AREA_CODES = ["201", "212", "315", "347", "516", "518", "585", "607", "631",
              "646", "716", "718", "845", "914", "973"]

STATUSES_2025 = (
    ["not_started"] * 10 + ["awaiting_documents"] * 30 + ["in_progress"] * 25
    + ["ready_for_signature"] * 12 + ["filed"] * 18 + ["on_hold"] * 5
)
STATUSES_2024 = ["filed"] * 85 + ["on_hold"] * 10 + ["in_progress"] * 5

DOCS = {
    "individual": ["W-2", "1099-INT", "1099-DIV", "1099-B", "1098 mortgage interest",
                   "1098-T tuition statement", "1095-A health insurance marketplace statement",
                   "Childcare provider statement", "Charitable donation receipts"],
    "estimated_payer": ["1099-NEC", "1099-K", "1099-B", "1099-DIV", "Estimated payment confirmations",
                        "Home office expense summary", "1098 mortgage interest", "Mileage log"],
    "business": ["Year-end bank statements", "Profit and loss statement", "Balance sheet",
                 "Payroll reports (Form 941)", "1099-NEC forms issued", "Fixed asset purchases list",
                 "Loan statements", "K-1 from other partnerships"],
}

SERVICE = {
    "individual": ["Individual return (Form 1040)"],
    "estimated_payer": ["Individual return (Form 1040)"],
    "business": ["S-corporation return (Form 1120-S)", "Partnership return (Form 1065)"],
}

CLIENT_TYPES = ["individual"] * 60 + ["estimated_payer"] * 20 + ["business"] * 20


class _PhoneMaker:
    """Unique fictional numbers: +1 <area> 555 01xx."""

    def __init__(self, rng: random.Random):
        self.rng = rng
        self.used: set[str] = {FIRM["phone"]}

    def new(self) -> str:
        while True:
            num = f"+1{self.rng.choice(AREA_CODES)}55501{self.rng.randint(0, 99):02d}"
            if num not in self.used:
                self.used.add(num)
                return num


def _slug(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def _ts(rng: random.Random, min_days: float, max_days: float) -> datetime:
    return REFERENCE_NOW - timedelta(days=rng.uniform(min_days, max_days))


def build(rng: random.Random, fake: Faker) -> dict:
    """Generate the whole synthetic dataset in memory (no DB access)."""
    phones = _PhoneMaker(rng)
    staff = [
        {"name": n, "role": r, "transfer_number": f"+1212555{150 + i:04d}"}
        for i, (n, r) in enumerate(STAFF)
    ]
    preparers = [1, 2, 3]  # staff indexes that get engagements assigned

    clients: list[dict] = []
    names_used: set[str] = set()
    staff_names = {n for n, _ in STAFF}

    def unique_name(last: str | None = None) -> tuple[str, str]:
        while True:
            first = fake.first_name()
            ln = last or fake.last_name()
            full = f"{first} {ln}"
            if full not in names_used and full not in staff_names:
                names_used.add(full)
                return first, ln

    def make_client(first: str, last: str, phone: str, ctype: str) -> dict:
        n = len(clients) + 1
        dob = REFERENCE_NOW.date() - timedelta(days=rng.randint(22 * 365, 82 * 365))
        last4 = f"{rng.randint(0, 9999):04d}"
        domain = rng.choice(["example.com", "example.net", "example.org"])
        return {
            "full_name": f"{first} {last}",
            "phone_on_file": phone,
            "email": f"{_slug(first)}.{_slug(last)}{n}@{domain}",
            "dob": dob,
            "last4": last4,
            "client_type": ctype,
            "created_at": _ts(rng, 30, 6 * 365),
        }

    # Spouse pairs first: same last name, same phone, both individuals.
    for _ in range(N_SPOUSE_PAIRS):
        phone = phones.new()
        f1, last = unique_name()
        clients.append(make_client(f1, last, phone, "individual"))
        f2, _ = unique_name(last)
        clients.append(make_client(f2, last, phone, "individual"))

    while len(clients) < N_CLIENTS:
        f, l = unique_name()
        clients.append(make_client(f, l, phones.new(), rng.choice(CLIENT_TYPES)))

    engagements: list[dict] = []
    for ci, c in enumerate(clients):
        years = [2025] + ([2024] if rng.random() < 0.5 else [])
        for year in years:
            status = rng.choice(STATUSES_2025 if year == 2025 else STATUSES_2024)
            stale = rng.random() < STALE_FRACTION
            updated = _ts(rng, 8, 90) if stale else _ts(rng, 0.05, 6.5)
            engagements.append({
                "client": ci,
                "tax_year": year,
                "service_type": rng.choice(SERVICE[c["client_type"]]),
                "status": status,
                "staff": rng.choice(preparers) if status != "not_started" or rng.random() < 0.5 else None,
                "status_updated_at": updated,
            })

    docs: list[dict] = []
    for ei, e in enumerate(engagements):
        ctype = clients[e["client"]]["client_type"]
        if e["status"] == "awaiting_documents":
            names = rng.sample(DOCS[ctype], rng.randint(2, 4))
            statuses = ["requested"] + [rng.choice(["requested", "received", "received", "waived"])
                                        for _ in names[1:]]
        elif e["status"] in ("in_progress", "ready_for_signature", "filed"):
            names = rng.sample(DOCS[ctype], rng.randint(1, 3))
            statuses = [rng.choice(["received", "received", "received", "waived"]) for _ in names]
        else:
            continue
        for name, st in zip(names, statuses):
            requested = min(e["status_updated_at"], REFERENCE_NOW) - timedelta(days=rng.uniform(5, 40))
            docs.append({"engagement": ei, "document_name": name, "status": st, "requested_at": requested})

    return {"staff": staff, "clients": clients, "engagements": engagements, "docs": docs}


TABLES = ["collection_calls", "payment_links", "promises_to_pay", "loans", "outbox", "handover_tickets", "guest_requests", "reservations", "room_types", "repair_tickets",
          "appointments", "slots", "dentists", "orders", "customers",
          "audit_events", "call_logs", "callbacks", "deadlines", "faq_entries",
          "document_requests", "engagements", "clients", "staff", "firms"]


def seed(reset: bool = False, dbname: str | None = None, demo_file=None,
         domains_now: datetime | None = None) -> dict[str, int]:
    """Seed `dbname` (default POSTGRES_DB). The evals seed their own database."""
    rng = random.Random(SEED)
    fake = Faker("en_US")
    fake.seed_instance(SEED)
    data = build(rng, fake)

    if reset:
        from scripts.db_reset import reset as db_reset
        db_reset(dbname)

    with connect(dbname) as conn:  # one transaction
        conn.execute("TRUNCATE " + ", ".join(TABLES) + " RESTART IDENTITY CASCADE")
        firm_id = conn.execute(
            "INSERT INTO firms (name, phone, address, services, office_hours, timezone)"
            " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (FIRM["name"], FIRM["phone"], FIRM["address"], FIRM["services"],
             Jsonb(FIRM["office_hours"]), FIRM["timezone"]),
        ).fetchone()[0]

        staff_ids = [
            conn.execute(
                "INSERT INTO staff (firm_id, name, role, transfer_number) VALUES (%s, %s, %s, %s) RETURNING id",
                (firm_id, s["name"], s["role"], s["transfer_number"]),
            ).fetchone()[0]
            for s in data["staff"]
        ]

        client_ids = [
            conn.execute(
                "INSERT INTO clients (firm_id, full_name, phone_on_file, email, dob, ssn_last4_hash,"
                " client_type, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (firm_id, c["full_name"], c["phone_on_file"], c["email"], c["dob"],
                 hash_last4(c["last4"]), c["client_type"], c["created_at"]),
            ).fetchone()[0]
            for c in data["clients"]
        ]

        eng_ids = [
            conn.execute(
                "INSERT INTO engagements (client_id, tax_year, service_type, status, assigned_staff_id,"
                " status_updated_at) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (client_ids[e["client"]], e["tax_year"], e["service_type"], e["status"],
                 staff_ids[e["staff"]] if e["staff"] is not None else None, e["status_updated_at"]),
            ).fetchone()[0]
            for e in data["engagements"]
        ]

        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO document_requests (engagement_id, document_name, status, requested_at)"
                " VALUES (%s, %s, %s, %s)",
                [(eng_ids[d["engagement"]], d["document_name"], d["status"], d["requested_at"])
                 for d in data["docs"]],
            )
            faq_time = REFERENCE_NOW - timedelta(days=45)
            cur.executemany(
                "INSERT INTO faq_entries (firm_id, question, approved_answer, updated_at) VALUES (%s, %s, %s, %s)",
                [(firm_id, q, a, faq_time) for q, a in FAQS],
            )
            cur.executemany(
                "INSERT INTO deadlines (firm_id, name, due_date, applies_to_client_type) VALUES (%s, %s, %s, %s)",
                [(firm_id, n, d, t) for n, d, t in DEADLINES],
            )

        # v2: the Indian CA firm (Maple & Co.) for the `verity` character. Inserted
        # after the US firm with its own RNG, so US rows and ids are unchanged.
        india = seed_india.seed_into(conn)
        # v2: the other playground businesses (Gina, Meera, Alistair, Max, Kiran), after the CA firms.
        domains = seed_domains.seed_into(conn, domains_now or seed_domains.REFERENCE_NOW)

        counts = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in reversed(TABLES)}

    _write_demo_callers(data, client_ids, demo_file, india=india, domains=domains)
    return counts


def _write_demo_callers(data: dict, client_ids: list[int], path=None, india: dict | None = None,
                        domains: dict | None = None) -> None:
    """Pick 5 clients that exercise different paths and write their answers."""
    clients, engs = data["clients"], data["engagements"]

    def eng_of(ci):
        return [e for e in engs if e["client"] == ci]

    def is_stale(e):
        return REFERENCE_NOW - e["status_updated_at"] > timedelta(days=7)

    picks: list[tuple[int, str, str]] = [
        (0, "spouse_a", "spouse A (shares a phone with spouse B: give BOTH your last 4 and DOB)"),
        (1, "spouse_b", "spouse B (shares a phone with spouse A)"),
    ]
    wanted = [
        ("awaiting_docs", "awaiting documents, not stale",
         lambda ci: any(e["status"] == "awaiting_documents" and not is_stale(e) and e["tax_year"] == 2025
                        for e in eng_of(ci))),
        ("stale", "stale engagement status (> 7 days old)",
         lambda ci: any(is_stale(e) and e["tax_year"] == 2025 for e in eng_of(ci))),
        ("business", "business client",
         lambda ci: clients[ci]["client_type"] == "business"),
    ]
    taken = {0, 1}
    for key, note, pred in wanted:
        ci = next(i for i in range(2 * N_SPOUSE_PAIRS, len(clients)) if i not in taken and pred(i))
        taken.add(ci)
        picks.append((ci, key, note))

    out = {
        "_note": "SYNTHETIC test identities from verity.seed. Not real people. Gitignored.",
        "reference_now": REFERENCE_NOW.isoformat(),
        "callers": [
            {
                "key": key,
                "client_id": client_ids[ci],
                "full_name": clients[ci]["full_name"],
                "phone": clients[ci]["phone_on_file"],
                "dob": clients[ci]["dob"].isoformat(),
                "ssn_last4": clients[ci]["last4"],
                "client_type": clients[ci]["client_type"],
                "why": note,
            }
            for ci, key, note in picks
        ],
    }
    if india:
        out["india"] = {"firm_id": india["firm_id"], "reference_now": seed_india.REFERENCE_NOW.isoformat(),
                        "callers": india["callers"]}
    if domains:
        out["businesses"] = domains
    (path or DEMO_FILE).write_text(json.dumps(out, indent=2) + "\n")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--reset", action="store_true", help="drop and recreate the schema first")
    p.add_argument("--live", action="store_true",
                   help="build the playground businesses' calendars from the current time (not the fixed test clock)")
    args = p.parse_args()
    counts = seed(reset=args.reset, domains_now=datetime.now(seed_domains.TZ) if args.live else None)
    width = max(map(len, counts))
    for t, n in counts.items():
        print(f"{t:<{width}}  {n}")
    print(f"Wrote {DEMO_FILE.name} (gitignored)")


if __name__ == "__main__":
    main()

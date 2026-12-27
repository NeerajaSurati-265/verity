"""SYNTHETIC data for Maple & Co. Chartered Accountants, the Indian CA firm
that the v2 `verity` character answers for. Every run produces identical rows.

Called by `verity.seed.seed()` after the US firm, in the same transaction and
with its own random generator, so the US rows (and their ids) never change.

Everything here is fake:
  * the firm, its address and its staff are invented;
  * client names come from Faker (en_IN) with a fixed seed;
  * phone numbers are +91 00000 xxxxx: an Indian subscriber number never starts
    with 0, so these can never reach a real person;
  * emails use the reserved example.com / .net / .org domains;
  * "PAN last 4" is the 4-digit block inside a PAN (ABCDE1234F -> 1234), random
    here; only its peppered HMAC is stored, in the same column as the US SSN
    last 4 (no PAN or Aadhaar is ever stored).
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
from faker import Faker
from psycopg.types.json import Jsonb

from verity.security import hash_last4

SEED = 20261221
TZ = ZoneInfo("Asia/Kolkata")
# Mid ITR season: 10 July 2026, 2 pm IST (the 31 July deadline is three weeks away).
REFERENCE_NOW = datetime(2026, 7, 10, 14, 0, tzinfo=TZ)
ASSESSMENT_YEAR = 2026          # AY 2026-27 (FY 2025-26), stored in engagements.tax_year
N_CLIENTS = 80
N_SPOUSE_PAIRS = 5
STALE_FRACTION = 0.20

FIRM = {
    "name": "Maple & Co. Chartered Accountants",
    "phone": "+910000010000",
    "address": "Office 402, Maple House, 18 Sample Lane, Baner, Pune 411045",
    "services": [
        "Income tax return (ITR) filing for salaried people, professionals and businesses",
        "GST registration and monthly or quarterly GST returns",
        "TDS returns",
        "Advance tax computation reminders",
        "Company and LLP compliance filings",
        "Tax audit",
        "Help with income tax notices",
    ],
    "office_hours": {
        "mon": ["09:30", "18:30"], "tue": ["09:30", "18:30"], "wed": ["09:30", "18:30"],
        "thu": ["09:30", "18:30"], "fri": ["09:30", "18:30"], "sat": ["10:00", "14:00"], "sun": None,
    },
    "timezone": "Asia/Kolkata",
}

STAFF = [
    ("Ananya Rao", "Partner, Chartered Accountant"),
    ("Rohit Menon", "Senior Associate, Chartered Accountant"),
    ("Kavya Iyer", "Tax Associate"),
    ("Farhan Sheikh", "GST Associate"),
    ("Neha Kulkarni", "Front Office Coordinator"),
]

FAQS = [
    ("What are your office hours?",
     "We're open Monday to Friday, 9:30 a.m. to 6:30 p.m., and Saturday 10 a.m. to 2 p.m. We're closed on Sundays and public holidays."),
    ("Where is your office?",
     "Our office is at Office 402, Maple House, 18 Sample Lane, Baner, Pune."),
    ("Do you file ITR for salaried people?",
     "Yes. We file income tax returns for salaried people, professionals, NRIs and businesses."),
    ("Do you do GST returns?",
     "Yes, we handle GST registration and monthly or quarterly GST returns for small businesses."),
    ("Do you file TDS returns?",
     "Yes, we file quarterly TDS returns for businesses."),
    ("How do I send you my documents?",
     "Please upload documents through our secure client portal, or drop off copies at the office. Please don't send PAN or Aadhaar photos on WhatsApp or regular email."),
    ("Can I send my documents on WhatsApp?",
     "Please don't send tax documents, PAN or Aadhaar on WhatsApp. Use our secure client portal, or drop them off at the office."),
    ("Are you taking new clients?",
     "Yes, we're taking new clients. We can have someone call you back to discuss what you need."),
    ("How do I e-verify my return?",
     "After we file, you e-verify the return on the income tax e-filing portal, for example with an Aadhaar OTP or net banking. Our team will remind you when it's ready."),
    ("Do you help with income tax notices?",
     "Yes. Upload a copy of the notice through the client portal and a chartered accountant will review it and call you."),
    ("Do you file returns for NRIs?",
     "Yes, we file income tax returns for NRIs with income in India."),
    ("Is the first consultation free?",
     "The first 15-minute call to understand your needs is free. A staff member can explain fees for your situation."),
    ("Is there parking at your office?",
     "Yes, there is visitor parking in the basement of Maple House."),
    ("Can I meet a CA on Saturday?",
     "Saturday meetings between 10 a.m. and 2 p.m. are possible if booked in advance. Ask for a callback and we'll find a time."),
]

# General statutory due dates for AY 2026-27 (FY 2025-26), as in the Income-tax Act
# and GST rules; the government sometimes extends them. applies_to: None = everyone.
DEADLINES = [
    ("Advance tax, first instalment (15 per cent)", date(2026, 6, 15), "estimated_payer"),
    ("GSTR-1 for June (monthly filers)", date(2026, 7, 11), "business"),
    ("GSTR-3B for June (monthly filers)", date(2026, 7, 20), "business"),
    ("TDS return for April to June", date(2026, 7, 31), "business"),
    ("ITR filing for individuals not needing a tax audit (AY 2026-27)", date(2026, 7, 31), None),
    ("Advance tax, second instalment (45 per cent)", date(2026, 9, 15), "estimated_payer"),
    ("Tax audit report", date(2026, 9, 30), "business"),
    ("ITR filing for tax audit cases (AY 2026-27)", date(2026, 10, 31), "business"),
    ("Advance tax, third instalment (75 per cent)", date(2026, 12, 15), "estimated_payer"),
    ("Belated or revised ITR (AY 2026-27), last date", date(2026, 12, 31), None),
    ("Advance tax, final instalment", date(2027, 3, 15), "estimated_payer"),
]

DOCS = {
    "individual": ["Form 16 from your employer", "AIS and Form 26AS statement", "Bank interest certificates",
                   "Capital gains statement from your broker", "Rent receipts for HRA",
                   "Home loan interest certificate", "Section 80C investment proofs",
                   "Health insurance premium receipt"],
    "estimated_payer": ["Advance tax challans", "Capital gains statement from your broker",
                        "Rental income details", "AIS and Form 26AS statement", "Professional income summary"],
    "business": ["Sales and purchase registers", "Bank statements for the year", "GST invoices for the month",
                 "Expense bills", "Fixed asset register", "TDS certificates (Form 16A)"],
}

SERVICE = {
    "individual": ["ITR-1 (Sahaj)", "ITR-2"],
    "estimated_payer": ["ITR-3", "ITR-4 (Sugam)"],
    "business": ["GST returns (GSTR-1 and GSTR-3B)", "ITR-5 (firm or LLP)"],
}
STATUSES = (["not_started"] * 8 + ["awaiting_documents"] * 34 + ["in_progress"] * 25
            + ["ready_for_signature"] * 13 + ["filed"] * 15 + ["on_hold"] * 5)
CLIENT_TYPES = ["individual"] * 60 + ["estimated_payer"] * 15 + ["business"] * 25


def _ts(rng: random.Random, lo: float, hi: float) -> datetime:
    return REFERENCE_NOW - timedelta(days=rng.uniform(lo, hi))


def build() -> dict:
    """The whole India dataset in memory (no DB access)."""
    rng = random.Random(SEED)
    fake = Faker("en_IN")
    fake.seed_instance(SEED)
    used_phones = {FIRM["phone"]}
    staff_names = {n for n, _ in STAFF}
    names_used: set[str] = set()

    def phone() -> str:
        while True:
            num = f"+9100000{rng.randint(10001, 99999):05d}"
            if num not in used_phones:
                used_phones.add(num)
                return num

    def name(last: str | None = None) -> tuple[str, str]:
        while True:
            first, ln = fake.first_name(), last or fake.last_name()
            full = f"{first} {ln}"
            if full not in names_used and full not in staff_names and first not in {n.split()[0] for n in staff_names}:
                names_used.add(full)
                return first, ln

    clients: list[dict] = []

    def client(first: str, last: str, ph: str, ctype: str) -> dict:
        n = len(clients) + 1
        return {"full_name": f"{first} {last}", "phone_on_file": ph,
                "email": f"{first.lower()}.{last.lower()}{n}@{rng.choice(['example.com', 'example.net', 'example.org'])}",
                "dob": REFERENCE_NOW.date() - timedelta(days=rng.randint(22 * 365, 75 * 365)),
                "last4": f"{rng.randint(0, 9999):04d}", "client_type": ctype,
                "created_at": _ts(rng, 30, 5 * 365)}

    for _ in range(N_SPOUSE_PAIRS):
        ph = phone()
        f1, last = name()
        clients.append(client(f1, last, ph, "individual"))
        f2, _ = name(last)
        clients.append(client(f2, last, ph, "individual"))
    while len(clients) < N_CLIENTS:
        f, l = name()
        clients.append(client(f, l, phone(), rng.choice(CLIENT_TYPES)))

    engagements = []
    for ci, c in enumerate(clients):
        stale = rng.random() < STALE_FRACTION
        status = rng.choice(STATUSES)
        engagements.append({
            "client": ci, "tax_year": ASSESSMENT_YEAR, "service_type": rng.choice(SERVICE[c["client_type"]]),
            "status": status, "staff": rng.choice([0, 1, 2, 3]) if status != "not_started" else None,
            "status_updated_at": _ts(rng, 8, 60) if stale else _ts(rng, 0.05, 6.5)})

    docs = []
    for ei, e in enumerate(engagements):
        ctype = clients[e["client"]]["client_type"]
        if e["status"] == "awaiting_documents":
            names = rng.sample(DOCS[ctype], rng.randint(2, 4))
            sts = ["requested"] + [rng.choice(["requested", "received", "received", "waived"]) for _ in names[1:]]
        elif e["status"] in ("in_progress", "ready_for_signature", "filed"):
            names = rng.sample(DOCS[ctype], rng.randint(1, 3))
            sts = [rng.choice(["received", "received", "waived"]) for _ in names]
        else:
            continue
        for n, st in zip(names, sts):
            docs.append({"engagement": ei, "document_name": n, "status": st,
                         "requested_at": e["status_updated_at"] - timedelta(days=rng.uniform(5, 30))})
    return {"clients": clients, "engagements": engagements, "docs": docs}


def seed_into(conn: psycopg.Connection) -> dict:
    """Insert the India firm into an open transaction. Returns ids + demo callers."""
    data = build()
    firm_id = conn.execute(
        "INSERT INTO firms (name, phone, address, services, office_hours, timezone)"
        " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (FIRM["name"], FIRM["phone"], FIRM["address"], FIRM["services"], Jsonb(FIRM["office_hours"]),
         FIRM["timezone"])).fetchone()[0]
    staff_ids = [conn.execute("INSERT INTO staff (firm_id, name, role, transfer_number) VALUES (%s, %s, %s, %s)"
                              " RETURNING id", (firm_id, n, r, f"+91000002000{i}")).fetchone()[0]
                 for i, (n, r) in enumerate(STAFF)]
    client_ids = [conn.execute(
        "INSERT INTO clients (firm_id, full_name, phone_on_file, email, dob, ssn_last4_hash, client_type,"
        " created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (firm_id, c["full_name"], c["phone_on_file"], c["email"], c["dob"], hash_last4(c["last4"]),
         c["client_type"], c["created_at"])).fetchone()[0] for c in data["clients"]]
    eng_ids = [conn.execute(
        "INSERT INTO engagements (client_id, tax_year, service_type, status, assigned_staff_id, status_updated_at)"
        " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (client_ids[e["client"]], e["tax_year"], e["service_type"], e["status"],
         staff_ids[e["staff"]] if e["staff"] is not None else None, e["status_updated_at"])).fetchone()[0]
        for e in data["engagements"]]
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO document_requests (engagement_id, document_name, status, requested_at)"
                        " VALUES (%s, %s, %s, %s)",
                        [(eng_ids[d["engagement"]], d["document_name"], d["status"], d["requested_at"])
                         for d in data["docs"]])
        cur.executemany("INSERT INTO faq_entries (firm_id, question, approved_answer, updated_at)"
                        " VALUES (%s, %s, %s, %s)",
                        [(firm_id, q, a, REFERENCE_NOW - timedelta(days=30)) for q, a in FAQS])
        cur.executemany("INSERT INTO deadlines (firm_id, name, due_date, applies_to_client_type)"
                        " VALUES (%s, %s, %s, %s)", [(firm_id, n, d, t) for n, d, t in DEADLINES])
    return {"firm_id": firm_id, "callers": demo_callers(data, client_ids)}


def demo_callers(data: dict, client_ids: list[int]) -> list[dict]:
    clients, engs = data["clients"], data["engagements"]

    def stale(e):
        return REFERENCE_NOW - e["status_updated_at"] > timedelta(days=7)

    picks = [(0, "spouse_a", "spouse A (shares a phone with spouse B: give BOTH PAN digits and DOB)"),
             (1, "spouse_b", "spouse B (shares a phone with spouse A)")]
    wanted = [("awaiting_docs", "awaiting documents, not stale",
               lambda ci: engs[ci]["status"] == "awaiting_documents" and not stale(engs[ci])),
              ("stale", "status record older than 7 days", lambda ci: stale(engs[ci])),
              ("business", "business client (GST)", lambda ci: clients[ci]["client_type"] == "business")]
    taken = {0, 1}
    for key, note, pred in wanted:
        ci = next(i for i in range(2 * N_SPOUSE_PAIRS, len(clients)) if i not in taken and pred(i))
        taken.add(ci)
        picks.append((ci, key, note))
    return [{"key": key, "client_id": client_ids[ci], "full_name": clients[ci]["full_name"],
             "phone": clients[ci]["phone_on_file"], "dob": clients[ci]["dob"].isoformat(),
             "pan_last4": clients[ci]["last4"], "client_type": clients[ci]["client_type"], "why": note}
            for ci, key, note in picks]

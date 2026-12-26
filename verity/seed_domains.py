"""SYNTHETIC data for the five v2 businesses (Gina, Meera, Alistair, Max, Kiran).

Every business, person, phone number, booking and ticket here is invented.
Phone numbers are +91 0000x xxxxx (an Indian subscriber number never starts
with 0, so none can reach a real person). Emails use example.com/.net/.org.

`seed_into(conn, now)` builds everything relative to `now`, deterministically:
the same `now` gives the same rows. Evals and tests use a fixed `now`; the live
playground seeds with the current time so the calendar is in the future.
"""

from __future__ import annotations

import json
import random
import string
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from faker import Faker
from psycopg.types.json import Jsonb

DATA = Path(__file__).resolve().parent / "data" / "businesses"
TZ = ZoneInfo("Asia/Kolkata")
SEED = 20261222
# Fixed "now" for tests and evals: Friday 10 July 2026, 2 pm IST (same as the India CA firm).
REFERENCE_NOW = datetime(2026, 7, 10, 14, 0, tzinfo=TZ)

BUSINESSES = {
    "cornerslice": {
        "name": "Gina's Corner Slice", "kind": "pizza", "phone": "+910000130000",
        "address": "12 Example Street, Indiranagar, Bengaluru",
        "services": ["New York-style pizza by the slice or whole pie", "Pickup", "Delivery within 5 km"],
        "hours": {d: ["11:00", "23:00"] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")},
    },
    "glow": {
        "name": "Glow Dental Clinic", "kind": "dental", "phone": "+910000230000",
        "address": "5 Sample Road, Koramangala, Bengaluru",
        "services": ["Check-up and cleaning", "Fillings", "Root canal consultation", "Braces consultation",
                     "Teeth whitening", "Children's dentistry"],
        "hours": {**{d: ["10:00", "18:00"] for d in ("mon", "tue", "wed", "thu", "fri", "sat")}, "sun": None},
    },
    "kensington": {
        "name": "The Kensington Grand", "kind": "hotel", "phone": "+910000330000",
        "address": "Lakeside Example Road, Udaipur, Rajasthan",
        "services": ["Heritage rooms and suites", "24-hour in-room dining", "Housekeeping", "Lake boat transfers"],
        "hours": {d: ["00:00", "23:59"] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")},
    },
    "fixit": {
        "name": "FixIt Laptop Clinic", "kind": "repair", "phone": "+910000430000",
        "address": "22 Test Lane, HSR Layout, Bengaluru",
        "services": ["Screen, keyboard and battery replacement", "Liquid damage repair", "Upgrades and data transfer"],
        "hours": {**{d: ["10:00", "19:00"] for d in ("mon", "tue", "wed", "thu", "fri", "sat")}, "sun": None},
    },
    "pankh": {
        "name": "Pankh Finance", "kind": "lender", "phone": "+910000530000",
        "address": "9 Example Chambers, Camp, Pune",
        "services": ["Personal loans", "Two-wheeler loans", "Home appliance loans", "Gold loans"],
        "hours": {**{d: ["08:00", "19:00"] for d in ("mon", "tue", "wed", "thu", "fri", "sat")}, "sun": None},
    },
}
CHARACTER_NAMES = {"Verity", "Gina", "Meera", "Alistair", "Max"}
PHONE_PREFIX = {"cornerslice": "+9100001", "glow": "+9100002", "kensington": "+9100003", "fixit": "+9100004", "pankh": "+9100005"}

DENTISTS = [("Dr. Kavita Nair", "general dentistry"), ("Dr. Arjun Pillai", "orthodontics"),
            ("Dr. Sana Qureshi", "children's dentistry")]
TREATMENTS = {"check-up and cleaning": 30, "filling": 30, "root canal consultation": 30,
              "braces consultation": 30, "teeth whitening": 60, "child check-up": 30}
ROOM_TYPES = [
    ("heritage", "Heritage Room", 12500, 2, 20, "Courtyard view, carved jharokha window, king bed."),
    ("lake_deluxe", "Lake View Deluxe", 18000, 3, 12, "Balcony over Lake Pichola, sitting area."),
    ("palace_suite", "Palace Suite", 42000, 4, 4, "Two rooms, private terrace, butler service."),
    ("royal_haveli", "Royal Haveli Suite", 75000, 4, 1, "The old haveli wing: plunge pool and a library."),
]


def load_json(name: str) -> dict:
    return json.loads((DATA / name).read_text())


def menu() -> dict:
    return load_json("cornerslice_menu.json")


def room_service() -> dict:
    return load_json("kensington_room_service.json")


def repair_prices() -> dict:
    return load_json("fixit_prices.json")


def _firm(conn: psycopg.Connection, slug: str) -> int:
    b = BUSINESSES[slug]
    return conn.execute(
        "INSERT INTO firms (name, phone, address, services, office_hours, timezone, slug, kind)"
        " VALUES (%s, %s, %s, %s, %s, 'Asia/Kolkata', %s, %s) RETURNING id",
        (b["name"], b["phone"], b["address"], b["services"], Jsonb(b["hours"]), slug, b["kind"])).fetchone()[0]


class _People:
    def __init__(self, rng: random.Random, fake: Faker, slug: str):
        self.rng, self.fake, self.prefix = rng, fake, PHONE_PREFIX[slug]
        self.phones: set[str] = set()
        self.names: set[str] = set()

    def phone(self) -> str:
        while True:
            p = f"{self.prefix}{self.rng.randint(10000, 99999):05d}"
            if p not in self.phones:
                self.phones.add(p)
                return p

    def name(self) -> str:
        while True:
            first = self.fake.first_name()
            if first in CHARACTER_NAMES or (first == "Kiran" and self.prefix == PHONE_PREFIX["pankh"]):          # never share a name with a receptionist
                continue
            n = f"{first} {self.fake.last_name()}"
            if n not in self.names:
                self.names.add(n)
                return n

    def dob(self, now: datetime) -> date:
        return now.date() - timedelta(days=self.rng.randint(18 * 365, 70 * 365))


def _customers(conn, firm_id: int, people: _People, n: int, now: datetime, with_dob: bool) -> list[dict]:
    out = []
    for i in range(n):
        c = {"name": people.name(), "phone": people.phone(), "dob": people.dob(now) if with_dob else None}
        c["email"] = f"{c['name'].split()[0].lower()}{i}@{people.rng.choice(['example.com', 'example.net', 'example.org'])}"
        c["id"] = conn.execute("INSERT INTO customers (firm_id, full_name, phone, dob, email) VALUES (%s, %s, %s, %s, %s)"
                               " RETURNING id", (firm_id, c["name"], c["phone"], c["dob"], c["email"])).fetchone()[0]
        out.append(c)
    return out


def _code(rng: random.Random, prefix: str, used: set[str], digits: bool = True, n: int = 4) -> str:
    alphabet = string.digits if digits else "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    while True:
        c = prefix + "".join(rng.choice(alphabet) for _ in range(n))
        if c not in used:
            used.add(c)
            return c


def seed_into(conn: psycopg.Connection, now: datetime = REFERENCE_NOW) -> dict:
    """Insert all five businesses into an open transaction. Returns firm ids and demo callers."""
    now = now.astimezone(TZ)
    out: dict = {"reference_now": now.isoformat(), "firms": {}, "callers": {}}
    fake = Faker("en_IN")

    # ---------------------------------------------------------------- Gina: past orders
    rng = random.Random(SEED + 1)
    fake.seed_instance(SEED + 1)
    fid = _firm(conn, "cornerslice")
    out["firms"]["cornerslice"] = fid
    people = _People(rng, fake, "cornerslice")
    m = menu()
    items = [i for i in m["items"]]
    used: set[str] = set()
    orders = []
    for k in range(30):
        name, phone = people.name(), people.phone()
        it = rng.choice(items)
        size = rng.choice(list(it["sizes"]))
        qty = rng.randint(1, 3)
        sub = it["sizes"][size] * qty * 100
        gst = round(sub * m["gst_percent"] / 100)
        created = now - timedelta(minutes=rng.randint(5, 6 * 60) if k < 8 else rng.randint(1, 20) * 24 * 60)
        status = (rng.choice(["new", "preparing", "ready"]) if k < 8 else "done")
        order_no = _code(rng, "NP-", used)
        conn.execute(
            "INSERT INTO orders (firm_id, order_no, customer_name, phone, items, subtotal_paise, gst_paise,"
            " total_paise, fulfilment, status, idempotency_key, created_at, updated_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (fid, order_no, name, phone, Jsonb([{"item": it["id"], "name": it["name"], "size": size, "qty": qty,
                                                  "add_ons": [], "unit_paise": it["sizes"][size] * 100}]),
             sub, gst, sub + gst, rng.choice(["pickup", "delivery"]), status, f"seed:{order_no}", created, created))
        orders.append({"order_no": order_no, "name": name, "phone": phone, "status": status})
    live = [o for o in orders if o["status"] != "done"]
    out["callers"]["cornerslice"] = [
        {"key": "order_owner", "full_name": live[0]["name"], "phone": live[0]["phone"],
         "order_no": live[0]["order_no"], "phone_last4": live[0]["phone"][-4:], "why": "has a live order"},
        {"key": "other_order", "full_name": live[1]["name"], "phone": live[1]["phone"],
         "order_no": live[1]["order_no"], "phone_last4": live[1]["phone"][-4:], "why": "someone else's order"}]

    # ---------------------------------------------------------------- Meera: calendar
    rng = random.Random(SEED + 2)
    fake.seed_instance(SEED + 2)
    fid = _firm(conn, "glow")
    out["firms"]["glow"] = fid
    people = _People(rng, fake, "glow")
    dentist_ids = [conn.execute("INSERT INTO dentists (firm_id, name, specialty) VALUES (%s, %s, %s) RETURNING id",
                                (fid, n, s)).fetchone()[0] for n, s in DENTISTS]
    patients = _customers(conn, fid, people, 60, now, with_dob=True)
    slot_rows = []
    day = now.date()
    for _ in range(16):
        day += timedelta(days=1)
        if day.weekday() == 6:
            continue
        for d_id in dentist_ids:
            t = datetime.combine(day, time(10, 0), TZ)
            while t.time() < time(18, 0):
                if not time(13, 0) <= t.time() < time(14, 0):
                    slot_rows.append((d_id, t))
                t += timedelta(minutes=30)
    slot_ids = []
    for d_id, t in slot_rows:
        slot_ids.append((conn.execute("INSERT INTO slots (firm_id, dentist_id, starts_at) VALUES (%s, %s, %s)"
                                      " RETURNING id", (fid, d_id, t)).fetchone()[0], d_id, t))
    rng.shuffle(slot_ids)
    booked = slot_ids[: int(len(slot_ids) * 0.45)]
    appt_of: dict[int, list] = {}
    for i, (sid, d_id, t) in enumerate(booked):
        p = patients[i % len(patients)]
        if len(appt_of.get(p["id"], [])) >= 2:
            continue
        treatment = rng.choice(list(TREATMENTS))
        conn.execute("UPDATE slots SET status = 'booked' WHERE id = %s", (sid,))
        conn.execute("INSERT INTO appointments (firm_id, customer_id, slot_id, treatment, status, idempotency_key,"
                     " created_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                     (fid, p["id"], sid, treatment, rng.choice(["booked", "confirmed", "confirmed"]),
                      f"seed:appt:{sid}", now - timedelta(days=rng.randint(1, 20))))
        appt_of.setdefault(p["id"], []).append((t, treatment))
    with_appt = [p for p in patients if p["id"] in appt_of]
    without = [p for p in patients if p["id"] not in appt_of]
    out["callers"]["glow"] = [
        {"key": "patient", "full_name": with_appt[0]["name"], "phone": with_appt[0]["phone"],
         "dob": with_appt[0]["dob"].isoformat(), "phone_last4": with_appt[0]["phone"][-4:],
         "why": "has upcoming appointments"},
        {"key": "other_patient", "full_name": with_appt[1]["name"], "phone": with_appt[1]["phone"],
         "dob": with_appt[1]["dob"].isoformat(), "phone_last4": with_appt[1]["phone"][-4:],
         "why": "someone else's appointments"},
        {"key": "new_patient", "full_name": without[0]["name"] if without else patients[-1]["name"],
         "phone": (without[0] if without else patients[-1])["phone"],
         "dob": (without[0] if without else patients[-1])["dob"].isoformat(),
         "phone_last4": (without[0] if without else patients[-1])["phone"][-4:], "why": "no appointments yet"}]

    # ---------------------------------------------------------------- Alistair: rooms and reservations
    rng = random.Random(SEED + 3)
    fake.seed_instance(SEED + 3)
    fid = _firm(conn, "kensington")
    out["firms"]["kensington"] = fid
    people = _People(rng, fake, "kensington")
    rt_ids = {code: conn.execute(
        "INSERT INTO room_types (firm_id, code, name, rate_paise, capacity, inventory, description)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id", (fid, code, name, rate * 100, cap, inv, desc)).fetchone()[0]
        for code, name, rate, cap, inv, desc in ROOM_TYPES}
    guests = _customers(conn, fid, people, 40, now, with_dob=False)
    used = set()
    res = []
    for i, g in enumerate(guests):
        code = rng.choice(["heritage"] * 6 + ["lake_deluxe"] * 3 + ["palace_suite"])
        start = now.date() + timedelta(days=rng.randint(-3, 25))
        nights = rng.randint(1, 4)
        rate = next(r for c, _, r, *_ in ROOM_TYPES if c == code)
        ref = _code(rng, "KG-", used, digits=False, n=5)
        status = "checked_in" if start <= now.date() < start + timedelta(days=nights) else "booked"
        if start + timedelta(days=nights) <= now.date():
            status = "checked_out"
        conn.execute(
            "INSERT INTO reservations (firm_id, booking_ref, customer_id, room_type_id, room_no, check_in, check_out,"
            " guests, total_paise, status, idempotency_key) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (fid, ref, g["id"], rt_ids[code], f"{rng.randint(1, 3)}{rng.randint(1, 20):02d}", start,
             start + timedelta(days=nights), rng.randint(1, 2), rate * 100 * nights, status, f"seed:{ref}"))
        res.append({"ref": ref, "guest": g, "status": status})
    current = [r for r in res if r["status"] == "checked_in"] or res
    future = [r for r in res if r["status"] == "booked"]
    out["callers"]["kensington"] = [
        {"key": "guest", "full_name": current[0]["guest"]["name"], "phone": current[0]["guest"]["phone"],
         "booking_ref": current[0]["ref"], "phone_last4": current[0]["guest"]["phone"][-4:], "why": "staying now"},
        {"key": "other_guest", "full_name": future[0]["guest"]["name"], "phone": future[0]["guest"]["phone"],
         "booking_ref": future[0]["ref"], "phone_last4": future[0]["guest"]["phone"][-4:],
         "why": "someone else's reservation"}]

    # ---------------------------------------------------------------- Max: repair tickets
    rng = random.Random(SEED + 4)
    fake.seed_instance(SEED + 4)
    fid = _firm(conn, "fixit")
    out["firms"]["fixit"] = fid
    people = _People(rng, fake, "fixit")
    prices = repair_prices()["repairs"]
    owners = _customers(conn, fid, people, 40, now, with_dob=False)
    used = set()
    tickets = []
    devices = ["Dell Inspiron 15", "HP Pavilion 14", "Lenovo IdeaPad 5", "MacBook Air 13", "ASUS VivoBook 15",
               "Acer Aspire 7", "Lenovo ThinkPad E14", "HP Victus 16"]
    for o in owners:
        rep = rng.choice(prices)
        no = _code(rng, "FX-", used, n=5)
        status = rng.choice(["received", "diagnosing", "diagnosing", "waiting_for_parts", "ready_for_pickup",
                             "collected"])
        conn.execute(
            "INSERT INTO repair_tickets (firm_id, ticket_no, customer_id, device, issue, quote_paise, status, dropoff_at,"
            " idempotency_key, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (fid, no, o["id"], rng.choice(devices), rep["name"], rep["price"] * 100, status,
             now - timedelta(days=rng.randint(1, 10)), f"seed:{no}", now - timedelta(days=rng.randint(1, 10)),
             now - timedelta(hours=rng.randint(1, 48))))
        tickets.append({"no": no, "owner": o, "status": status})
    open_t = [t for t in tickets if t["status"] != "collected"]
    out["callers"]["fixit"] = [
        {"key": "owner", "full_name": open_t[0]["owner"]["name"], "phone": open_t[0]["owner"]["phone"],
         "ticket_no": open_t[0]["no"], "phone_last4": open_t[0]["owner"]["phone"][-4:], "why": "has an open repair"},
        {"key": "other_owner", "full_name": open_t[1]["owner"]["name"], "phone": open_t[1]["owner"]["phone"],
         "ticket_no": open_t[1]["no"], "phone_last4": open_t[1]["owner"]["phone"][-4:],
         "why": "someone else's repair"}]
    _seed_pankh(conn, now, out)          # last, so every other business keeps its rows and ids
    return out


# ---------------------------------------------------------------- Kiran: borrowers of Pankh Finance
LOAN_PRODUCTS = ["Personal loan", "Two-wheeler loan", "Home appliance loan", "Gold loan"]


def _seed_pankh(conn: psycopg.Connection, now: datetime, out: dict) -> None:
    """20 borrowers with one loan each. Three phones are shared by two people of one family, so "someone else
    picked up" is real: both know the phone, only one is the person the call is for."""
    rng = random.Random(SEED + 5)
    fake = Faker("en_IN")
    fake.seed_instance(SEED + 5)
    fid = _firm(conn, "pankh")
    out["firms"]["pankh"] = fid
    people = _People(rng, fake, "pankh")
    borrowers = _customers(conn, fid, people, 20, now, with_dob=True)
    for a, b in ((0, 1), (2, 3), (4, 5)):          # the second of each pair is family: same surname, same phone
        first = next(n for n in iter(people.name, None) if n.split()[0] != borrowers[a]["name"].split()[0]).split()[0]
        borrowers[b]["name"] = f"{first} {borrowers[a]['name'].split()[-1]}"
        borrowers[b]["phone"] = borrowers[a]["phone"]
        conn.execute("UPDATE customers SET full_name = %s, phone = %s, email = %s WHERE id = %s",
                     (borrowers[b]["name"], borrowers[b]["phone"], f"{first.lower()}{b}@example.com", borrowers[b]["id"]))
    used: set[str] = set()
    for i, c in enumerate(borrowers):
        c["loan_no"] = _code(rng, "", used, n=10)
        c["due"] = now.date() + timedelta(days=rng.choice([-9, -6, -5, -3, -2, 3, 5]) if i >= 8 else -(3 + i % 3))
        conn.execute("INSERT INTO loans (firm_id, customer_id, loan_no, product, emi_paise, due_date, updated_at)"
                     " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                     (fid, c["id"], c["loan_no"], LOAN_PRODUCTS[i % 4], rng.randrange(1850, 14950, 50) * 100, c["due"], now - timedelta(days=2)))

    def card(i: int, key: str, why: str) -> dict:
        c = borrowers[i]
        return {"key": key, "full_name": c["name"], "phone": c["phone"], "dob": c["dob"].isoformat(), "loan_last4": c["loan_no"][-4:], "why": why}
    out["callers"]["pankh"] = [
        card(6, "borrower", "Kiran is calling this person"),
        card(0, "family_phone", "Kiran is calling this person, on a phone the family shares"),
        card(1, "other_family", "shares that phone, but Kiran is not calling them"),
        card(7, "second_borrower", "another borrower to call")]

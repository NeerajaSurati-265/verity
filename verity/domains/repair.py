"""FixIt Laptop Clinic (Max): quotes come from the public price list; a
drop-off is booked after the caller confirms; repair status and notes need the
ticket number AND the last 4 digits of the phone on the ticket."""

from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta
from datetime import time as time_of_day

import psycopg
from psycopg.types.json import Jsonb

from verity.domains.base import Domain, Identity, PendingAction, fn_schema, rupees, spoken_date, spoken_time
from verity.names import said_name
from verity.seed_domains import repair_prices

STATUS_WORDS = {"received": "checked in, waiting for a technician", "diagnosing": "with a technician being diagnosed",
                "waiting_for_parts": "waiting for parts", "ready_for_pickup": "ready for pickup",
                "collected": "collected"}
_KEYWORDS = {"screen": ["screen", "display", "cracked", "lcd"], "keyboard": ["keyboard", "keys", "key"],
             "battery": ["battery", "charge", "dies", "drain"], "liquid_damage": ["liquid", "water", "coffee", "tea", "spill"],
             "charging_port": ["port", "charger", "charging", "plug"], "hinge": ["hinge", "lid"],
             "fan_clean": ["fan", "hot", "overheat", "noise", "noisy"], "ssd_512": ["ssd", "storage", "slow", "upgrade"],
             "os_reinstall": ["windows", "reinstall", "virus", "os", "boot"]}


_MAKE = (r"(?:Dell|HP|Lenovo|ASUS|Acer|Apple|MSI|Samsung|Microsoft|MacBook|ThinkPad|IdeaPad|Inspiron|Pavilion|Victus|Omen|"
         r"Vostro|Latitude|Alienware|XPS|VivoBook|ZenBook|ROG|TUF|Aspire|Nitro|Predator|Swift|Legion|Yoga|Surface|Air|Pro|Galaxy\s+Book)")
_RUN = rf"{_MAKE}(?:[ -]{_MAKE}|\s+[A-Z]?\d{{1,4}}[A-Z]?)*"
# "my Lenovo ThinkPad", "Dell laptop", "HP Pavilion 14"; never "Mr Dell", "Michael Dell" or "Dell's laptop".
_DEVICE = re.compile(rf"(?:(?<=\ba )|(?<=\ban )|(?<=\bmy )|(?<=\byour )|(?<=\bthe )|(?<=\bthis )){_RUN}\b(?!'s)|\b{_RUN}(?=\s+(?:laptop|notebook|computer|pc)\b)"
                     rf"|(?:^|(?<=[,.:] )){_MAKE}[ -]{_RUN}\b(?!'s)", re.I)

# "Model is ASUS", "Brand: Dell". The word before is part of it ("Brand" alone reads like a name). "Model is Michael Dell" is a person.
_MODEL_IS = re.compile(rf"\b(?:model|brand|make)(?:'s|\u2019s|\s+is|:)\s+(?:an?\s+|the\s+)?(?P<device>{_RUN})\b(?!['\u2019]s)", re.I)
# Makes nobody is called. Dell, HP ("HP Singh"), Apple and Samsung are not here: they need the words around them.
_NEVER_A_NAME = re.compile(rf"\b(?:ASUS|Lenovo|Acer|MSI|MacBook|ThinkPad|IdeaPad|VivoBook|ZenBook|Alienware|Inspiron|Vostro)\b"
                           rf"(?:[ -]{_MAKE}|\s+[A-Z]?\d{{1,4}}[A-Z]?)*\b", re.I)
_PLAIN = {"laptop", "notebook", "computer", "pc", "inch"}


class RepairDomain(Domain):
    KIND = "repair"
    FACTORS = ["ticket_no", "phone_last4"]
    VERIFY_TOOLS = {"repair_status", "add_note_to_ticket"}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.prices = repair_prices()

    def public_facts(self) -> str:
        lines = "\n".join(f"- {r['name']}: {rupees(r['price'])}, {r['days']} day{'s' if r['days'] != '1' else ''}"
                          if r["days"] != "same day" else f"- {r['name']}: {rupees(r['price'])}, same day"
                          for r in self.prices["repairs"])
        return (f"PRICE LIST (rupees, GST included)\n{lines}\nDiagnosis {rupees(self.prices['diagnosis_fee'])}. "
                f"{self.prices['diagnosis_note']} {self.prices['_note'].split('. ', 1)[1]}\n"
                f"Drop-off hours: {self.prices['dropoff_hours']}.")

    def public_text(self) -> list[str]:
        return [self.public_facts()]

    def public_amounts(self) -> set[int]:
        return {r["price"] for r in self.prices["repairs"]} | {self.prices["diagnosis_fee"]}

    def tool_schemas(self) -> list[dict]:
        return [
            fn_schema("get_quote", "Price and turnaround from the fixed price list for a described problem.",
                      {"problem": {"type": "string"}, "screen_size_inches": {"type": "number"}}, ["problem"]),
            fn_schema("book_repair_dropoff", "Prepare a drop-off booking. Nothing is saved until the caller says yes.",
                      {"device": {"type": "string"}, "problem": {"type": "string"},
                       "day": {"type": "string", "description": "YYYY-MM-DD"},
                       "time": {"type": "string", "description": "HH:MM, 24-hour"},
                       "name": {"type": "string", "description": "Caller's full name"}},
                      ["device", "problem", "day", "time", "name"]),
            fn_schema("repair_status", "Status of the verified caller's own repair ticket."),
            fn_schema("add_note_to_ticket", "Add a note for the technician to the verified caller's own ticket.",
                      {"note": {"type": "string"}}, ["note"]),
        ]

    def _match(self, problem: str, size: float | None) -> dict | None:
        p = (problem or "").lower()
        for key, words in _KEYWORDS.items():
            if any(re.search(rf"\b{w}", p) for w in words):
                if key == "screen":
                    big = (size or 0) >= 15 or bool(re.search(r"\b1[56]", p))
                    key = "screen_15" if big else "screen_13"
                return next(r for r in self.prices["repairs"] if r["id"] == key)
        return None

    def tool_get_quote(self, problem: str, screen_size_inches: float | None = None) -> dict:
        r = self._match(problem, screen_size_inches)
        if r is None:
            return {"quote": None, "diagnosis_fee_rupees": self.prices["diagnosis_fee"],
                    "note": "not on the fixed price list; needs a diagnosis"}
        return {"repair": r["name"], "price_rupees": r["price"], "turnaround_days": r["days"],
                "diagnosis_fee_rupees": self.prices["diagnosis_fee"], "note": "parts for some models may cost more"}

    @staticmethod
    def _hidden(value: str) -> bool:
        """The model was given "[name]" instead of the word itself."""
        return "[" in value or "name" in re.findall(r"[a-z]+", value.lower())

    def _device(self, device: str | None) -> str:
        """The laptop as the caller named it. A make they never said is the model's invention: "laptop" then."""
        dev = re.sub(r"[^\w .\-]", "", device or "")[:60].strip()
        words = [w for w in re.findall(r"[^\W\d_]{2,}", dev.lower()) if w not in _PLAIN]
        low = "\n".join(self.session.caller_turns).lower()
        # "mac book" and "H P" are how speech-to-text may write MacBook and HP
        said = all(re.search(r"(?<![a-z])" + r"[\s\-.]?".join(map(re.escape, w)) + r"(?![a-z])", low) for w in words)
        return dev if dev and said and not self._hidden(device) else "laptop"

    def tool_book_repair_dropoff(self, device: str, problem: str, day: str, time: str, name: str) -> dict:
        try:
            d = date.fromisoformat((day or "")[:10])
        except ValueError:
            return {"error": "day_must_be_YYYY-MM-DD"}
        m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|a\.m\.|pm|p\.m\.)?", time or "", re.I)
        if not m:
            return {"error": "time_must_be_HH:MM"}
        hh, mm = int(m[1]), int(m[2] or 0)
        if m[3] and m[3].lower().startswith("p") and hh < 12:
            hh += 12
        if mm >= 60:
            return {"error": "time_must_be_HH:MM"}
        today = self.now().astimezone(self.tz).date()
        if not today <= d <= today + timedelta(days=30):
            return {"error": "day_out_of_range"}
        if d.weekday() == 6 or not 10 <= hh < 19:
            return {"error": "outside_dropoff_hours", "hours": self.prices["dropoff_hours"]}
        n = re.sub(r"[^A-Za-z .'\-]", "", name or "").strip()[:60]
        if len(n.split()) < 2 or self._hidden(name) or not said_name(name, self.session.caller_turns):
            return {"error": "full_name_needed"}
        dev = self._device(device)
        prob = re.sub(r"\d{4,}", "", problem or "")[:160]
        r = self._match(prob, None)
        at = datetime.combine(d, time_of_day(hh, mm), self.tz)
        rb = (f"Drop-off of your {dev} for {r['name'].lower() if r else 'a diagnosis'} on {spoken_date(d)} at "
              f"{spoken_time(at)}, under {n}. Shall I book it?")
        return self.propose("book_repair_dropoff", {"device": dev, "issue": r["name"] if r else prob or "diagnosis",
                                                    "quote_paise": r["price"] * 100 if r else None,
                                                    "dropoff_at": at.isoformat(), "name": n}, rb)

    # --------------------------------------------------------------- verified
    def lookup(self, factors: dict[str, str]) -> Identity | None:
        row = self.conn.execute(
            "SELECT t.id, c.id, c.full_name, c.phone FROM repair_tickets t JOIN customers c ON c.id = t.customer_id"
            " WHERE t.firm_id = %s AND t.ticket_no = %s", (self.firm_id, factors["ticket_no"])).fetchone()
        if row is None or row[3][-4:] != factors["phone_last4"]:
            return None
        return Identity(customer_id=row[1], full_name=row[2], phone=row[3], scope={"ticket_id": row[0]})

    def tool_repair_status(self) -> dict:
        no, dev, issue, quote, status, upd = self.conn.execute(
            "SELECT ticket_no, device, issue, quote_paise, status::text, updated_at FROM repair_tickets"
            " WHERE id = %s AND firm_id = %s", (self.identity.scope["ticket_id"], self.firm_id)).fetchone()
        return {"ticket_no": no, "device": dev, "repair": issue, "quote_paise": quote,
                "status": STATUS_WORDS.get(status, status), "updated_at": upd.isoformat()}

    def tool_add_note_to_ticket(self, note: str) -> dict:
        n = re.sub(r"\d{4,}", "[redacted]", (note or "").strip())[:300]
        if not n:
            return {"error": "empty_note"}
        return self.propose("add_note_to_ticket", {"note": n}, f"Add this note for the technician: \"{n}\". Okay?")

    def not_people(self, text: str) -> list[str]:
        found = [m.group(0) for m in _MODEL_IS.finditer(text)] + [m["device"] for m in _MODEL_IS.finditer(text)]
        found += [m.group(0) for rx in (_DEVICE, _NEVER_A_NAME) for m in rx.finditer(text)
                  if not re.search(r"\b(?:mr|mrs|ms|dr)\.?\s*$", text[:m.start()], re.I)]
        return sorted(set(found), key=len, reverse=True)

    # ---------------------------------------------------------------- card
    def card_rows(self, action: PendingAction) -> dict[str, str]:
        p = action.payload
        if action.kind == "add_note_to_ticket":
            return {"Note": p["note"]}
        at = datetime.fromisoformat(p["dropoff_at"])
        return {"Device": p["device"], "Issue": p["issue"],
                "Quote": rupees(p["quote_paise"] // 100) if p["quote_paise"] else "after the diagnosis",
                "Drop-off": f"{spoken_date(at.date())} at {spoken_time(at)}"}

    def card_ref(self, kind: str, record: dict) -> str | None:
        if kind == "book_repair_dropoff":
            return record["ticket_no"]
        return self.conn.execute("SELECT ticket_no FROM repair_tickets WHERE id = %s", (record["ticket_id"],)).fetchone()[0]

    def draft_from(self, name: str, args: dict, out: dict) -> None:
        if name == "get_quote" and out.get("repair"):
            self.card.add(Issue=out["repair"], Quote=rupees(out["price_rupees"]))
        elif name == "book_repair_dropoff" and self.pending is None:
            self.card.add(Device=self._device(str(args.get("device") or "")))

    def commit(self, action: PendingAction, conn: psycopg.Connection, idem: str) -> dict:
        p, now = action.payload, self.now()
        if action.kind == "add_note_to_ticket":
            tid = self.identity.scope["ticket_id"]
            conn.execute("UPDATE repair_tickets SET notes = notes || %s, updated_at = %s WHERE id = %s AND firm_id = %s",
                         (Jsonb([{"at": now.isoformat(), "by": "caller", "note": p["note"]}]), now, tid, self.firm_id))
            return {"event": "ticket.note_added", "record": {"ticket_id": tid, "note": p["note"]}}
        phone = self.session.caller_number
        if not re.fullmatch(r"\+[1-9]\d{7,14}", phone or ""):
            phone = "+910000400000"             # web visitor: placeholder contact, never a real number
        cid = conn.execute("INSERT INTO customers (firm_id, full_name, phone) VALUES (%s, %s, %s) RETURNING id",
                           (self.firm_id, p["name"], phone)).fetchone()[0]
        while True:
            no = f"FX-{secrets.randbelow(90000) + 10000}"
            if not conn.execute("SELECT 1 FROM repair_tickets WHERE firm_id = %s AND ticket_no = %s",
                                (self.firm_id, no)).fetchone():
                break
        tid = conn.execute(
            "INSERT INTO repair_tickets (firm_id, ticket_no, customer_id, device, issue, quote_paise, dropoff_at,"
            " call_id, idempotency_key, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " RETURNING id", (self.firm_id, no, cid, p["device"], p["issue"], p["quote_paise"],
                              datetime.fromisoformat(p["dropoff_at"]), self.session.call_id, idem, now, now)).fetchone()[0]
        return {"event": "repair.dropoff_booked", "record": {"ticket_id": tid, "ticket_no": no, **p}}

    def confirmation_text(self, action: PendingAction, record: dict) -> str:
        r = record["record"]
        if action.kind == "add_note_to_ticket":
            return "Done, the note's on your ticket. The tech will see it."
        at = datetime.fromisoformat(r["dropoff_at"])
        return (f"Booked. Your ticket number is {r['ticket_no']}. See you {spoken_date(at.date())} at "
                f"{spoken_time(at)}.")

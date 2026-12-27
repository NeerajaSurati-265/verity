"""The Kensington Grand (Alistair): room types and availability are public;
a booking is made after the caller confirms; anything about an existing stay
(the reservation, room service, late checkout, housekeeping) needs the
booking reference AND the last 4 digits of the phone on the booking."""

from __future__ import annotations

import re
import secrets
import string
from datetime import date, timedelta

import psycopg
from psycopg.types.json import Jsonb

from verity.domains.base import Domain, Identity, PendingAction, fn_schema, norm_name, rupees, spoken_date
from verity.seed_domains import room_service

_REF = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


class HotelDomain(Domain):
    KIND = "hotel"
    FACTORS = ["booking_ref", "phone_last4"]
    VERIFY_TOOLS = {"my_reservation", "order_room_service", "request_late_checkout", "request_housekeeping"}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.rs = room_service()

    def _rooms(self) -> list[tuple]:
        return self.conn.execute("SELECT id, code, name, rate_paise, capacity, inventory, description FROM room_types"
                                 " WHERE firm_id = %s ORDER BY rate_paise", (self.firm_id,)).fetchall()

    def public_facts(self) -> str:
        rooms = "\n".join(f"- {n}: {rupees(r // 100)} a night before GST, up to {c} guests. {d}"
                          for _, _, n, r, c, _, d in self._rooms())
        menu = "; ".join(f"{i['name']} {rupees(i['price'])}" for i in self.rs["items"])
        return (f"ROOMS (GST 18 per cent on top)\n{rooms}\n{self.rs['check_in_out']} {self.rs['late_checkout']}\n"
                f"IN-ROOM DINING ({self.rs['hours']}; GST {self.rs['gst_percent']} per cent added): {menu}.")

    def public_text(self) -> list[str]:
        return [self.public_facts()]

    def public_amounts(self) -> set[int]:
        return {r[3] // 100 for r in self._rooms()} | {i["price"] for i in self.rs["items"]} | {18}

    def tool_schemas(self) -> list[dict]:
        return [
            fn_schema("check_availability", "Rooms free for given dates. Public; no verification needed.",
                      {"check_in": {"type": "string", "description": "YYYY-MM-DD"},
                       "nights": {"type": "integer"}, "guests": {"type": "integer"}}, ["check_in", "nights"]),
            fn_schema("book_room", "Prepare a new booking for the caller. Nothing is saved until the caller says yes.",
                      {"room_type": {"type": "string"}, "check_in": {"type": "string", "description": "YYYY-MM-DD"},
                       "nights": {"type": "integer"}, "guests": {"type": "integer"},
                       "guest_name": {"type": "string", "description": "Name for the booking"}},
                      ["room_type", "check_in", "nights", "guest_name"]),
            fn_schema("my_reservation", "The verified guest's own reservation."),
            fn_schema("order_room_service", "Room service for the verified guest's room. Prepares a read-back.",
                      {"items": {"type": "array", "items": {"type": "object", "properties": {
                          "item": {"type": "string"}, "qty": {"type": "integer"}}}}}, ["items"]),
            fn_schema("request_late_checkout", "Ask for a late checkout for the verified guest.",
                      {"until": {"type": "string", "description": "e.g. 1 pm, 2 pm, 4 pm"}}, ["until"]),
            fn_schema("request_housekeeping", "Housekeeping for the verified guest's room (towels, cleaning, pillows...).",
                      {"what": {"type": "string"}}, ["what"]),
        ]

    # ------------------------------------------------------------ availability
    def _dates(self, check_in: str, nights) -> tuple[date, int] | dict:
        try:
            d = date.fromisoformat((check_in or "").strip()[:10])
        except ValueError:
            return {"error": "check_in_must_be_YYYY-MM-DD"}
        n = int(nights or 1)
        today = self.now().astimezone(self.tz).date()
        if d < today or d > today + timedelta(days=365):
            return {"error": "date_out_of_range"}
        if not 1 <= n <= 14:
            return {"error": "nights_must_be_1_to_14"}
        return d, n

    def _free(self, rt_id: int, inventory: int, d: date, n: int) -> int:
        taken = self.conn.execute(
            "SELECT count(*) FROM reservations WHERE room_type_id = %s AND status IN ('booked', 'checked_in')"
            " AND check_in < %s AND check_out > %s", (rt_id, d + timedelta(days=n), d)).fetchone()[0]
        return max(0, inventory - taken)

    def tool_check_availability(self, check_in: str, nights: int = 1, guests: int | None = None) -> dict:
        got = self._dates(check_in, nights)
        if isinstance(got, dict):
            return got
        d, n = got
        out = []
        for rid, code, name, rate, cap, inv, _ in self._rooms():
            if guests and int(guests) > cap:
                continue
            if self._free(rid, inv, d, n) > 0:
                total = rate * n
                gst = round(total * 0.18)
                out.append({"room_type": name, "rate_per_night_paise": rate, "nights": n,
                            "total_with_gst_paise": total + gst})
        return {"check_in": d.isoformat(), "check_out": (d + timedelta(days=n)).isoformat(), "available": out}

    def _room(self, name: str) -> tuple | None:
        q = set(re.findall(r"[a-z]+", (name or "").lower())) - {"room", "the", "a", "suite"}
        best, score = None, 0
        for r in self._rooms():
            words = set(re.findall(r"[a-z]+", (r[2] + " " + r[1].replace("_", " ")).lower()))
            s = len(q & words)
            if s > score:
                best, score = r, s
        return best

    def tool_book_room(self, room_type: str, check_in: str, nights: int, guest_name: str,
                       guests: int | None = 1) -> dict:
        got = self._dates(check_in, nights)
        if isinstance(got, dict):
            return got
        d, n = got
        r = self._room(room_type)
        if r is None:
            return {"error": "unknown_room_type", "room_types": [x[2] for x in self._rooms()]}
        g = int(guests or 1)
        if g > r[4]:
            return {"error": "too_many_guests_for_room", "capacity": r[4]}
        if self._free(r[0], r[5], d, n) <= 0:
            return {"error": "sold_out_for_those_dates"}
        name = re.sub(r"[^A-Za-z .'\-]", "", guest_name or "").strip()[:60]
        if len(name.split()) < 2:
            return {"error": "full_name_needed"}
        total = r[3] * n
        total += round(total * 0.18)
        rb = (f"A {r[2]} for {n} night{'s' if n > 1 else ''} from {spoken_date(d)}, for {g} guest{'s' if g > 1 else ''}, "
              f"under {name}, {rupees(total // 100)} including GST. Shall I confirm it?")
        return self.propose("book_room", {"room_type_id": r[0], "room_name": r[2], "check_in": d.isoformat(),
                                          "nights": n, "guests": g, "guest_name": name, "total_paise": total}, rb)

    # ----------------------------------------------------------- verified stay
    def lookup(self, factors: dict[str, str]) -> Identity | None:
        row = self.conn.execute(
            "SELECT r.id, c.id, c.full_name, c.phone FROM reservations r JOIN customers c ON c.id = r.customer_id"
            " WHERE r.firm_id = %s AND r.booking_ref = %s AND r.status IN ('booked', 'checked_in')",
            (self.firm_id, factors["booking_ref"])).fetchone()
        if row is None or row[3][-4:] != factors["phone_last4"]:
            return None
        return Identity(customer_id=row[1], full_name=row[2], phone=row[3], scope={"reservation_id": row[0]})

    def _res(self) -> tuple:
        return self.conn.execute(
            "SELECT r.booking_ref, t.name, r.room_no, r.check_in, r.check_out, r.guests, r.total_paise, r.status::text"
            " FROM reservations r JOIN room_types t ON t.id = r.room_type_id WHERE r.id = %s AND r.firm_id = %s",
            (self.identity.scope["reservation_id"], self.firm_id)).fetchone()

    def tool_my_reservation(self) -> dict:
        ref, room, no, ci, co, g, total, status = self._res()
        return {"booking_ref": ref, "room_type": room, "room_no": no if status == "checked_in" else None,
                "check_in": ci.isoformat(), "check_out": co.isoformat(), "guests": g, "total_paise": total,
                "status": "staying with us now" if status == "checked_in" else "confirmed, arriving later"}

    def _in_house(self) -> bool:
        return self._res()[7] == "checked_in"

    def tool_order_room_service(self, items: list) -> dict:
        if not self._in_house():
            return {"error": "room_service_is_for_guests_staying_now"}
        lines, sub = [], 0
        for it in items or []:
            name = str(it.get("item", "")) if isinstance(it, dict) else str(it)
            qty = int(it.get("qty", 1) or 1) if isinstance(it, dict) else 1
            q = set(re.findall(r"[a-z]+", name.lower()))
            best = max(self.rs["items"], key=lambda m: len(q & set(re.findall(r"[a-z]+", m["name"].lower()))))
            if not q & set(re.findall(r"[a-z]+", best["name"].lower())) or not 1 <= qty <= 10:
                return {"error": "not_on_menu", "menu": [m["name"] for m in self.rs["items"]]}
            lines.append({"item": best["name"], "qty": qty, "price": best["price"]})
            sub += best["price"] * qty
        if not lines:
            return {"error": "no_items"}
        gst = round(sub * self.rs["gst_percent"] / 100)
        what = ", ".join(f"{l['qty']} {l['item']}" for l in lines)
        rb = f"{what}, sent to your room, {rupees(sub + gst)} including GST, added to your bill. Shall I send it up?"
        return self.propose("order_room_service", {"lines": lines, "total_paise": (sub + gst) * 100}, rb)

    def tool_request_late_checkout(self, until: str) -> dict:
        m = re.search(r"(\d{1,2})", until or "")
        hour = int(m[1]) if m else 0
        hour = hour + 12 if hour and hour < 9 else hour
        if not 12 <= hour <= 18:
            return {"error": "late_checkout_between_12_and_6_pm"}
        note = "complimentary if the room is free" if hour <= 14 else "on request; the front desk will confirm"
        rb = f"A late checkout until {hour - 12 if hour > 12 else hour} p.m. on your last day, {note}. Shall I request it?"
        return self.propose("request_late_checkout", {"until_hour": hour}, rb)

    def tool_request_housekeeping(self, what: str) -> dict:
        if not self._in_house():
            return {"error": "housekeeping_is_for_guests_staying_now"}
        w = re.sub(r"\d", "", (what or "").strip())[:120] or "room cleaning"
        return self.propose("request_housekeeping", {"what": w}, f"Housekeeping for {w}. Shall I send someone?")

    # ------------------------------------------------------------------- card
    def card_rows(self, action: PendingAction) -> dict[str, str]:
        p = action.payload
        if action.kind == "book_room":
            ci = date.fromisoformat(p["check_in"])
            return {"Room": p["room_name"], "Check-in": spoken_date(ci), "Check-out": spoken_date(ci + timedelta(days=p["nights"])),
                    "Guests": str(p["guests"]), "Total with GST": rupees(p["total_paise"] // 100)}
        if action.kind == "order_room_service":
            return {f"{l['qty']} x {l['item']}": rupees(l["price"] * l["qty"]) for l in p["lines"]} | {
                "Total with GST": rupees(p["total_paise"] // 100)}
        if action.kind == "request_late_checkout":
            h = p["until_hour"]
            return {"Leave by": f"{h - 12 if h > 12 else h} p.m. on your last day"}
        return {"For your room": p["what"]}

    def card_ref(self, kind: str, record: dict) -> str | None:
        return record["booking_ref"] if kind == "book_room" else f"RQ-{record['request_id']}"

    def draft_from(self, name: str, args: dict, out: dict) -> None:
        if name == "check_availability" and "check_in" in out:
            ci, co = date.fromisoformat(out["check_in"]), date.fromisoformat(out["check_out"])
            one = out["available"][0] if len(out["available"]) == 1 else None
            self.card.add(**{"Room": one and one["room_type"], "Check-in": spoken_date(ci), "Check-out": spoken_date(co),
                             "Guests": str(int(args["guests"])) if args.get("guests") else None,
                             "Total with GST": one and rupees(one["total_with_gst_paise"] // 100)})
        elif name == "book_room" and self.pending is None:
            r = self._room(str(args.get("room_type") or ""))
            self.card.add(Room=r and r[2])

    # ----------------------------------------------------------------- commit
    def commit(self, action: PendingAction, conn: psycopg.Connection, idem: str) -> dict:
        p, now = action.payload, self.now()
        if action.kind == "book_room":
            phone = self.session.caller_number
            if not re.fullmatch(r"\+[1-9]\d{7,14}", phone or ""):
                phone = "+910000300000"         # web visitor: placeholder contact, never a real number
            cid = conn.execute("INSERT INTO customers (firm_id, full_name, phone) VALUES (%s, %s, %s) RETURNING id",
                               (self.firm_id, p["guest_name"], phone)).fetchone()[0]
            while True:
                ref = "KG-" + "".join(secrets.choice(_REF) for _ in range(5))
                if not conn.execute("SELECT 1 FROM reservations WHERE firm_id = %s AND booking_ref = %s",
                                    (self.firm_id, ref)).fetchone():
                    break
            ci = date.fromisoformat(p["check_in"])
            rid = conn.execute(
                "INSERT INTO reservations (firm_id, booking_ref, customer_id, room_type_id, check_in, check_out, guests,"
                " total_paise, call_id, idempotency_key) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (self.firm_id, ref, cid, p["room_type_id"], ci, ci + timedelta(days=p["nights"]), p["guests"],
                 p["total_paise"], self.session.call_id, idem)).fetchone()[0]
            return {"event": "reservation.booked", "record": {"reservation_id": rid, "booking_ref": ref, **p}}
        kind = {"order_room_service": "room_service", "request_late_checkout": "late_checkout",
                "request_housekeeping": "housekeeping"}[action.kind]
        rid = conn.execute(
            "INSERT INTO guest_requests (firm_id, reservation_id, kind, details, total_paise, call_id, idempotency_key,"
            " created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (self.firm_id, self.identity.scope["reservation_id"], kind, Jsonb(p), p.get("total_paise"),
             self.session.call_id, idem, now, now)).fetchone()[0]
        room = self._res()[2]
        return {"event": f"guest_request.{kind}", "record": {"request_id": rid, "room_no": room, **p}}

    def confirmation_text(self, action: PendingAction, record: dict) -> str:
        r = record["record"]
        if action.kind == "book_room":
            return (f"Splendid. Your booking reference is {r['booking_ref']}. We look forward to welcoming you on "
                    f"{spoken_date(date.fromisoformat(r['check_in']))}.")
        return {"order_room_service": "Very good. It will be with you in about thirty minutes.",
                "request_late_checkout": "Noted. The front desk will confirm your late checkout this evening.",
                "request_housekeeping": "Certainly. Housekeeping will be with you shortly."}[action.kind]

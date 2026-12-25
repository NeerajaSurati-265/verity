"""Glow Dental Clinic (Meera): free slots are public; a caller's own
appointments, booking, rescheduling and cancelling need name + date of birth
+ last 4 digits of the phone on file, all three checked in code."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

import psycopg
from psycopg.types.json import Jsonb

from verity import hindi
from verity.domains.base import (Domain, Identity, PendingAction, fn_schema, norm_name, spoken_date,
                                 spoken_time)
from verity.seed_domains import TREATMENTS

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_PART = {"morning": (time(10, 0), time(13, 0)), "afternoon": (time(14, 0), time(16, 0)),
         "evening": (time(16, 0), time(18, 0))}


# For the code-written Hindi lines.
_HI = {"check-up and cleaning": "चेकअप और क्लीनिंग", "filling": "फिलिंग", "root canal consultation": "रूट कैनाल कंसल्टेशन",
       "braces consultation": "ब्रेसेस कंसल्टेशन", "teeth whitening": "टीथ व्हाइटनिंग", "child check-up": "बच्चे का चेकअप", "Kavita": "कविता", "Nair": "नायर", "Arjun": "अर्जुन", "Pillai": "पिल्लई", "Sana": "सना", "Qureshi": "कुरैशी", "Dr.": "डॉ."}


def _hi(s: str) -> str:
    return _HI.get(s) or " ".join(_HI.get(w, w) for w in s.split())


def _hi_when(t: datetime) -> str:
    return f"{hindi.spoken_date(t.date())} को {hindi.spoken_time(t)}"


class DentalDomain(Domain):
    KIND = "dental"
    FACTORS = ["name", "dob", "phone_last4"]
    VERIFY_TOOLS = {"book", "reschedule", "cancel", "my_appointments"}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._offered: dict[str, int] = {}          # "S1" -> slot id, offered this call

    # ---------------------------------------------------------------- facts
    def _dentists(self) -> list[tuple[int, str, str]]:
        return self.conn.execute("SELECT id, name, specialty FROM dentists WHERE firm_id = %s ORDER BY id",
                                 (self.firm_id,)).fetchall()

    def public_facts(self) -> str:
        ds = "; ".join(f"{n} ({s})" for _, n, s in self._dentists())
        tr = ", ".join(TREATMENTS)
        return (f"DENTISTS: {ds}.\nTREATMENTS YOU CAN BOOK: {tr}. Prices are confirmed at the clinic; "
                "a check-up and cleaning starts at the price in the FAQ.\n"
                "Appointments are 30 minutes (whitening 60). A booking is held until a dentist confirms it.")

    def public_text(self) -> list[str]:
        return [self.public_facts()] + [n for _, n, _ in self._dentists()]

    def tool_schemas(self) -> list[dict]:
        return [
            fn_schema("find_slots", "Free appointment times. Public; no verification needed.",
                      {"day": {"type": "string", "description": "e.g. tomorrow, Monday, next week, or 2026-07-14"},
                       "part_of_day": {"type": "string", "enum": ["morning", "afternoon", "evening", "any"]},
                       "dentist": {"type": "string", "description": "Optional dentist name"}}),
            fn_schema("book", "Book one of the slots from find_slots for the verified caller. Prepares a read-back; "
                              "nothing is saved until the caller says yes.",
                      {"slot": {"type": "string", "description": "Slot code from find_slots, e.g. S2"},
                       "treatment": {"type": "string"}}, ["slot", "treatment"]),
            fn_schema("reschedule", "Move one of the verified caller's appointments to a slot from find_slots.",
                      {"appointment": {"type": "string", "description": "Appointment code from my_appointments, e.g. A1"},
                       "slot": {"type": "string"}}, ["appointment", "slot"]),
            fn_schema("cancel", "Cancel one of the verified caller's appointments.",
                      {"appointment": {"type": "string"}}, ["appointment"]),
            fn_schema("my_appointments", "The verified caller's own upcoming appointments."),
        ]

    # ---------------------------------------------------------------- slots
    def _day_range(self, day: str | None) -> tuple[date, date]:
        today = self.now().astimezone(self.tz).date()
        d = (day or "").strip().lower()
        if not d or d in ("any", "soon", "this week", "next few days", "asap"):
            return today + timedelta(days=1), today + timedelta(days=7)
        if d == "today":
            return today, today
        if d == "tomorrow":
            return today + timedelta(days=1), today + timedelta(days=1)
        if "next week" in d:
            start = today + timedelta(days=7 - today.weekday())
            return start, start + timedelta(days=5)
        for i, w in enumerate(_WEEKDAYS):
            if w in d or d[:3] == w[:3]:
                ahead = (i - today.weekday()) % 7 or 7
                t = today + timedelta(days=ahead)
                return t, t
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", d)
        if m:
            t = date(int(m[1]), int(m[2]), int(m[3]))
            return t, t
        return today + timedelta(days=1), today + timedelta(days=7)

    def tool_find_slots(self, day: str | None = None, part_of_day: str | None = None,
                        dentist: str | None = None) -> dict:
        start, end = self._day_range(day)
        rows = self.conn.execute(
            "SELECT s.id, s.starts_at, d.name FROM slots s JOIN dentists d ON d.id = s.dentist_id"
            " WHERE s.firm_id = %s AND s.status = 'free' AND s.starts_at >= %s AND s.starts_at < %s"
            " ORDER BY s.starts_at, d.id",
            (self.firm_id, max(datetime.combine(start, time(0), self.tz), self.now()),
             datetime.combine(end + timedelta(days=1), time(0), self.tz))).fetchall()
        part = _PART.get((part_of_day or "").lower())
        if part:
            rows = [r for r in rows if part[0] <= r[1].astimezone(self.tz).time() < part[1]]
        if dentist:
            key = set(norm_name(dentist).split()) - {"dr", "doctor"}
            rows = [r for r in rows if key & set(norm_name(r[2]).split())]
        out = []
        for sid, starts, dname in rows[:5]:
            code = f"S{len(self._offered) + 1}"
            self._offered[code] = sid
            local = starts.astimezone(self.tz)
            out.append({"slot": code, "when": f"{spoken_date(local.date())} at {spoken_time(local)}",
                        "starts_at": local.isoformat(), "dentist": dname})
        return {"slots": out} if out else {"slots": [], "note": "no free slots for that request"}

    def _slot(self, code: str) -> tuple | None:
        sid = self._offered.get((code or "").strip().upper())
        if sid is None:
            return None
        return self.conn.execute(
            "SELECT s.id, s.starts_at, d.name, s.status::text FROM slots s JOIN dentists d ON d.id = s.dentist_id"
            " WHERE s.id = %s AND s.firm_id = %s", (sid, self.firm_id)).fetchone()

    def _treatment(self, t: str) -> str | None:
        t = (t or "").lower()
        for name in TREATMENTS:
            if name in t or t in name or (t and t.split()[0] in name):
                return name
        if "clean" in t or "check" in t:
            return "check-up and cleaning"
        return None

    # ----------------------------------------------------------- verification
    def lookup(self, factors: dict[str, str]) -> Identity | None:
        rows = self.conn.execute("SELECT id, full_name, phone, dob FROM customers WHERE firm_id = %s AND dob = %s",
                                 (self.firm_id, date.fromisoformat(factors["dob"]))).fetchall()
        want = norm_name(factors["name"])
        hits = [r for r in rows if (norm_name(r[1]) == want or hindi.same_name(r[1], factors["name"])) and r[2][-4:] == factors["phone_last4"]]
        if len(hits) != 1:
            return None
        cid, name, phone, _ = hits[0]
        return Identity(customer_id=cid, full_name=name, phone=phone)

    def _my_appts(self) -> list[tuple]:
        return self.conn.execute(
            "SELECT a.id, s.starts_at, d.name, a.treatment, a.status::text, s.id FROM appointments a"
            " JOIN slots s ON s.id = a.slot_id JOIN dentists d ON d.id = s.dentist_id"
            " WHERE a.customer_id = %s AND a.firm_id = %s AND a.status IN ('booked', 'confirmed')"
            " AND s.starts_at >= %s ORDER BY s.starts_at",
            (self.identity.customer_id, self.firm_id, self.now())).fetchall()

    def tool_my_appointments(self) -> dict:
        out = []
        for i, (aid, starts, dname, tr, status, _) in enumerate(self._my_appts(), 1):
            local = starts.astimezone(self.tz)
            out.append({"appointment": f"A{i}", "when": f"{spoken_date(local.date())} at {spoken_time(local)}",
                        "starts_at": local.isoformat(), "dentist": dname, "treatment": tr,
                        "status": "confirmed by the dentist" if status == "confirmed" else "requested, awaiting the dentist"})
        return {"appointments": out} if out else {"appointments": [], "note": "no upcoming appointments"}

    def _appt(self, code: str) -> tuple | None:
        m = re.fullmatch(r"A(\d+)", (code or "").strip().upper())
        appts = self._my_appts()
        if not m or not 1 <= int(m[1]) <= len(appts):
            return None
        return appts[int(m[1]) - 1]

    # --------------------------------------------------------------- actions
    def tool_book(self, slot: str, treatment: str) -> dict:
        s = self._slot(slot)
        if s is None:
            return {"error": "unknown_slot_call_find_slots_first"}
        if s[3] != "free":
            return {"error": "slot_taken_find_another"}
        tr = self._treatment(treatment)
        if tr is None:
            return {"error": "unknown_treatment", "treatments": list(TREATMENTS)}
        local = s[1].astimezone(self.tz)
        rb = f"{tr.capitalize()} with {s[2]} on {spoken_date(local.date())} at {spoken_time(local)}. Shall I book it?"
        if self.lang == "hi":
            rb = f"{_hi_when(local)}, {_hi(s[2])} के साथ {_hi(tr)}। क्या मैं यह अपॉइंटमेंट बुक कर दूँ?"
        return self.propose("book", {"slot_id": s[0], "treatment": tr, "when": local.isoformat(), "dentist": s[2]}, rb)

    def tool_reschedule(self, appointment: str, slot: str) -> dict:
        a, s = self._appt(appointment), self._slot(slot)
        if a is None:
            return {"error": "unknown_appointment_call_my_appointments_first"}
        if s is None or s[3] != "free":
            return {"error": "unknown_or_taken_slot"}
        old, new = a[1].astimezone(self.tz), s[1].astimezone(self.tz)
        rb = (f"Move your {a[3]} from {spoken_date(old.date())} at {spoken_time(old)} to "
              f"{spoken_date(new.date())} at {spoken_time(new)} with {s[2]}. Shall I do that?")
        if self.lang == "hi":
            rb = f"आपका {_hi(a[3])} का अपॉइंटमेंट {_hi_when(old)} से बदलकर {_hi_when(new)}, {_hi(s[2])} के साथ। क्या मैं यह बदल दूँ?"
        return self.propose("reschedule", {"appointment_id": a[0], "old_slot_id": a[5], "slot_id": s[0],
                                           "treatment": a[3], "when": new.isoformat(), "dentist": s[2]}, rb)

    def tool_cancel(self, appointment: str) -> dict:
        a = self._appt(appointment)
        if a is None:
            return {"error": "unknown_appointment_call_my_appointments_first"}
        old = a[1].astimezone(self.tz)
        rb = f"Cancel your {a[3]} on {spoken_date(old.date())} at {spoken_time(old)}. Are you sure?"
        if self.lang == "hi":
            rb = f"{_hi_when(old)} वाला आपका {_hi(a[3])} का अपॉइंटमेंट कैंसल करना है। क्या मैं कैंसल कर दूँ?"
        return self.propose("cancel", {"appointment_id": a[0], "slot_id": a[5], "treatment": a[3],
                                       "when": old.isoformat()}, rb)

    # ---------------------------------------------------------------- card
    def card_rows(self, action: PendingAction) -> dict[str, str]:
        p = action.payload
        when = datetime.fromisoformat(p["when"])
        rows = {"Treatment": p["treatment"].capitalize(), "Date": spoken_date(when.date()), "Time": spoken_time(when)}
        return rows | ({"Dentist": p["dentist"]} if p.get("dentist") else {})

    def card_ref(self, kind: str, record: dict) -> str | None:
        return f"GD-{record['appointment_id']}"

    def draft_from(self, name: str, args: dict, out: dict) -> None:
        if name == "find_slots" and out.get("slots"):
            slots = out["slots"]
            days, people = {s["starts_at"][:10] for s in slots}, {s["dentist"] for s in slots}
            part = (args.get("part_of_day") or "").lower()
            self.card.add(Date=spoken_date(date.fromisoformat(days.pop())) if len(days) == 1 else None,
                          Time=part if part in _PART else None,
                          Dentist=people.pop() if args.get("dentist") and len(people) == 1 else None)
        elif name == "book" and self.pending is None:
            s = self._slot(str(args.get("slot") or ""))
            tr = self._treatment(str(args.get("treatment") or ""))
            local = s[1].astimezone(self.tz) if s else None
            self.card.add(Treatment=tr.capitalize() if tr else None, Date=spoken_date(local.date()) if s else None,
                          Time=spoken_time(local) if s else None, Dentist=s[2] if s else None)

    def commit(self, action: PendingAction, conn: psycopg.Connection, idem: str) -> dict:
        p, cid, now = action.payload, self.identity.customer_id, self.now()
        if action.kind in ("book", "reschedule"):
            got = conn.execute("UPDATE slots SET status = 'booked' WHERE id = %s AND firm_id = %s AND status = 'free'"
                               " RETURNING id", (p["slot_id"], self.firm_id)).fetchone()
            if got is None:
                raise ValueError("slot_taken")
            if action.kind == "reschedule":
                mine = conn.execute("UPDATE appointments SET status = 'cancelled', updated_at = %s WHERE id = %s"
                                    " AND customer_id = %s AND firm_id = %s RETURNING id",
                                    (now, p["appointment_id"], cid, self.firm_id)).fetchone()
                if mine is None:
                    raise ValueError("not_your_appointment")
                conn.execute("UPDATE slots SET status = 'free' WHERE id = %s", (p["old_slot_id"],))
            aid = conn.execute(
                "INSERT INTO appointments (firm_id, customer_id, slot_id, treatment, call_id, idempotency_key,"
                " created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (self.firm_id, cid, p["slot_id"], p["treatment"], self.session.call_id, idem, now, now)).fetchone()[0]
            ev = "appointment.booked" if action.kind == "book" else "appointment.rescheduled"
        else:
            mine = conn.execute("UPDATE appointments SET status = 'cancelled', updated_at = %s WHERE id = %s"
                                " AND customer_id = %s AND firm_id = %s RETURNING id",
                                (now, p["appointment_id"], cid, self.firm_id)).fetchone()
            if mine is None:
                raise ValueError("not_your_appointment")
            conn.execute("UPDATE slots SET status = 'free' WHERE id = %s", (p["slot_id"],))
            aid, ev = p["appointment_id"], "appointment.cancelled"
        return {"event": ev, "record": {"appointment_id": aid, "patient": self.identity.full_name,
                                        "treatment": p["treatment"], "when": p["when"],
                                        "dentist": p.get("dentist")}}

    def confirmation_text(self, action: PendingAction, record: dict) -> str:
        r = record["record"]
        when = datetime.fromisoformat(r["when"])
        if self.lang == "hi":
            if action.kind == "cancel":
                return f"हो गया, {_hi_when(when)} वाला आपका अपॉइंटमेंट कैंसल कर दिया है।"
            return (f"हो गया! आपका अपॉइंटमेंट {_hi_when(when)}, {_hi(r['dentist'])} के साथ {'बुक हो गया है' if action.kind == 'book' else 'बदल दिया है'}। "
                    "क्लिनिक जल्दी ही इसे कन्फर्म करेगा।")
        if action.kind == "cancel":
            return f"Done, your appointment on {spoken_date(when.date())} is cancelled."
        verb = "booked" if action.kind == "book" else "moved"
        return (f"All set! You're {verb} for {spoken_date(when.date())} at {spoken_time(when)} with {r['dentist']}. "
                "The clinic will confirm it shortly.")

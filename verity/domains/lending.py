"""Pankh Finance (Kiran): reminder calls about one EMI. The call is about the borrower the server dialled; no tool takes a
name, a number or a loan, so nobody else's account can be asked for.

What a call can record, each only after a code-written read-back and an explicit yes: a payment link "sent by SMS"
(simulated), a promise to pay (never a payment), a call back inside permitted hours.
"""

from __future__ import annotations

import re
import secrets
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg

from verity import hindi
from verity.domains.base import Domain, Identity, PendingAction, fn_schema, rupees, spoken_date, spoken_time
from verity.leakcheck import Account

# RBI, 12 August 2022 (RBI/2022-23/108): no recovery calls before 8:00 a.m. and after 7:00 p.m.
OPENS, CLOSES = time(8, 0), time(19, 0)
HELPLINE = "Tele-MANAS mental health helpline: 14416"
MAX_PROMISE_DAYS = 31
PRODUCTS = {"Personal loan": "पर्सनल लोन", "Two-wheeler loan": "टू-व्हीलर लोन", "Home appliance loan": "होम अप्लायंस लोन", "Gold loan": "गोल्ड लोन"}

_DAYS = [("monday", "somvar", "सोमवार"), ("tuesday", "mangalvar", "मंगलवार"), ("wednesday", "budhvar", "बुधवार"), ("thursday", "guruvar", "गुरुवार"),
         ("friday", "shukravar", "शुक्रवार"), ("saturday", "shanivar", "शनिवार"), ("sunday", "ravivar", "रविवार")]
_MONTHS = "january february march april may june july august september october november december".split()
_CLOCK = re.compile(r"(?<![\d/-])([01]?\d|2[0-3])(?::([0-5]\d))?\s*(a\.?\s?m\b\.?|p\.?\s?m\b\.?|o'?clock|baje|बजे)", re.I)
_CLOCK_BARE = re.compile(r"\b(?:at|by|after|around|about)\s+(1[0-2]|[1-9])(?::([0-5]\d))?\b(?!\s*(?:days?|hours?|minutes?|mins?|st|nd|rd|th|%))|(?<![\d/-])([01]?\d|2[0-3]):([0-5]\d)\b", re.I)
_PARTS = [(re.compile(r"\bmorning\b|\bsubah\b|सुबह", re.I), 10), (re.compile(r"\bafternoon\b|\bdopahar\b|दोपहर", re.I), 14),
          (re.compile(r"\bevening\b|\bsh?aam\b|शाम", re.I), 17), (re.compile(r"\bnight\b|\btonight\b|\braat\b|रात", re.I), 21)]
_IN = re.compile(r"\b(?:in|after)\s+(an?|half\s+an|\d+)\s*(hours?|hrs?|minutes?|mins?)\b|(\d+|एक|ek)\s*(ghante|घंटे|मिनट|minute)\s*(?:baad|बाद|mein|में)", re.I)


def permitted(now: datetime, tz: str) -> bool:
    """Whether a reminder call may be made at this moment, by the borrower's own clock."""
    return OPENS <= now.astimezone(ZoneInfo(tz)).time() < CLOSES


def parse_day(text: str, today: date) -> date | None:
    """The day someone named, in English or Hindi. None when no day was named."""
    t = hindi.normalise(text or "").lower()
    if m := re.search(r"(\d{4})-(\d{2})-(\d{2})", t):
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    if re.search(r"\bday\s+after\s+tomorrow\b|\bparso\w*\b|परसों", t):
        return today + timedelta(days=2)
    if re.search(r"\btomorrow\b|\bkal\b|कल", t):
        return today + timedelta(days=1)
    if re.search(r"\b(?:today|tonight|this\s+(?:evening|afternoon|morning)|aaj)\b|आज", t):
        return today
    for i, names in enumerate(_DAYS):
        if any(re.search(rf"(?<!\w){n}", t) for n in names):
            return today + timedelta(days=(i - today.weekday()) % 7 or 7)
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({'|'.join(_MONTHS)})\b", t)
    n = re.search(rf"\b({'|'.join(_MONTHS)})\s+(\d{{1,2}})\b", t)
    try:
        if m or n:
            d, mon = (int(m[1]), m[2]) if m else (int(n[2]), n[1])
            out = date(today.year, _MONTHS.index(mon) + 1, d)
            return out if out >= today else out.replace(year=today.year + 1)
        if m := re.search(r"\b(\d{1,2})(?:st|nd|rd|th)\b|(\d{1,2})\s*(?:tareekh|tarikh|तारीख)", t):
            d = int(m[1] or m[2])
            out = today.replace(day=d)
            if out < today:
                out = (today.replace(day=1) + timedelta(days=32)).replace(day=d)
            return out
    except ValueError:
        return None
    return None


def parse_when(text: str, now: datetime) -> datetime | None:
    """The moment someone asked to be called ("tomorrow at 5", "kal shaam 5 baje", "in an hour"). None: no time given.
    `now` is in the borrower's time zone."""
    t = hindi.normalise(text or "").lower()
    if m := re.search(r"\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}", t):
        return datetime.fromisoformat(m[0].replace("t", " ")).replace(tzinfo=now.tzinfo)
    if m := _IN.search(t):
        n, unit = (m[1], m[2]) if m[1] else (m[3], m[4])
        n = 0.5 if n.startswith("half") else 1 if n in ("a", "an", "ek", "एक") else int(n)
        minutes = n * (60 if re.match(r"h|ghant|घंट", unit) else 1)
        return (now + timedelta(minutes=minutes)).replace(second=0, microsecond=0)
    part = next((h for rx, h in _PARTS if rx.search(t)), None)
    hour = minute = None
    if m := _CLOCK.search(t):
        hour, minute, mark = int(m[1]), int(m[2] or 0), m[3]
        if mark.startswith("p") and hour < 12:
            hour += 12
        elif mark.startswith("a"):
            hour %= 12
        elif not mark.startswith("p"):
            hour = _by_part(hour, part)
    elif m := _CLOCK_BARE.search(t):
        hour, minute = int(m[1] or m[3]), int(m[2] or m[4] or 0)
        hour = _by_part(hour, part) if m[1] or hour < 12 and m[3][0] != "0" else hour
    elif part is not None:
        hour, minute = part, 0
    if hour is None:
        return None
    day = parse_day(text, now.date())
    out = datetime.combine(day or now.date(), time(hour, minute), now.tzinfo)
    return out + timedelta(days=1) if day is None and out <= now else out


def _by_part(hour: int, part: int | None) -> int:
    if hour >= 12:
        return hour
    if part is None:
        return hour + 12 if 1 <= hour <= 7 else hour          # "at 5" is 5 p.m.; "at 9" is 9 a.m.
    return hour if part == 10 else hour + 12


def _hi_when(t: datetime) -> str:
    return f"{hindi.spoken_date(t.date())} को {hindi.spoken_time(t)}"


class LendingDomain(Domain):
    KIND = "lender"
    FACTORS = ["dob", "loan_last4"]
    VERIFY_TOOLS = {"my_emi", "send_payment_link", "promise_to_pay"}

    loan_id: int | None = None
    cannot_pay = False               # the caller said so: nothing that asks for money any more
    offers = False                   # ... unless their own latest words offer it

    def dial(self, loan_id: int) -> None:
        """Bind the call to one loan, once, before the greeting."""
        if self.loan_id is not None:
            raise RuntimeError("this call already has a borrower")
        self.loan_id = loan_id
        row = self.conn.execute(
            "SELECT l.customer_id, c.full_name, c.phone, c.dob, l.loan_no, l.product, l.emi_paise, l.due_date, l.timezone FROM loans l"
            " JOIN customers c ON c.id = l.customer_id WHERE l.id = %s AND l.firm_id = %s", (loan_id, self.firm_id)).fetchone()
        self._customer_id, self._full_name, self._phone, self._dob, loan_no, product, emi, due, self.timezone = row
        self.account = Account(product, emi, due, loan_no)

    @property
    def first_name(self) -> str:
        return self._full_name.split()[0]

    # ---------------------------------------------------------------- facts
    def public_facts(self) -> str:
        return "Calls are made between 8 a.m. and 7 p.m. only. Payment is by a link sent by SMS; card, UPI or PIN details are never taken on a call."

    def public_text(self) -> list[str]:
        return [self.public_facts(), HELPLINE, "Emergency: 112", "EMI UPI SMS GPay PhonePe Paytm NEFT IMPS netbanking bank account link loan salary"]

    def tool_schemas(self) -> list[dict]:
        return [
            fn_schema("my_emi", "The borrower's own EMI: amount, due date, whether the payment system has confirmed it, any promise already noted."),
            fn_schema("send_payment_link", "The borrower wants to pay now: prepares a payment link by SMS. Read back first; nothing is sent until they say yes."),
            fn_schema("promise_to_pay", "The borrower names a day they will pay. Prepares a read-back; nothing is saved until they say yes.",
                      {"date": {"type": "string", "description": "The day as YYYY-MM-DD"},
                       "amount_rupees": {"type": "integer", "description": "Only if they named a smaller amount than the EMI"}}, ["date"]),
            fn_schema("report_cannot_pay", "The borrower cannot pay, is in difficulty, or disputes the loan. Passes them to a trained colleague and pauses the calls. "
                                           "Never ask for money after this.",
                      {"kind": {"type": "string", "enum": ["hardship", "dispute"]}}, ["kind"]),
            fn_schema("schedule_callback", "Call the borrower again at a time they choose (8 a.m. to 7 p.m.). Read back first.",
                      {"when": {"type": "string", "description": "Day and time as YYYY-MM-DD HH:MM"}}, ["when"]),
            fn_schema("stop_calls", "The borrower does not want these calls any more."),
        ]

    # --------------------------------------------------------- verification
    def lookup(self, factors: dict[str, str]) -> Identity | None:
        """Only the person this call was made to. Someone else on the same phone, with their own correct details, does not match."""
        if self.loan_id is None or self._dob is None:
            return None
        if self._dob.isoformat() != factors["dob"] or self.account.loan_no[-4:] != factors["loan_last4"]:
            return None
        return Identity(customer_id=self._customer_id, full_name=self._full_name, phone=self._phone)

    # ---------------------------------------------------------------- reading
    def _state(self) -> tuple[str, date | None, int | None, str | None]:
        status = self.conn.execute("SELECT status FROM loans WHERE id = %s", (self.loan_id,)).fetchone()[0]
        p = self.conn.execute("SELECT promised_for, amount_paise FROM promises_to_pay WHERE loan_id = %s AND NOT cleared ORDER BY id DESC LIMIT 1", (self.loan_id,)).fetchone()
        link = self.conn.execute("SELECT status FROM payment_links WHERE loan_id = %s AND NOT cleared ORDER BY id DESC LIMIT 1", (self.loan_id,)).fetchone()
        return status, *(p or (None, None)), link[0] if link else None

    def tool_my_emi(self) -> dict:
        status, day, amount, link = self._state()
        a, today = self.account, self._now().date()
        out = {"product": a.product, "emi_paise": a.emi_paise, "emi": rupees(a.emi_paise // 100), "due_date": a.due_date.isoformat(), "due": spoken_date(a.due_date),
               "days_late": max(0, (today - a.due_date).days) if status == "due" else 0,
               "status": "paid, confirmed by the payment system" if status == "paid" else "not paid yet"}
        if day and status == "due":
            out["promise"] = {"date": day.isoformat(), "when": spoken_date(day), "amount_paise": amount}
        if link and status == "due":
            out["payment_link"] = "sent, no payment received yet"
        return out

    def account_line(self) -> str:
        """The first thing said about the account, written by code, right after verification."""
        a, status = self.account, self._state()[0]
        amount, late = rupees(a.emi_paise // 100), a.due_date < self._now().date()
        if self.lang == "hi":
            product = PRODUCTS.get(a.product, "लोन")
            if status == "paid":
                return f"धन्यवाद। आपके {product} की इस महीने की किस्त मिल चुकी है, इसलिए अभी कुछ करना नहीं है।"
            return (f"धन्यवाद। आपके {product} की {amount[1:]} रुपये की किस्त की तारीख {hindi.spoken_date(a.due_date)} {'थी' if late else 'है'}। "
                    "आप अभी भुगतान करना चाहेंगे, या बताएँगे कि कौन सा दिन ठीक रहेगा?")
        if status == "paid":
            return f"Thank you, {self.first_name}. This month's EMI on your {a.product.lower()} has been received, so there's nothing to do."
        return (f"Thank you, {self.first_name}. Your {a.product.lower()} EMI of {amount} {'was' if late else 'is'} due on {spoken_date(a.due_date)}. "
                "Would you like to pay now, or tell me a day that works for you?")

    def _now(self) -> datetime:
        return self.now().astimezone(ZoneInfo(self.timezone))

    # --------------------------------------------------------------- actions
    def _hands_off(self) -> dict | None:
        if self.cannot_pay and not self.offers:
            return {"error": "caller_cannot_pay", "note": "Do not ask for money. A trained colleague will call them."}
        if self._state()[0] == "paid":
            return {"error": "already_paid"}
        return None

    def tool_send_payment_link(self) -> dict:
        if stop := self._hands_off():
            return stop
        amount = rupees(self.account.emi_paise // 100)
        rb = f"A payment link for {amount} by SMS, to the number I called. Shall I send it?"
        if self.lang == "hi":
            rb = f"{amount[1:]} रुपये का पेमेंट लिंक, SMS से इसी नंबर पर। क्या मैं भेज दूँ?"
        return self.propose("send_payment_link", {"amount_paise": self.account.emi_paise}, rb)

    def tool_promise_to_pay(self, date: str, amount_rupees: int | None = None) -> dict:
        if stop := self._hands_off():
            return stop
        today, emi = self._now().date(), self.account.emi_paise // 100
        day = parse_day(str(date), today)
        if day is None:
            return {"error": "which_day", "note": "Ask which day they mean."}
        if not today <= day <= today + timedelta(days=MAX_PROMISE_DAYS):
            return {"error": "day_not_possible", "note": "Only a day within the next month can be noted. Otherwise offer a call from a colleague."}
        amount = int(amount_rupees or emi)
        if not 1 <= amount <= emi:
            return {"error": "amount_not_possible", "note": "The amount can be the EMI or less."}
        rb = f"You'll pay {rupees(amount)} on {spoken_date(day)}. Shall I note that down?"
        if self.lang == "hi":
            rb = f"आप {hindi.spoken_date(day)} को {amount:,} रुपये देंगे। क्या मैं यह नोट कर लूँ?"
        return self.propose("promise_to_pay", {"date": day.isoformat(), "amount_paise": amount * 100}, rb)

    def tool_schedule_callback(self, when: str) -> dict:
        t = parse_when(str(when), self._now())
        if t is None:
            return {"error": "what_time", "note": "Ask what day and time suits them, between 8 a.m. and 7 p.m."}
        if not permitted(t, self.timezone):
            return {"error": "outside_permitted_hours", "note": "Calls are only allowed between 8 a.m. and 7 p.m. Ask for another time."}
        if not self._now() < t <= self._now() + timedelta(days=MAX_PROMISE_DAYS):
            return {"error": "time_not_possible"}
        rb = f"I'll call you again at {spoken_time(t)} on {spoken_date(t.date())}. Is that right?"
        if self.lang == "hi":
            rb = f"मैं आपको {_hi_when(t)} दोबारा कॉल करूँगी। क्या यह ठीक है?"
        return self.propose("schedule_callback", {"when": t.isoformat()}, rb)

    def tool_report_cannot_pay(self, kind: str = "hardship") -> dict:
        return {"done": True}                    # the engine makes the ticket and pauses the reminders

    def tool_stop_calls(self) -> dict:
        return {"done": True}                    # the engine records it

    # ---------------------------------------------------------------- card
    def card_rows(self, action: PendingAction) -> dict[str, str]:
        p = action.payload
        if action.kind == "schedule_callback":
            t = datetime.fromisoformat(p["when"])
            return {"Day": spoken_date(t.date()), "Time": spoken_time(t)}
        rows = {"Amount": rupees(p["amount_paise"] // 100)}
        if action.kind == "promise_to_pay":
            rows["Day"] = spoken_date(date.fromisoformat(p["date"]))
        else:
            rows["Sent to"] = "The number Kiran called, by SMS (simulated)"
        return rows

    def card_ref(self, kind: str, record: dict) -> str | None:
        return f"PTP-{record['promise_id']}" if kind == "promise_to_pay" else None

    def commit(self, action: PendingAction, conn: psycopg.Connection, idem: str) -> dict:
        p, now, call = action.payload, self.now(), self.session.call_id
        if action.kind == "schedule_callback":
            conn.execute("UPDATE collection_calls SET callback_at = %s WHERE call_id = %s", (datetime.fromisoformat(p["when"]), call))
            return {"event": "callback.scheduled", "record": {"when": p["when"]}}
        if self.identity is None:
            raise ValueError("not_verified")
        if action.kind == "promise_to_pay":
            pid = conn.execute("INSERT INTO promises_to_pay (firm_id, loan_id, amount_paise, promised_for, call_id, idempotency_key, created_at)"
                               " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                               (self.firm_id, self.loan_id, p["amount_paise"], p["date"], call, idem, now)).fetchone()[0]
            return {"event": "promise_to_pay.recorded", "record": {"promise_id": pid, "loan_id": self.loan_id, "amount_paise": p["amount_paise"], "date": p["date"]}}
        if action.kind == "send_payment_link":
            lid = conn.execute("INSERT INTO payment_links (firm_id, loan_id, token, amount_paise, call_id, idempotency_key, created_at)"
                               " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                               (self.firm_id, self.loan_id, secrets.token_hex(16), p["amount_paise"], call, idem, now)).fetchone()[0]
            return {"event": "payment_link.sent", "record": {"payment_link_id": lid, "loan_id": self.loan_id, "amount_paise": p["amount_paise"]}}
        raise ValueError(f"unknown action {action.kind}")

    def confirmation_text(self, action: PendingAction, record: dict) -> str:
        p, hi = action.payload, self.lang == "hi"
        if action.kind == "schedule_callback":
            t = datetime.fromisoformat(p["when"])
            return f"ठीक है, मैं {_hi_when(t)} कॉल करूँगी। धन्यवाद।" if hi else f"Done. I'll call again at {spoken_time(t)} on {spoken_date(t.date())}. Thank you."
        amount = p["amount_paise"] // 100
        if action.kind == "promise_to_pay":
            d = date.fromisoformat(p["date"])
            return (f"धन्यवाद। मैंने {hindi.spoken_date(d)} के लिए {amount:,} रुपये नोट कर लिए हैं। पैसे मिलने पर ही इसे भुगतान माना जाएगा।" if hi else
                    f"Thank you. I've noted {rupees(amount)} for {spoken_date(d)}. It counts as paid only once the money arrives.")
        return ("लिंक भेज दिया है। पैसे मिलते ही पेमेंट सिस्टम इसकी पुष्टि करेगा। मैं कॉल पर कार्ड या UPI की जानकारी कभी नहीं लेती।" if hi else
                "I've sent the link. The payment system will confirm it once the money arrives. I never take card or UPI details on a call.")

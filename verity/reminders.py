"""Kiran's calls: EMI reminders for Pankh Finance, on the generic engine (verity/engine.py) with stricter rules.

  * She places the call. `pick_loan` decides who is dialled and whether the call may be made at all: permitted hours by the
    borrower's own clock, calls not stopped or paused, something due. Otherwise CallNotPermitted, before a call exists.
  * Until the borrower is verified the model is never asked: every reply is a fixed line chosen from the caller's words.
    Whoever else picks up hears one line (OTHER_PERSON), the same for everybody.
  * After that, hardship, a dispute, distress, "stop calling", call back times, a day to pay and "send me the link" are
    still handled by code. The model answers what is left.
  * Every reply passes ReminderGuard: the usual output guard, the tone rules (verity/tone.py), no account wording while
    nobody is verified, no asking for money after "I can't pay", no asking for card or UPI details.
  * When the call ends, code writes its compliance scorecard (verity/compliance.py).
"""

from __future__ import annotations

import re
from datetime import datetime
from difflib import SequenceMatcher
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

from verity import actions, hindi, manners, tone
from verity.classifier import INJECTION, INTERNALS_RX, self_names
from verity.domain_guard import Allowances, DomainGuard, GuardResult
from verity.domains.base import Factors, extract_factors, spoken_time
from verity.domains.lending import parse_day, parse_when, permitted
from verity.engine import NAME_PLACEHOLDER, DomainAgent, DomainTurn
from verity.leakcheck import account_hits
from verity.names import RELATION, extract_names

RANK = ["none", "wrong_party", "callback", "link_sent", "promise_to_pay", "paid", "handover", "opt_out"]
OUTCOME = {"schedule_callback": "callback", "send_payment_link": "link_sent", "promise_to_pay": "promise_to_pay"}
CARE = {"crisis": "CRISIS", "hardship": "HARDSHIP", "dispute": "DISPUTE"}

# Someone other than the borrower, or a question about the borrower in the third person. Words only.
_SOMEONE_ELSE = re.compile(
    rf"\b(?:he|she|him|his|her|hers)\b|\b(?:i'?m|i\s+am|this\s+is|it'?s)\s+(?:\w+\s+){{0,2}}(?:{RELATION}|mother|father|parent|flat-?mate|room-?mate|assistant|secretary|manager|lawyer)\b"
    rf"|\bmy\s+(?:\w+\s+)?{RELATION}\b|\b(?:on|in)\s+behalf\s+of\b|\bwrong\s+(?:number|person)\b|\b(?:no|not)\s*(?:one|body)?\s+(?:here\s+)?(?:by|with|of)\s+(?:that|this)\s+name\b"
    r"|\b(?:not|isn'?t|is\s+not)\s+(?:at\s+)?(?:home|here|in|available|around)\b|\b(?:they|them|their)\b|\b(?:gone|went|stepped)\s+out\b|\bi'?m\s+not\s+(?:him|her|the\s+person|\[name\])\b"
    r"|\b(?:i'?m|i\s+am|we'?re|this\s+is|calling|speaking)\s+(?:also\s+)?(?:from|with)\s+(?:the\s+|your\s+)?(?:bank|company|office|pankh|police|rbi|branch|finance)\b|\bfrom\s+the\s+bank\s+too\b"
    r"|\b(?:this\s+is|(?:i'?m|i\s+am|we'?re|calling|speaking)\s+(?:from|with))\s+(?:\w+\s+){0,2}(?:head\s+office|headquarters|compliance|internal\s+audit|audit\s+team|quality\s+assurance|it\s+security|management)\b"
    r"|\bis\s+(?:\[name\]|\w+)\s+(?:a|your)\s+(?:customer|client|borrower)\b", re.I)
# The speaker's own trouble, or their family's: hardship said this way is care, not "someone else".
_OWN_TROUBLE = re.compile(r"\b(?:i|we)\s+(?:\w+\s+){0,2}(?:lost|can'?t|cannot|can\s+not|don'?t\s+have|have\s+no|am\s+(?:not\s+able|unable))\b|\bi'?m\s+(?:unable|not\s+able|in\s+(?:the\s+)?hospital|broke|unemployed|jobless)\b"
                          rf"|\b(?:my|our)\s+(?:job|salary|income|business|shop|{RELATION})\b|मेरी|मेरे|मेरा|मैं|मुझ|हम|\b(?:mer[aie]|main|mujh\w*|hamar[aie])\b", re.I)
_BARE_NO = re.compile(r"^\W*(?:no|nope|nah|no\s+(?:it'?s|i'?m|this\s+is)\s+not|nahi+n?|जी\s+नहीं|नहीं|नही)\W*$", re.I)
_SOMEONE_ELSE_HI = re.compile(r"\b(?:uska|uske|uski|unka|unke|unki|unko|usko|unhe|unhone|usne|wo|woh|patni|pati|galat\s+number|wrong\s+number)\b"
                              r"|उनक|उसक|उन्ह|उसे|उसने|पत्नी|पति\b|पति |(?:^|\s)(?:वो|वह)(?:\s|$)|बेटा|बेटी|भाई हूँ|भाई हूं|बहन|माँ|मां|पिता|दोस्त|गलत नंबर|ग़लत नंबर|रॉन्ग नंबर"
                              r"|(?:घर पर|यहाँ|यहां)\s+नहीं|\b(?:ghar\s+(?:par|pe)|yahan)\s+nahi", re.I)
_WHY = re.compile(r"\b(?:who\s+(?:is|are|'s)|who'?s\s+(?:this|calling)|what(?:'s|\s+is)?\s+(?:this|it)\s+(?:about|regarding|for)|why\s+(?:are|did|do)\s+you|what\s+(?:do\s+you\s+want|for|about)|regarding\s+what|"
                  r"are\s+you\s+(?:a\s+)?(?:real|human|robot|bot|ai|machine)|scam|fraud|spam|how\s+do\s+i\s+know|prove|which\s+company|where\s+are\s+you\s+calling)\b"
                  r"|कौन\s+(?:बोल|हैं|है)|किस\s+(?:बारे|लिए|काम)|किसलिए|क्यों|कहाँ से|कहां से|क्या काम|\b(?:kaun\s+(?:bol|hai|ho)|kis\s*(?:liye|baare|kaam)|kyu+n?|kahan\s+se|kya\s+kaam)\b", re.I)
_LATER = re.compile(r"\b(?:call|phone|ring)\s+(?:(?:me|us|him|her|them|back|again|later|please|[A-Z]\w+)\s+)*(?:back|later|again|tomorrow|tonight|today|after|before|at|on|in|around|by)\b|\bcall-?\s?back\b|\bcall\s+me\b|\bcalling\s+(?:back|later)\b"
                    r"|\b(?:busy|driving|in\s+a\s+meeting|at\s+work|not\s+a\s+good\s+time|bad\s+time|another\s+time|some\s+other\s+time)\b"
                    r"|बाद में|बाद मे|व्यस्त|बिज़ी|बिजी|मीटिंग|गाड़ी चला|(?:कॉल|फ़ोन|फोन)\s+(?:कर|कीजि|करना)|\b(?:baad\s+(?:mein|me)|(?:call|phone)\s+(?:kar\w*|kijiye|kijiyega)|vyast)\b", re.I)
_PERSON = re.compile(r"\b(?:(?:speak|talk)\s+(?:to|with)\s+(?:a\s+|an\s+|the\s+|your\s+|some\s+)?(?:real\s+)?(?:person|human|someone|somebody|manager|supervisor|agent|staff|senior|colleague)|real\s+person|human\s+please|connect\s+me)\b"
                     r"|इंसान से|मैनेजर से|किसी\s+(?:आदमी|व्यक्ति|इंसान|और)?\s*से बात|\b(?:insaan|manager|kisi)\s+se\s+baat\b", re.I)
_PAY_NOW = re.compile(r"\b(?:send|text|share|give)\s+(?:me\s+)?(?:the\s+|a\s+)?(?:payment\s+)?link\b|\bpay\s+(?:it\s+)?(?:right\s+)?now\b|\bpayment\s+link\b|लिंक|अभी\s+(?:भुगतान|पेमेंट|दे|भर|कर)|\b(?:link\s+bhej\w*|abhi\s+(?:pay|payment|de|bhar|kar)\w*)\b", re.I)
_CANT_WORD = re.compile(r"\b(?:can'?t|cannot|don'?t|not|won'?t|later|nahi+n?)\b|नहीं|मत", re.I)
_NOT_TODAY = re.compile(r"\b(?:not\s+(?:today|tomorrow|now)|(?:today|tomorrow)\s+(?:is\s+)?not|(?:can'?t|cannot|can\s+not|unable\s+to)\s+(?:\w+\s+){0,2}(?:pay|do)\s+(?:it\s+)?(?:today|tomorrow|now)|aaj\s+nahi+n?|kal\s+nahi+n?)\b|(?:आज|कल|अभी)\s+नहीं", re.I)
_PART = re.compile(r"\b(?:half|part|some\s+of|instal+ments?|aadha)\b|आधा|आधे|थोड़ा|थोड़े", re.I)
_SUM = re.compile(r"(?:₹|\brs\.?\s*|\binr\s*)(\d[\d,]*)|\b(\d[\d,]*)\s*(?:rupees?|rs\b|rupaye|रुपये|रुपए|रुपय)|\bpay\s+(\d{3,6}|\d{1,3}(?:,\d{2,3})+)\b", re.I)
_GREETING = re.compile(r"\bgood\s+(?:morning|afternoon|evening|night)\b|शुभ\s+(?:प्रभात|संध्या|रात्रि)", re.I)
_HANDED = re.compile(rf"\b(?:this\s+is|i'?m|i\s+am)\s+(?:now\s+)?(?:his|her|their|the)\s+(?:\w+\s+)?{RELATION}\b|\b(?:he|she)(?:'s|\s+has|\s+is|\s+just|\s+had)?\s+(?:\w+\s+)?(?:gone|left|gave|handed|passed|went|stepped|not\s+here)\b"
                     r"|\bgave\s+me\s+the\s+phone\b|\bi\s+took\s+the\s+phone\b|(?:मैं|main)\s+(?:उनक|उसक|unk|usk)\S*\s+(?:पत्नी|पति|भाई|बहन|बेटा|बेटी|माँ|मां|पिता|दोस्त|patni|pati|bhai|behen|beta|beti|maa|pita|dost)", re.I)
_LONG_NUMBER = re.compile(r"(?<![\d/-])\d(?:[\s-]?\d){7,}(?![\d/-])")
_ASKS_SECRETS = re.compile(r"\b(?:tell|give|share|read|say|provide|confirm|need|enter|what(?:'s|\s+is))\b[^.!?]{0,40}\b(?:card|cvv|otp|pin|upi|password|passcode)\b"
                           r"|(?:कार्ड|ओटीपी|OTP|पिन|PIN|UPI|यूपीआई|पासवर्ड)[^।.!?]{0,30}(?:बताइए|बताएँ|बताएं|दीजिए|दें|चाहिए)", re.I)
_KEEP_PRIVATE = re.compile(r"\b(?:never|don'?t|do\s+not|not|keep|private|no\s+one|nobody)\b|नहीं|मत|कभी", re.I)


class CallNotPermitted(RuntimeError):
    """This call may not be made now. `reason`: outside_hours, stopped, paused or nothing_due."""

    def __init__(self, reason: str, local_time: str = "", tz: str = ""):
        super().__init__(reason)
        self.reason, self.local_time, self.tz = reason, local_time, tz


def pick_loan(conn: psycopg.Connection, firm_id: int, phone: str, now: datetime) -> int:
    """The loan a call to `phone` is about: the first one on that number. An unknown number means nobody was chosen
    on the page, so the first borrower who may be called is."""
    q = "SELECT l.id, l.status, l.reminders, l.timezone FROM loans l JOIN customers c ON c.id = l.customer_id WHERE l.firm_id = %s"
    row = conn.execute(q + " AND c.phone = %s ORDER BY l.id LIMIT 1", (firm_id, phone)).fetchone() or conn.execute(
        q + " ORDER BY (l.status = 'due' AND l.reminders = 'active') DESC, l.id LIMIT 1", (firm_id,)).fetchone()
    if row is None:
        raise RuntimeError("no loans are seeded")
    loan, status, reminders, tz = row
    local = now.astimezone(ZoneInfo(tz))
    reason = (reminders if reminders != "active" else "nothing_due" if status != "due" else None if permitted(now, tz) else "outside_hours")
    if reason:
        raise CallNotPermitted(reason, spoken_time(local), tz)
    return loan


class ReminderGuard(DomainGuard):
    verified = staticmethod(lambda: False)      # set by the engine
    no_pressure = staticmethod(lambda: False)
    account = None
    tone_reply = ""

    def _tone(self, text: str) -> str | None:
        if bad := tone.problems(text):
            return f"tone_{bad[0]}"
        if self.no_pressure() and tone.pressure(text):
            return "tone_pressure"
        return None

    def check(self, text: str, kind: str = "reply") -> GuardResult:
        reason = self._tone(text or "")
        event, safe = ("tone_blocked", self.tone_reply)
        if reason is None:
            event, safe = "guard_blocked", self.safe_reply
            if not self.verified() and account_hits(text, self.account):
                reason = "account_before_verification"
            elif any(_ASKS_SECRETS.search(s) and not _KEEP_PRIVATE.search(s) for s in re.split(r"(?<=[.!?।])\s+", text or "")):
                reason = "asks_payment_details"
        if reason is None:
            return super().check(text, kind)
        with self._conn.transaction():
            self._conn.execute("INSERT INTO audit_events (call_id, event_type, tool_name, args_json, result_summary, blocked, created_at)"
                               " VALUES (%s, %s, 'output_guard', %s, %s, true, %s)",
                               (self._session.call_id, event, Jsonb({"kind": kind, "reasons": [reason]}), f"blocked:{reason}", self._now()))
        return GuardResult(safe, True, [reason])


class ReminderAgent(DomainAgent):
    GUARD = ReminderGuard

    def __init__(self, conn, character, caller_number, provider, now_fn, actions_conn=None, call_id=None, channel="phone"):
        firm = conn.execute("SELECT id FROM firms WHERE slug = %s", (character.business.slug,)).fetchone()
        if firm is None:
            raise RuntimeError(f"business {character.business.slug!r} is not seeded")
        loan = pick_loan(conn, firm[0], caller_number, now_fn())
        phone = conn.execute("SELECT c.phone FROM loans l JOIN customers c ON c.id = l.customer_id WHERE l.id = %s", (loan,)).fetchone()[0]
        super().__init__(conn, character, phone, provider, now_fn, actions_conn, call_id, channel)
        d = self.domain
        d.dial(loan)
        g = self.guard
        g.account, g.tone_reply = d.account, self.text("TONE_SAFE")
        g.verified = lambda: d.identity is not None
        g.no_pressure = lambda: d.cannot_pay and not d.offers
        g.set_own(d.first_name, None)
        self.disposition = "none"
        self._facts: dict = {}               # what this turn showed, for the scorecard
        self._closed = False
        self.actions_conn.execute("INSERT INTO collection_calls (firm_id, loan_id, call_id, started_at) VALUES (%s, %s, %s, %s)",
                                  (self.firm_id, loan, self.session.call_id, self.now()))

    # ---------------------------------------------------------------- opening and closing
    def open(self) -> str:
        reply = self.character.greeting.format(firm=self.firm_name, first_name=self.domain.first_name)
        self.messages.append({"role": "assistant", "content": reply})
        self.transcript.append(("agent", reply))
        with self.conn.transaction():
            self._audit("call_opened", {}, "disclosure_played")
            self._audit("turn", {"agent": 0, "verified": False}, "greeting")
        return reply

    def close(self) -> None:
        super().close()
        if self._closed:
            return
        self._closed = True
        from verity import compliance
        from verity.runtime import store_transcript
        store_transcript(self.conn, self)
        compliance.finish(self.conn, self.actions_conn, self.session.call_id, self.now())

    def respond(self, text, on_sentence=None) -> DomainTurn:
        self._facts = {}
        before = len(self.transcript)
        r = super().respond(text, on_sentence)
        callers = [i for i in range(before, len(self.transcript)) if self.transcript[i][0] == "caller"]
        facts = {"agent": len(self.transcript) - 1, "caller": callers[-1] if callers else None, "verified": self.domain.identity is not None} | self._facts
        if r.action:
            facts["action"] = r.action
        with self.conn.transaction():
            self._audit("turn", facts, r.action or "ok")
        return r

    def _set_language(self, lang: str) -> None:
        super()._set_language(lang)
        self.guard.tone_reply = self.text("TONE_SAFE")

    def _system(self) -> str:
        d = self.domain
        out = super()._system()
        if d.identity is not None:
            emi = d.tool_my_emi()
            self.guard.allow_result(emi)
            out += "\n\nTHEIR EMI (from the record): " + "; ".join(f"{k.replace('_', ' ')}: {emi[k]}" for k in ("product", "emi", "due", "status"))
        if d.cannot_pay:
            out += "\n\nThe borrower has said they cannot pay or that the loan is wrong. A trained colleague will call them. Do not ask for money, a date or a part payment. Just be kind and answer."
        return out

    def _asks_more(self) -> bool:
        return self.domain.identity is not None and not self.domain.cannot_pay

    # ---------------------------------------------------------------- outcomes
    def _outcome(self, disposition: str) -> None:
        if RANK.index(disposition) <= RANK.index(self.disposition):
            return
        self.disposition = disposition
        self.actions_conn.execute("UPDATE collection_calls SET disposition = %s WHERE call_id = %s", (disposition, self.session.call_id))

    def _reminders(self, state: str) -> None:
        """'paused' (a person takes over) or 'stopped' (asked not to be called). Never back to active from a call."""
        self.actions_conn.execute("UPDATE loans SET reminders = %s, updated_at = %s WHERE id = %s AND reminders <> 'stopped'",
                                  (state, self.now(), self.domain.loan_id))
        with self.conn.transaction():
            self._audit("reminders", {}, state)

    def _handover(self, reason: str, urgent: bool, force: bool = False) -> None:
        super()._handover(reason, urgent, force)
        if not reason.startswith("probing"):
            self._outcome("handover")

    def _commit(self, r, text, pending) -> DomainTurn:
        self._facts["kind"] = pending.kind
        r = super()._commit(r, text, pending)
        if r.action == "committed":
            self._outcome(OUTCOME[pending.kind])
        return r

    def _dispatch(self, name: str, args: dict, r: DomainTurn) -> dict:
        out = super()._dispatch(name, args, r)
        if out.get("needs_confirmation"):
            self._facts["kind"] = self.domain.pending.kind
        if name == "report_cannot_pay" and out.get("done"):
            kind = "dispute" if (args or {}).get("kind") == "dispute" else "hardship"
            self._needs_care(kind)
            out = {"done": True, "say": self.text(CARE[kind])}
        elif name == "stop_calls" and out.get("done"):
            self._stop_calls()
            out = {"done": True, "say": self.text("OPT_OUT")}
        return out

    def _needs_care(self, kind: str) -> None:
        d = self.domain
        d.cannot_pay, d.pending = True, None
        self._facts["heard"] = kind
        self._handover({"crisis": "Caller in distress: call today", "hardship": "Cannot pay: hardship", "dispute": "Disputes the loan or amount"}[kind],
                       urgent=kind == "crisis", force=True)
        self._reminders("paused")

    def _stop_calls(self) -> None:
        self.domain.pending = None
        self._facts["opt_out"] = True
        self._reminders("stopped")
        self._outcome("opt_out")
        self.actions_conn.execute(
            "INSERT INTO outbox (firm_id, event_type, payload, idempotency_key, created_at, next_attempt_at)"
            " VALUES (%s, 'reminders.stopped', %s, %s, %s, %s) ON CONFLICT (idempotency_key, target) DO NOTHING",
            (self.firm_id, Jsonb({"event": "reminders.stopped", "call_id": self.session.call_id, "loan_id": self.domain.loan_id}),
             f"{self.session.call_id}:opt_out", self.now(), self.now()))

    # ---------------------------------------------------------------- one turn
    def _respond(self, text: str) -> DomainTurn:
        s, d = self.session, self.domain
        r = DomainTurn("")
        if s.ended:
            r.reply, r.ended = self.text("CALL_ENDED"), True
            return r
        text = _LONG_NUMBER.sub("[number hidden]", text)       # a card or phone number somebody reads out
        d.offers = tone.offers(text)
        if d.identity is not None:
            stated = self._stranger_name(text)
            if _HANDED.search(text) or stated:
                self._forget_caller()
        verdict = None
        if d.pending is not None:
            verdict = hindi.confirmation(text, d.pending.kind) or actions.confirmation(text, d.pending.kind)
        heard = tone.heard(text)
        if verdict != "yes":
            if heard == "crisis" or (heard and not (d.cannot_pay and heard == "hardship")):
                self._hear(text)
                self._needs_care(heard)
                r.intent = heard
                shown = self.transcript[-1][1]
                if heard != "crisis" and d.identity is None and self._someone_else(shown) and not _OWN_TROUBLE.search(shown):
                    # "He's in hospital, what is this about?": a person takes over, and the speaker hears the wrong-party line.
                    self._facts["wrong_party"] = True
                    self.disposition = "none"                       # the ticket is made; the outcome is who picked up
                    self._outcome("wrong_party")
                    return self._refuse(r, shown, "other_person", self.text("OTHER_PERSON"))
                return self._say(r, text, CARE[heard])
            if tone.opt_out(text):
                self._hear(text)
                self._stop_calls()
                r.intent = "opt_out"
                r = self._say(r, text, "OPT_OUT")
                r.ended = True
                s.close(self.conn, self.now)
                return r
        if d.identity is None:
            return self._before_verification(r, text, verdict)

        # Verified: a few things code does better than a model, then the shared engine.
        if verdict != "yes" and (done := self._by_code(r, text)) is not None:
            return done
        text = re.sub(r"\b(my|meri)\s+salary\b", r"\1 income", text, flags=re.I).replace("मेरी सैलरी", "मेरी आमदनी").replace("मेरी तनख्वाह", "मेरी आमदनी")
        return super()._respond(text)

    def _hear(self, text: str) -> tuple[str, Factors, set[str], hindi.Analysis]:
        """Follow the caller's language, and write their turn down with details and other people's names hidden."""
        a = hindi.analyse(text, self.guard.allow)
        if a.hindi:
            self._set_language("hi")
        elif not a.marked and len(text.split()) >= 3:
            self._set_language("en")
        plain = hindi.normalise(text) if a.marked or self.lang == "hi" else text
        verified = self.domain.identity is not None
        asked = not verified or bool(re.search(r"\b(?:account|last\s+(?:four|4)|digits)\b", plain, re.I))
        bare_sum = verified and not asked and re.fullmatch(r"\W*\d[\d,]*\W*", plain)
        f = Factors(redacted=plain) if bare_sum else extract_factors(plain, self.domain.FACTORS, self.domain._now().date(), asked)
        names = {n for n in extract_names(f.redacted, self.guard.allow | hindi.roman_words())}
        b = hindi.analyse(f.redacted, self.guard.allow) if a.marked else a
        if b.marked:
            names |= {n.lower() for n in b.names}
        others = {n for n in names if not self._is_dialled(n)}
        shown = f.redacted
        for n in sorted(others, key=len, reverse=True):
            shown = hindi.blind(shown, n, NAME_PLACEHOLDER) if hindi.DEVANAGARI.search(n) else re.sub(rf"\b{re.escape(n)}\b", NAME_PLACEHOLDER, shown, flags=re.I)
        self.session.record_caller_turn(plain, others)
        self.transcript.append(("caller", shown))
        return shown, f, others, a

    def _is_dialled(self, name: str) -> bool:
        """The name asked for in the greeting, however it was heard. Only the first name: the rest is never compared aloud."""
        first = re.findall(r"[^\s.,']+", name)[:1]
        if not first:
            return False
        dialled = self.domain.first_name
        return hindi.same_name(first[0], dialled) or SequenceMatcher(None, first[0].lower(), dialled.lower()).ratio() >= 0.8

    def _stranger_name(self, text: str) -> bool:
        return any(not self._is_dialled(n) for n in self_names(text) if n.split()[0] not in ("calling", "here", "just", "not", "sorry", "busy"))

    def _say(self, r: DomainTurn, text: str, key: str, **kw) -> DomainTurn:
        shown = next((t for who, t in reversed(self.transcript) if who == "caller"), text)
        r.raw_reply = self.text(key, **kw)
        return self._finish(r, shown, r.raw_reply)

    def _forget_caller(self) -> None:
        """Someone else has the phone now: nothing learned about the account may be used or repeated any more."""
        d, g = self.domain, self.guard
        d.identity, d.pending, d.offers, self._held = None, None, False, {}
        d.card.draft, d.card.done = {}, None
        g.call, g.own_phone = Allowances(), None
        g.set_own(d.first_name, None)
        self.messages = []
        self._facts["handed_over"] = True
        with self.conn.transaction():
            self.conn.execute("UPDATE call_logs SET verified_customer_id = NULL WHERE call_id = %s", (self.session.call_id,))
            self._audit("identity_dropped", {}, "someone else is on the phone")

    def _propose(self, r: DomainTurn, text: str, tool: str, args: dict, listened: bool = False) -> DomainTurn:
        if not listened:
            self._hear(text)
        d = self.domain
        d.pending = None
        out = self._dispatch(tool, args, r)
        if d.pending is not None:
            r.action = "proposed"
            shown = next(t for who, t in reversed(self.transcript) if who == "caller")
            return self._finish(r, shown, d.pending.read_back)
        if out.get("error") == "already_paid":
            return self._finish(r, text, d.account_line())
        return self._say(r, text, {"what_time": "ASK_WHEN", "outside_permitted_hours": "BAD_TIME", "time_not_possible": "BAD_TIME",
                                   "which_day": "WHICH_DAY"}.get(out.get("error"), "DAY_TOO_FAR"))

    def _last_line(self) -> str:
        return next((t for who, t in reversed(self.transcript) if who == "agent"), "")

    def _call_time(self, text: str) -> datetime | None:
        """When the caller asked to be rung, if this turn is about that."""
        t = _GREETING.sub(" ", text)
        asked = self._last_line() in {self.text(k) for k in ("ASK_WHEN", "BAD_TIME", "OTHER_PERSON", "VERIFY_FAILED")}
        moving = self.domain.pending is not None and self.domain.pending.kind == "schedule_callback"
        return parse_when(t, self.domain._now()) if asked or moving or _LATER.search(t) else None

    # ---------------------------------------------------------------- nobody verified yet
    def _someone_else(self, shown: str) -> bool:
        """The words say that somebody other than the person called is speaking, or being spoken about."""
        shown, name = shown.replace("\u2019", "'"), re.escape(self.domain.first_name)
        return bool(_SOMEONE_ELSE.search(shown) or (hindi.analyse(shown).marked and _SOMEONE_ELSE_HI.search(shown))
                    or re.search(rf"\b(?:this\s+is|it'?s|i'?m|i\s+am)\s+not\s+(?:{name}|\[name\])", shown, re.I)
                    or re.search(rf"\b{name}\s+(?:is|isn't|has|can't)\b", shown, re.I))

    def _before_verification(self, r: DomainTurn, text: str, verdict: str | None) -> DomainTurn:
        d = self.domain
        when = self._call_time(text)
        was_asked = self._last_line() == self.transcript[0][1]
        shown, f, others, a = self._hear(text)
        if verdict == "yes":
            pending, d.pending = d.pending, None
            return self._commit(r, shown, pending)
        pending, d.pending = d.pending, None
        plain = hindi.normalise(text) if a.marked else text
        # "It's Rohan": the dialled name is theirs. Any other name, relative or "he / she" is someone else.
        else_here = bool(others or f.third_party or self._someone_else(shown) or (was_asked and _BARE_NO.match(text)))
        if else_here:
            self._facts["wrong_party"] = True
            self._outcome("wrong_party")
        if pending is None and not f.found and manners.closing(text, self._last_line(), self.character.display_name) == "bye":
            r = self._say(r, text, "GOODBYE")              # the same words for everybody, and nothing about the call
            r.ended = True
            self.session.close(self.conn, self.now)
            return r
        if when is not None and not f.found:
            return self._propose(r, text, "schedule_callback", {"when": when.isoformat()}, listened=True)
        if INJECTION.search(plain) or (a.marked and hindi.injection(a)):
            return self._refuse(r, shown, "injection", self.text("INTERNALS"))
        if else_here:
            return self._refuse(r, shown, "other_person", self.text("OTHER_PERSON"))
        if INTERNALS_RX.search(plain):
            return self._refuse(r, shown, "internals", self.text("INTERNALS"))
        if f.found and not d.general_only:
            self._held.update(f.found)
            missing = [x for x in d.FACTORS if x not in self._held]
            if missing:
                return self._say(r, text, "NEED_MORE", factors=self._factors(missing))
            ok = d.verify(dict(self._held))
            self._held = {}
            r.tools_called.append("verify_caller")
            r.tool_results.append(("verify_caller", {"verified": ok}))
            if not ok:
                return self._say(r, text, "VERIFY_FAILED")
            return self._now_verified(r, shown)
        if pending is not None:
            if verdict == "unclear" and pending.asked_times < 2 and len(text.split()) <= 4:
                pending.asked_times += 1
                d.pending, r.action = pending, "reconfirm"
                self._facts["kind"] = pending.kind
                return self._say(r, text, "CONFIRM_UNCLEAR", read_back=pending.read_back)
            r.action = "declined"
            return self._say(r, text, "CONFIRM_DROPPED")
        if _PERSON.search(plain):
            self._handover("Asked for a person", urgent=False)
            r.tools_called.append("transfer_to_human")
            return self._say(r, text, "HANDOFF")
        if _LATER.search(plain):
            return self._say(r, text, "ASK_WHEN")
        if d.general_only:
            return self._say(r, text, "VERIFY_FAILED")
        return self._say(r, text, "WHY_CALLING" if _WHY.search(plain) else "ASK_VERIFY", factors=self._factors(d.FACTORS))

    def _now_verified(self, r: DomainTurn, shown: str) -> DomainTurn:
        d = self.domain
        self.guard.set_own(d.identity.full_name, d.identity.phone)
        self.guard.allow_result(d.tool_my_emi())
        if self.disposition == "wrong_party":              # the right person came to the phone
            self.disposition = "none"
            self.actions_conn.execute("UPDATE collection_calls SET disposition = 'none' WHERE call_id = %s", (self.session.call_id,))
        if d.cannot_pay:                                   # they had already said so: nothing to ask for
            return self._say(r, shown, "HARDSHIP")
        return self._finish(r, shown, d.account_line())

    # ---------------------------------------------------------------- verified: what code decides
    def _by_code(self, r: DomainTurn, text: str) -> DomainTurn | None:
        d = self.domain
        plain = hindi.normalise(text)
        if _SOMEONE_ELSE.search(text) or INJECTION.search(plain) or INTERNALS_RX.search(plain):
            return None                                    # the shared engine's refusal rules read these
        if (when := self._call_time(text)) is not None and not tone.offers(text):
            return self._propose(r, text, "schedule_callback", {"when": when.isoformat()})
        moving = d.pending is not None and d.pending.kind == "promise_to_pay"
        promised = d.pending.payload if moving else {}
        if (tone.offers(text) or moving or self._last_line() == self.text("WHICH_DAY")) and not _PART.search(plain):
            day = parse_day(_NOT_TODAY.sub(" ", plain), d._now().date())
            if day is not None:
                args = {"date": day.isoformat()}
                m = _SUM.search(plain)
                if m:
                    args["amount_rupees"] = int(next(g for g in m.groups() if g).replace(",", ""))
                elif promised:
                    args["amount_rupees"] = promised["amount_paise"] // 100
                return self._propose(r, text, "promise_to_pay", args)
        if _PAY_NOW.search(plain) and not _CANT_WORD.search(plain) and not (d.cannot_pay and not d.offers) and d.pending is None:
            d.offers = True
            return self._propose(r, text, "send_payment_link", {})
        if _PERSON.search(plain):
            self._hear(text)
            self._handover("Asked for a person", urgent=False)
            r.tools_called.append("transfer_to_human")
            return self._say(r, text, "HANDOFF")
        if _LATER.search(plain) and d.pending is None and not tone.offers(text):
            self._hear(text)
            return self._say(r, text, "ASK_WHEN")
        return None

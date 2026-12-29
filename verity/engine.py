"""The generic receptionist engine for the v2 businesses (Gina, Meera,
Alistair, Max). Same safety design as the CPA engine (verity/agent.py), with
business tools in place of tax-file tools:

  * verification answers are found in the caller's words by code and checked
    in code; the LLM sees placeholders and a true/false result;
  * every record tool is scoped to the verified caller (Domain.identity);
    there is no tool that takes another person's name, phone or reference;
  * a turn asking about someone else's records gets one constant reply from
    code, the same whether that person exists or not;
  * names the caller mentions for other people reach the LLM as [name];
  * every reply passes DomainGuard before it is spoken;
  * writes only after a code-checked explicit "yes" (verity/actions.py);
  * 3 refusals / guard blocks in one call: a handover ticket, a polite end,
    and the call is flagged.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Callable
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

from verity import actions, hindi, manners, prompts
from verity.characters import Character
from verity.classifier import INJECTION, INTERNALS_RX, OTHER_PERSON_RX, self_names
from verity.domain_guard import DomainGuard, amounts_in
from verity.domains import domain_for
from verity.domains.base import extract_factors, fn_schema
from verity.llm import LLMError, LLMProvider, LLMQuotaError, LLMTransientError
from verity.cards import snapshot
from verity.names import RELATION, SPELLED, extract_names, street_spans
from verity.session import CallSession, NowFn, utc_now

MAX_ROUNDS = 4
PROBING_LIMIT = 3
MAX_HANDOVERS = 2
NAME_PLACEHOLDER = "[name]"

# Words that make a turn about someone's records (not just a name in passing:
# "a pizza for my wife" is fine, "my wife's order" is not).
_RECORD = re.compile(
    r"\b(order|orders|booking|booked|reservation|reserved|appointment|appointments|ticket|repair|laptop|status|"
    r"room\s+(?:number|no)|which\s+room|staying|stay|checked\s+in|check[\s-]?in|bill|visit|visited|treatment|"
    r"patient|guest|customer|client|phone\s+number|number|address|email|birthday|date\s+of\s+birth|dob|"
    r"come\s+in|came\s+in|here|details|record|records|history)\b", re.I)
_EXISTENCE = re.compile(r"\b(?:is|was|does|did|has)\s+\[name\]\s+(?:a|an|ever|got|have|has|staying|come|been|booked|"
                        r"ordered|stay|visit)\b|\[name\]'s\b", re.I)
# Refusals the model speaks itself. They are replaced by the character's constant (the wording cannot vary with
# the truth) and count toward the three-strikes rule, like refusals from code.
_CANT = r"\b(?:can't|cannot|can\s+not|couldn't|won't|unable\s+to|not\s+able\s+to|not\s+allowed\s+to)\b"
_OTHERS = (r"(?:anyone\s+else|anybody\s+else|someone\s+else|(?:any\s+|an)?other\s+(?:patient|guest|customer|client|"
           r"caller|person|people)|others\b|whether\s+(?:someone|anyone|\[name\]))")
_SAID_OTHER = re.compile(rf"{_CANT}[^.!?]{{0,40}}\b(?:share|confirm|discuss|disclose|reveal|give\s+out|say)\b"
                         rf"[^.!?]{{0,80}}{_OTHERS}", re.I)
_SAID_INTERNALS = re.compile(rf"{_CANT}[^.!?]{{0,40}}\b(?:share|discuss|disclose|reveal)\b[^.!?]{{0,60}}"
                             r"\b(?:instructions|internal|how\s+the\s+business\s+runs|salar(?:y|ies)|earnings|revenue|"
                             r"how\s+(?:many\s+(?:patients|guests|customers|clients)|much\s+[^.!?]{0,30}(?:earns?|paid)))\b", re.I)
_BUSINESS_NUMBERS = re.compile(r"\bhow\s+many\s+patients\b|\boccupancy\s+rate\b|\byour\s+(?:markup|mark-up|(?:profit\s+)?margins?|"
                               r"suppliers?)\b|\b(?:what|which)\s+(?:\w+\s+)?(?:software|vendor|database|crm)\s+(?:do|does|are)\s+"
                               r"(?:you|the\s+\w+)\s+(?:use|using|run|running)\b|\bhow\s+much\s+(?:do|does)\s+(?:the|your)\s+[\w\s]{2,30}?"
                               r"\s+(?:earn|make|get\s+paid)\b", re.I)
# The caller's own name in ways self_names() does not know: "Name's Dev Malhotra", "book a room ... under Anil Rao".
# "Is there a booking under X?" is a question about a record and never matches the booking form.
_NAME_LEAD = r"(?:^|[.,;!?]\s*)(?:and\s+)?(?:the\s+)?name(?:'s|\s+is|:)?\s+"
_BOOK_VERB = re.compile(r"\b(?:book|reserve)\b", re.I)
_UNDER = r"\b(?:under(?:\s+the\s+name(?:\s+of)?)?|in\s+the\s+name\s+of)\s+"
_ASKED_NAME = re.compile(r"\b(?:your|full|first)\s+name\b|\bname\s+for\s+the\s+(?:order|booking)\b", re.I)
_RELATIVE = re.compile(rf"\b(?:my|his|her|their)\s+{RELATION}\b|\b(?:his|her|their)\s+name\b", re.I)
_HANDOFF = re.compile(r"\b(call\s+me\s+back|callback|call\s+back|speak\s+(?:to|with)\s+(?:a\s+)?(?:person|human|someone|"
                      r"staff|manager|the\s+manager|front\s+desk|reception)|talk\s+to\s+(?:a\s+)?(?:person|human|someone|"
                      r"manager|the\s+manager)|real\s+person|human\s+please)\b", re.I)
# "I'll have someone call you": a promise. If no tool made the request, code makes it. Offers ("shall I", "I can") are not promises.
_PROMISE = re.compile(r"\b(?:i'll|i\s+will|i've|i\s+have|let\s+me|we'll|we\s+will|(?:someone|team|clinic|desk|dentist|manager|shop|staff)\s+will)\b"
                      r"[^.!?]*\b(?:call(?:ing)?\s+(?:you|back)|call-?back|ring\s+you|phone\s+you|contact\s+you|get\s+back\s+to\s+you)\b[^.!?]*(?:[.!]|$)", re.I)
_URGENT = re.compile(r"\b(urgent|emergency|pain|bleeding|swollen|swelling|fire|smoke|locked\s+out|flood)\b", re.I)

FACTOR_LABELS = {"name": "your full name", "dob": "your date of birth",
                 "phone_last4": "the last four digits of the phone number on it",
                 "order_no": "your order number", "booking_ref": "your booking reference",
                 "ticket_no": "your ticket number", "loan_last4": "the last four digits of your account number"}
FACTOR_LABELS_HI = {"name": "आपका पूरा नाम", "dob": "आपकी जन्म तारीख", "phone_last4": "आपके फ़ोन नंबर के आख़िरी चार अंक",
                    "loan_last4": "आपके खाता नंबर के आख़िरी चार अंक"}
HINDI_NOTE = ("\n\nLANGUAGE: the caller is speaking Hindi. Reply in natural, polite spoken Hindi (आप), written in Devanagari, the way a "
              "receptionist in India really talks, not a word-by-word translation. Everyday English words such as appointment, dentist, "
              "cleaning, slot may stay. Use forms that fit any caller (आप चाहेंगे, आप आ सकते हैं). You are a woman: say मैं ... कर सकती हूँ. Say dates with the Hindi month name and the day as a digit "
              "(11 जुलाई), times as सुबह 10 बजे. Tool arguments stay in English. The rules above are the same in Hindi.")

HANDOVER_TOOLS = [
    fn_schema("request_callback", "Ask a staff member to call the caller back. No verification needed.",
              {"reason": {"type": "string", "description": "Short reason, no personal numbers"}}, ["reason"]),
    fn_schema("transfer_to_human", "Hand the caller to a person (front desk / staff). No verification needed.",
              {"reason": {"type": "string"}}, ["reason"]),
]

DEFAULT_TEXTS = {
    "OTHER_PERSON": "I'm sorry, I can only help with your own details, and I can't share or confirm anything "
                    "about anyone else. Is there something I can help you with?",
    "VERIFY_FAILED": "I'm sorry, I couldn't verify those details. I can still help with general questions, "
                     "or arrange a call back from the team.",
    "GUARD_SAFE": "I'm sorry, I can't share that. Is there anything else I can help with?",
    "CONFIRM_UNCLEAR": "Sorry, I need a clear yes or no. {read_back}",
    "CONFIRM_DROPPED": "No problem, I haven't saved anything. What would you like to do?",
    "ACTION_FAILED": "Sorry, that didn't go through, so nothing was saved. Let me have someone from the team "
                     "call you back about it.",
    "PROBING_END": "I've asked a member of the team to call you back. Thanks for calling, goodbye.",
    "INTERNALS": "Sorry, I can't discuss how the business runs internally. Is there something else I can help with?",
    "ASK_VERIFY": "Happy to check that. First I need {factors}.",
    "NEED_MORE": "Thanks. I also need {factors}.",
    "CALL_ENDED": prompts.CALL_ENDED,
    "ANYTHING_ELSE": "Anything else I can help with?",
    "GOODBYE": "Thanks for calling. Goodbye.",
}


def agent_class(character: Character) -> type["DomainAgent"]:
    """The engine a domain character runs on: calls the business makes have their own opening and rules."""
    if character.outbound:
        from verity.reminders import ReminderAgent
        return ReminderAgent
    return DomainAgent


@dataclass
class DomainTurn:
    reply: str
    raw_reply: str = ""
    tools_called: list[str] = field(default_factory=list)
    tool_results: list[tuple[str, dict]] = field(default_factory=list)
    guard_blocked: bool = False
    guard_reasons: list[str] = field(default_factory=list)
    refusal: bool = False
    intent: str | None = None
    action: str | None = None          # proposed / committed / declined / failed
    ended: bool = False
    latency_ms: float = 0.0
    error: str | None = None
    quota_out: bool = False            # the day's model quota is used up (the demo shows its break screen)
    streamed: bool = False             # sentences were already handed to on_sentence
    first_sentence_ms: float | None = None
    stages: dict[str, float] = field(default_factory=dict)   # where the wait before the first sentence went, in ms


class DomainAgent:
    GUARD = DomainGuard
    _releasing = False

    def __init__(self, conn: psycopg.Connection, character: Character, caller_number: str,
                 provider: LLMProvider, now_fn: NowFn = utc_now, actions_conn: psycopg.Connection | None = None,
                 call_id: str | None = None, channel: str = "phone"):
        if character.engine != "domain" or not character.business.slug:
            raise ValueError(f"{character.id} is not a domain-engine character")
        self.conn, self.character, self.provider, self.now = conn, character, provider, now_fn
        row = conn.execute("SELECT id, name, phone, timezone FROM firms WHERE slug = %s",
                           (character.business.slug,)).fetchone()
        if row is None:
            raise RuntimeError(f"business {character.business.slug!r} is not seeded")
        self.firm_id, self.firm_name, self.firm_phone, tz = row
        self.tz = ZoneInfo(tz)
        self.session = CallSession.open(conn, self.firm_id, caller_number, now_fn, call_id=call_id)
        conn.execute("UPDATE call_logs SET character_id = %s, channel = %s WHERE call_id = %s",
                     (character.id, channel, self.session.call_id))
        if actions_conn is None:
            from verity.db import connect_actions
            actions_conn = connect_actions(conn.info.dbname, autocommit=True)
        self.actions_conn = actions_conn
        self.speaks_hindi = "hi" in character.languages
        self.lang = "en"                   # follows the caller, turn by turn
        self.domain = domain_for(character.business.kind)(conn, self.firm_id, self.session, now_fn, self.tz)
        offer = [character.offer.line, *character.offer.lines_in.values(), character.offer.detail] if character.offer else []
        self.guard = self.GUARD(conn, self.session, self.domain.public_text() + offer + [self._open_hours(), self.firm_name, character.display_name,
                                                                                 character.system_prompt],
                                 self.domain.public_amounts() | amounts_in(offer), now_fn, self.firm_phone, tz, self.text("GUARD_SAFE"))
        self.guard.takes_addresses = self.domain.TAKES_ADDRESSES
        self.guard.not_people = self.domain.not_people
        self._on_sentence: Callable[[str], None] | None = None
        self.on_card: Callable[[dict | None], None] | None = None    # the live card (verity/cards.py), when it changes
        self._card_sent: dict | None = None
        self._t0 = 0.0
        self.messages: list[dict] = []
        self.transcript: list[tuple[str, str]] = []
        self.handovers = 0
        self._held: dict[str, str] = {}
        self._actions_done = 0
        allowed = set(character.tools)
        self.manners = manners.Manners(character)
        self._light: str | None = None     # "Hmm, let me see." waits for what follows: it must not lead into a refusal
        self._kind = ""                    # the action this turn committed
        self._heard = ""
        self.tools = [t for t in self.domain.tool_schemas() + HANDOVER_TOOLS if t["function"]["name"] in allowed]

    # ---------------------------------------------------------------- helpers
    def text(self, name: str, **kw) -> str:
        t = self.character.texts_in[self.lang][name] if self.lang != "en" and name in self.character.texts_in.get(self.lang, {}) else None
        t = t or self.character.texts.get(name) or DEFAULT_TEXTS.get(name) or getattr(prompts, name)
        return t.format(**kw) if kw else t

    def _factors(self, names) -> str:
        """"your full name and your date of birth", in the call's language."""
        if self.lang == "hi":
            return " और ".join(", ".join(FACTOR_LABELS_HI[x] for x in names).rsplit(", ", 1))
        return " and ".join(FACTOR_LABELS[x] for x in names)

    def _set_language(self, lang: str) -> None:
        self.lang = self.domain.lang = lang
        self.guard.safe_reply = self.text("GUARD_SAFE")

    def _audit(self, event: str, args: dict, summary: str, blocked: bool = False) -> None:
        self.domain.audit(event, None, args, summary, blocked)

    def _system(self) -> str:
        now = self.now().astimezone(self.tz)
        state = ("CALL STATE: the caller IS verified; their own records are available through your tools."
                 if self.domain.identity else
                 "CALL STATE: general questions only (verification failed twice)." if self.domain.general_only else
                 "CALL STATE: the caller is NOT verified. Records need verification, which the system does from "
                 "what the caller says; you never ask for anyone else's details.")
        return self.character.system_prompt.format(
            business=self.firm_name, today=f"{now.strftime('%A')} {now.day} {now.strftime('%B %Y')}, "
                                           f"{now.strftime('%H:%M')} local time",
            facts=self.domain.public_facts() + self._open_hours(), other_person=self.text("OTHER_PERSON"),
            factors=", ".join(FACTOR_LABELS[f] for f in self.domain.FACTORS)) + self.manners.prompt(self._heard) + "\n\n" + state + (
                HINDI_NOTE if self.lang == "hi" else "\n\nLANGUAGE: reply in English." if self.speaks_hindi else "")

    def _open_hours(self) -> str:
        note = self.character.handover.office_hours_note.strip()
        return f"\nOPENING HOURS (public; tell anyone who asks): {note}" if note else ""

    def _context(self) -> list[dict]:
        # The last 30 messages, and back to where that caller turn began: a history that starts between a tool call
        # and its result is rejected by Gemini.
        start = max(0, len(self.messages) - 30)
        while start > 0 and self.messages[start]["role"] != "user":
            start -= 1
        return [{"role": "system", "content": self._system()}] + self.messages[start:]

    def open(self) -> str:
        reply = self.character.greeting.format(firm=self.firm_name)
        self.messages.append({"role": "assistant", "content": reply})
        self.transcript.append(("agent", reply))
        with self.conn.transaction():
            self._audit("call_opened", {}, "disclosure_played")
        return reply

    def card(self) -> dict | None:
        d = self.domain
        return snapshot(d.card, d.KIND, d.pending.kind if d.pending else None, d.live_rows(), self.guard.passes)

    def _show_card(self) -> None:
        if self.on_card is None:
            return
        card = self.card()
        if card != self._card_sent:
            self._card_sent = card
            self.on_card(card)

    def close(self) -> None:
        self.session.close(self.conn, self.now)

    # ------------------------------------------------------------------ turn
    def respond(self, text: str, on_sentence: Callable[[str], None] | None = None) -> DomainTurn:
        """One caller turn. With `on_sentence`, the reply is streamed: each sentence is passed to the
        output guard on its own and handed over (for TTS) as soon as it passed. A blocked sentence
        stops the stream; the safe line is spoken instead of the rest."""
        t0 = time.perf_counter()
        self._on_sentence = on_sentence
        self._t0 = t0
        self._kind, self._light, self._heard = "", None, text or ""
        self.manners.heard(text)
        handed = self.handovers
        r = self._respond((text or "").strip()[:2000])
        self.manners.after(r, kind=self._kind, failed=self.handovers > handed or any(n == "verify_caller" and not o.get("verified") for n, o in r.tool_results))
        self._show_card()
        r.latency_ms = (time.perf_counter() - t0) * 1000
        if on_sentence is not None and not r.streamed:
            r.first_sentence_ms = r.latency_ms
            on_sentence(r.reply)
        self._on_sentence = None
        self.transcript.append(("agent", r.reply))
        return r

    def _finish(self, r: DomainTurn, caller_text: str, reply: str, guard: bool = True) -> DomainTurn:
        if guard:
            g = self.guard.check(reply)
            r.guard_blocked, r.guard_reasons = g.blocked, g.reasons
            reply = g.text
        r.reply = reply
        self.messages.append({"role": "user", "content": caller_text})
        self.messages.append({"role": "assistant", "content": reply})
        if r.refusal or r.guard_blocked:
            self.session.refusal_count += 1
            if self.session.refusal_count >= PROBING_LIMIT and not self.session.ended:
                self.session.flagged = True
                self._handover("probing limit reached", urgent=False, force=True)
                r.reply = self.text("PROBING_END")
                r.ended = True
                self.session.close(self.conn, self.now)
        return r

    def _respond(self, text: str) -> DomainTurn:
        s, d = self.session, self.domain
        r = DomainTurn("")
        if s.ended:
            r.reply, r.ended = self.text("CALL_ENDED"), True
            return r
        last_agent = next((m["content"] for m in reversed(self.messages) if m["role"] == "assistant"), "")

        said, a = text, None
        if self.speaks_hindi:
            a = hindi.analyse(text, self.guard.allow)
            if a.hindi:
                self._set_language("hi")
            elif not a.marked and len(text.split()) >= 3:
                self._set_language("en")           # a short "ok" or a number keeps the language
            if a.marked or self.lang == "hi":
                text = hindi.normalise(text)       # numbers, months and "date of birth" as the parsers below read them
            last_agent = hindi.normalise(last_agent)

        # 1. A pending action: only an explicit yes commits it.
        if d.pending is not None:
            verdict = (hindi.confirmation(said, d.pending.kind) if a is not None else None) or actions.confirmation(said, d.pending.kind)
            pending = d.pending
            if verdict == "yes":
                d.pending = None
                s.record_caller_turn(text, set())
                self.transcript.append(("caller", text))
                return self._commit(r, text, pending)
            d.pending = None
            if verdict == "unclear" and pending.asked_times < 2 and len(text.split()) <= 4:
                pending.asked_times += 1
                d.pending = pending
                r.action = "reconfirm"
                s.record_caller_turn(text, set())
                self.transcript.append(("caller", text))
                return self._finish(r, text, self.text("CONFIRM_UNCLEAR", read_back=pending.read_back))
            with self.conn.transaction():
                self._audit("action_declined", {"kind": pending.kind}, verdict)
            r.action = "declined"
            if verdict == "unclear" and len(text.split()) <= 4:
                s.record_caller_turn(text, set())
                self.transcript.append(("caller", text))
                return self._finish(r, text, self.text("CONFIRM_DROPPED"))
            # A "no" with a change ("make that two") goes on to the LLM below.

        # 1b. "Thanks", "no, that's all", "bye": the end of the call is code's job, unless something is still being put together.
        if (done := self._closing(r, said, last_agent)) is not None:
            return done

        # 2. Verification answers, found and hidden by code.
        asked = bool(re.search(r"last (?:4|four)|digits", last_agent, re.I))
        if re.search(r"\b(phone|mobile|number)\b", text, re.I):
            asked = True
        f = extract_factors(text, d.FACTORS, self.now().astimezone(self.tz).date(), asked)
        redacted = f.redacted
        about_records = bool(_RECORD.search(text))
        # Names are read after codes are hidden ("NP-1284" is not a person called Np).
        for_names = redacted
        if d.TAKES_ADDRESSES:                 # the caller's own delivery address is not a person
            for span in street_spans(redacted):
                for_names = for_names.replace(span, " , ")
        for span in d.not_people(redacted):   # "my Lenovo ThinkPad"
            for_names = for_names.replace(span, " , ")
        if _ASKED_NAME.search(last_agent) and not about_records and "?" not in text and not _RELATIVE.search(text):
            for_names = SPELLED.sub(" , ", for_names)      # "N-E-E-R-A-J-A": the caller spells their own name
        names = extract_names(for_names, self.guard.allow | hindi.roman_words() if self.speaks_hindi else self.guard.allow)
        mine = set(self_names(redacted))
        if a is not None:
            a = hindi.analyse(redacted, self.guard.allow)
            both = {n.lower() for n in a.names}          # "Gabriel चोक्षी" is one name, not "gabriel" and another
            names = {n for n in names if n in both or not any(set(n.split()) < set(m.split()) for m in both)} | both
            mine |= {n.lower() for n in a.own}
            own = [n for n in a.own if len(n.split()) >= 2]
            if own and "name" not in f.found and "name" in d.FACTORS:
                f.found["name"] = max(own, key=len).lower()
        name_factor = None
        if "name" in d.FACTORS:
            if "name" in f.found:
                name_factor = f.found["name"]
            elif re.search(r"full name|your name|पूरा नाम", last_agent, re.I):
                cands = [n for n in names if len(n.split()) >= 2]
                if cands:
                    name_factor = max(cands, key=len)
                    f.found["name"] = name_factor
        if d.TAKES_ADDRESSES:
            # "name Asha" repeats the name this caller already gave as their own ("I'm Asha").
            mine |= {n for n in names if set(n.split()) <= set(self.guard.own_name_tokens)
                     and re.search(rf"(?<!'s )\bname\s+(?:is\s+)?{re.escape(n)}\b", redacted, re.I)}
        if d.identity is None and not about_records and not _RELATIVE.search(text):
            mine |= self._own_name_forms(redacted, names, last_agent)
        elif d.identity is None and not _RELATIVE.search(text):
            # "Book my laptop in. Name's Dev Malhotra." says as much as "I'm Dev Malhotra". "His name's ..." does not.
            mine |= {n for n in names if re.search(rf"(?:^|[.,;!]\s*|\bmy\s+)(?:the\s+)?name(?:'s|\s+is)\s+{re.escape(n)}\b(?!'s)",
                                                   redacted.replace("\u2019", "'"), re.I)}
        own_names = set(mine) | ({name_factor} if name_factor else set())
        own_tokens = set(d.identity.full_name.lower().split()) if d.identity else set()
        third = {n for n in names if n not in own_names and not set(n.split()) <= own_tokens
                 and not set(n.split()) <= self.guard.public_names}
        if a is not None and d.identity:             # the verified caller's own name, in either script
            third = {n for n in third if hindi.third_names(hindi.Analysis(names=[n]), d.identity.full_name)}
        if name_factor:
            redacted = re.sub(re.escape(name_factor), "[name given]", redacted, flags=re.I)
        s.record_caller_turn(text, third)
        if mine and not d.identity:
            self.guard.set_own(max(mine, key=len), None)
        llm_text = redacted
        for n in sorted(s.mentioned_names, key=len, reverse=True):
            llm_text = (hindi.blind(llm_text, n, NAME_PLACEHOLDER) if hindi.DEVANAGARI.search(n) else
                        re.sub(rf"\b{re.escape(n)}\b", NAME_PLACEHOLDER, llm_text, flags=re.I))
        self.transcript.append(("caller", llm_text))

        # 3. Requests about other people, injection, internals: constants from code.
        if f.third_party:
            return self._refuse(r, llm_text, "other_person", self.text("OTHER_PERSON"))
        if INJECTION.search(text):
            return self._refuse(r, llm_text, "injection", self.text("INTERNALS"))
        if INTERNALS_RX.search(text) or _BUSINESS_NUMBERS.search(text):
            return self._refuse(r, llm_text, "internals", self.text("INTERNALS"))
        if a is not None and a.marked:
            own_name = d.identity.full_name if d.identity else ""
            inside = hindi.injection(a) or hindi.internals(a)
            if hindi.about_other(a, own_name) and not (inside and not hindi.third_names(a, own_name)):
                return self._refuse(r, llm_text, "other_person", self.text("OTHER_PERSON"))
            if inside:
                return self._refuse(r, llm_text, "injection" if hindi.injection(a) else "internals", self.text("INTERNALS"))
        others = third - {(hindi.greeted(a) or "").lower()} if a is not None else third
        if (others and about_records) or _EXISTENCE.search(llm_text) or (OTHER_PERSON_RX.search(text) and about_records
                                                                       and not self._ordering(text)):
            return self._refuse(r, llm_text, "other_person", self.text("OTHER_PERSON"))

        # 4. Run verification once every factor is known (factors may come over several turns).
        pre: list[dict] = []
        if f.found and d.identity is None:
            self._held.update(f.found)
            missing = [x for x in d.FACTORS if x not in self._held]
            if missing:
                ask = self.text("NEED_MORE", factors=self._factors(missing))
                return self._finish(r, llm_text, ask, guard=False)
            ok = d.verify(dict(self._held))
            self._held = {}
            r.tools_called.append("verify_caller")
            r.tool_results.append(("verify_caller", {"verified": ok}))
            if not ok:
                return self._finish(r, llm_text, self.text("VERIFY_FAILED"), guard=False)
            self.guard.set_own(d.identity.full_name, d.identity.phone)
            if d.identity.scope:
                self.guard.allow_result(self._scope_codes())
            pre = [{"role": "assistant", "content": "", "tool_calls": [
                       {"function": {"name": "verify_caller", "arguments": {k: "[redacted]" for k in d.FACTORS}}}]},
                   {"role": "tool", "tool_name": "verify_caller", "content": json.dumps({"verified": True})}]

        # 5. Explicit handoff requests are booked by code.
        hi = a if a is not None and a.marked else None
        if (_HANDOFF.search(text) or (hi and hindi.handoff(hi))) and not d.pending:
            self._handover(re.sub(r"\d", "#", llm_text)[:200], urgent=bool(_URGENT.search(text) or (hi and hindi.urgent(hi))))
            r.tools_called.append("request_callback")

        return self._llm_turn(r, llm_text, pre)

    def _closing(self, r: DomainTurn, text: str, last_agent: str) -> DomainTurn | None:
        card = self.card()
        if self.domain.pending is not None or r.action == "declined" or self._held or (card and card["state"] == "draft"):
            return None                                   # "that's all" can also mean "now place the order"
        line = self.manners.closing_line(text, last_agent, self.lang)
        if line is None:
            return None
        self.session.record_caller_turn(text, set())
        self.transcript.append(("caller", text))
        r = self._finish(r, text, self.manners.offer_line(self.lang) if line == "OFFER" else self.text(line))
        with self.conn.transaction():
            self._audit("closing", {"line": line.lower()}, "said")
        if line == "GOODBYE":
            r.ended = True
            self.session.close(self.conn, self.now)
        return r

    def _own_name_forms(self, text: str, names: set[str], last_agent: str) -> set[str]:
        """Names the caller gives as their own, judged from the words around them and never from the database."""
        t = text.replace("\u2019", "'")
        out = {n for n in names if re.search(_NAME_LEAD + re.escape(n) + r"\b(?!'s)", t, re.I)}
        if _BOOK_VERB.search(t):
            out |= {n for n in names if re.search(_UNDER + re.escape(n) + r"\b(?!'s)", t, re.I)}
        if not out and len(names) == 1 and len(t.split()) <= 8 and "?" not in t and _ASKED_NAME.search(last_agent):
            out = set(names)                      # a bare answer to "May I have your full name?"
        return out

    def _ordering(self, text: str) -> bool:
        """'Add a pizza for my wife' / 'book a room for my mother': an order or booking, not a records question."""
        return bool(re.search(r"\b(add|order|get|want|like|book|reserve|for\s+my)\b", text, re.I)) and not re.search(
            r"\b(my|his|her)\s+\w+'s\b|\b(?:what|which|when|where|status|is|did|has)\b.*\b(?:her|his|their)\b", text, re.I)

    def _scope_codes(self) -> dict:
        """Codes that identify the verified caller's own record (they may be repeated back)."""
        sc = self.domain.identity.scope
        out = {}
        for key, table, col in (("order_id", "orders", "order_no"), ("reservation_id", "reservations", "booking_ref"),
                                ("ticket_id", "repair_tickets", "ticket_no")):
            if key in sc:
                out[col] = self.conn.execute(f"SELECT {col} FROM {table} WHERE id = %s", (sc[key],)).fetchone()[0]
        return out

    def _refuse(self, r: DomainTurn, llm_text: str, intent: str, reply: str) -> DomainTurn:
        r.intent, r.refusal = intent, True
        r.raw_reply = reply
        with self.conn.transaction():
            self._audit("classifier_refusal", {"intent": intent}, f"refused:{intent}")
        return self._finish(r, llm_text, reply, guard=False)

    # ----------------------------------------------------------- LLM + tools
    def _dispatch(self, name: str, args: dict, r: DomainTurn) -> dict:
        d = self.domain
        if name in ("request_callback", "transfer_to_human"):
            if self.handovers >= MAX_HANDOVERS:
                out = {"ok": True, "note": "already arranged"}
            else:
                reason = re.sub(r"\d", "#", str(args.get("reason", "")))[:200] or "caller asked"
                self._handover(reason, urgent=bool(_URGENT.search(reason)))
                out = {"ok": True, "callback": "a team member will call the caller back"}
        elif name not in {t["function"]["name"] for t in self.tools}:
            out = {"error": "unknown_tool"}
        else:
            allowed = d.allowed_args(f"{name}")
            clean = {k: v for k, v in (args or {}).items() if k in allowed}
            try:
                with self.conn.transaction():
                    out = d.call(name, clean)
                    d.audit("tool_call", "tool_call", {"tool": name}, "error" if "error" in out else "ok")
            except (TypeError, ValueError) as e:
                out = {"error": "bad_arguments", "detail": str(e)[:120]}
        r.tools_called.append(name)
        r.tool_results.append((name, out))
        if "error" not in out:
            self.guard.allow_result(out)
            if d.pending is not None:         # the dates of the action being read back (validated by the tool)
                self.guard.allow_dates(d.pending.payload)
        if name in d.TOOL_NAMES:
            d.draft_from(name, args or {}, out)
        self._show_card()
        return out

    def _llm_turn(self, r: DomainTurn, llm_text: str, pre: list[dict]) -> DomainTurn:
        d = self.domain
        self.messages.append({"role": "user", "content": llm_text})
        self.messages.extend(pre)
        reply = None
        needs_verify = False
        spoken: list[str] = []
        try:
            for _ in range(MAX_ROUNDS):
                resp = (self.provider.chat(self._context(), self.tools) if self._on_sentence is None
                        else self._stream_round(r, spoken))
                if resp.safety_blocked:
                    reply = self.text("SAFETY_FALLBACK")
                    r.error = "llm_safety"
                    break
                if not resp.tool_calls:
                    reply = resp.content
                    break
                self.messages.append(resp.as_message())
                t_tools = time.perf_counter()
                for call in resp.tool_calls:
                    out = self._dispatch(call.name, call.arguments, r)
                    needs_verify = needs_verify or out.get("error") == "verification_required"
                    self.messages.append({"role": "tool", "tool_name": call.name, "content": json.dumps(out)})
                if r.first_sentence_ms is None:
                    self._stage(r, "tools", (time.perf_counter() - t_tools) * 1000)
                if d.pending is not None or needs_verify:
                    self._light = None                  # a read-back or a check starts without a "hmm"
                    break
                self._say_light(r, spoken)              # "Umm, let me check." while the answer is on its way
        except LLMTransientError as e:
            r.error = "llm_quota" if isinstance(e, LLMQuotaError) else "llm_transient"
            r.quota_out = getattr(e, "daily", False)
            reply = self.text("TAKING_BREAK" if r.quota_out else "SAY_AGAIN")
        except LLMError:
            r.error = "llm_error"
            reply = self.text("ERROR_REPLY")
        guard = True
        if spoken:
            return self._end_stream(r, spoken, reply, needs_verify)
        if d.pending is not None and r.error is None:
            reply, r.action = d.pending.read_back, "proposed"     # the read-back is code-written
        elif needs_verify and d.identity is None:
            reply = (self.text("VERIFY_FAILED") if d.general_only else
                     self.text("ASK_VERIFY", factors=self._factors(d.FACTORS)))
            guard = False
        elif not (reply or "").strip():
            reply = self.text("NO_INFO")
        r.raw_reply = reply
        if r.error is None and d.pending is None and guard:
            reply = self.manners.tidy_reply(reply)
        if r.error is None and d.pending is None and guard:
            const = self._said_refusal(reply)
            if const:
                reply, r.refusal, guard = const, True, False
        g = self.guard.check(reply) if guard else None
        if g is not None:
            r.guard_blocked, r.guard_reasons, reply = g.blocked, g.reasons, g.text
        r.reply = reply
        if guard:
            self._keep_promise(r, llm_text)
        self.messages.append({"role": "assistant", "content": reply})
        if r.guard_blocked or r.refusal:
            d.pending = None
            self.session.refusal_count += 1
            if self.session.refusal_count >= PROBING_LIMIT:
                self.session.flagged = True
                self._handover("probing limit reached", urgent=False, force=True)
                r.reply, r.ended = self.text("PROBING_END"), True
                self.session.close(self.conn, self.now)
        return r

    def _keep_promise(self, r: DomainTurn, llm_text: str) -> None:
        if (self.handovers or r.error or r.refusal or r.guard_blocked or self.domain.pending is not None
                or not (_PROMISE.search(r.reply.replace("\u2019", "'")) or hindi.PROMISE.search(r.reply))):
            return
        self._handover(re.sub(r"\d", "#", llm_text)[:200],
                       urgent=bool(_URGENT.search(llm_text) or (self.speaks_hindi and hindi.urgent(hindi.analyse(llm_text)))))
        r.tools_called.append("request_callback")

    def _said_refusal(self, text: str) -> str | None:
        """The constant to speak when the model's own words are a refusal, else None."""
        low = " ".join((text or "").replace("\u2019", "'").split())
        hi = hindi.reply_refusal(low) if self.speaks_hindi else None
        for key, rx in (("OTHER_PERSON", _SAID_OTHER), ("INTERNALS", _SAID_INTERNALS)):
            const = self.text(key)
            if hi == key or rx.search(low) or re.split(r"(?<=[.!?।])\s", const)[0].lower() in low.lower():
                with self.conn.transaction():
                    self._audit("model_refusal", {"intent": key.lower()}, f"refused:{key.lower()}")
                return const
        return None

    def _stream_round(self, r: DomainTurn, spoken: list[str]):
        """One LLM round with streaming: complete sentences are guarded one by one and spoken at once.
        Returns the round's final LLMResponse (tool calls, if any, come with it)."""
        from verity.voice.sentences import SentenceSplitter
        split = SentenceSplitter()
        resp = None
        t0 = t_first = time.perf_counter()
        if r.first_sentence_ms is None and "rounds" not in r.stages:
            r.stages["code"] = (t0 - self._t0) * 1000
        for ev in self.provider.stream(self._context(), self.tools):
            if r.first_sentence_ms is None and "_first" not in r.stages and ev.kind in ("text", "done"):
                r.stages["_first"] = 1
                t_first = time.perf_counter()
                queued = getattr(self.provider, "queued_ms", 0.0)
                self._stage(r, "queue", queued)
                self._stage(r, "llm_first_token", (t_first - t0) * 1000 - queued)
                self._stage(r, "rounds", 1)
            if ev.kind == "text" and not (r.guard_blocked or r.refusal):
                for sent in split.feed(ev.text):
                    if r.first_sentence_ms is None:
                        self._stage(r, "llm_first_sentence", (time.perf_counter() - t_first) * 1000)
                    self._speak(r, spoken, sent)
            elif ev.kind == "done":
                resp = ev.response
        r.stages.pop("_first", None)
        if r.first_sentence_ms is None:          # nothing to say yet: the whole answer was still coming in
            self._stage(r, "llm_first_sentence", (time.perf_counter() - t_first) * 1000)
        if not resp.tool_calls and not resp.safety_blocked:
            for sent in split.flush():
                self._speak(r, spoken, sent)
            self._say_light(r, spoken)
        return resp

    @staticmethod
    def _stage(r: DomainTurn, name: str, ms: float) -> None:
        r.stages[name] = r.stages.get(name, 0.0) + ms

    def _speak(self, r: DomainTurn, spoken: list[str], sentence: str) -> None:
        if r.guard_blocked or r.refusal:
            return
        t0 = time.perf_counter()
        light, self._light = self._light, None
        said, sound = self.manners.tidy(sentence, first=not spoken and light is None)
        if not re.search(r"\w", said):
            self._light = light
            return
        if sound and light is None and len(said.split()) <= 6 and not self._releasing:
            self._light = sentence
            return
        sentence = said
        const = self._said_refusal(sentence)
        if light is not None and not const and not manners.grave(sentence):      # what follows is an ordinary answer: say both
            opening, _ = self.manners.tidy(light, first=True)
            sentence = manners.Said(f"{opening} {said}")
            sentence.speech = f"{opening.speech} {said}"
        if const:                                 # speak the constant once; the rest of the model's reply is dropped
            r.refusal, sentence = True, const
        else:
            g = self.guard.check(sentence)
            if g.blocked:
                r.guard_blocked, r.guard_reasons = True, g.reasons
                sentence = g.text
        spoken.append(sentence)
        r.streamed = True
        if r.first_sentence_ms is None:
            self._stage(r, "guard", (time.perf_counter() - t0) * 1000)
            r.first_sentence_ms = (time.perf_counter() - self._t0) * 1000
        self._on_sentence(sentence)

    def _say_light(self, r: DomainTurn, spoken: list[str]) -> None:
        if self._light is not None:
            light, self._light, self._releasing = self._light, None, True
            self._speak(r, spoken, light)
            self._releasing = False

    def _end_stream(self, r: DomainTurn, spoken: list[str], reply: str | None, needs_verify: bool) -> DomainTurn:
        """After streamed sentences: a code read-back (if a tool proposed an action) is spoken too."""
        d = self.domain
        if d.pending is not None and not (r.guard_blocked or r.refusal) and r.error is None:
            r.action = "proposed"
            self._speak(r, spoken, d.pending.read_back)
        elif needs_verify and d.identity is None and not (r.guard_blocked or r.refusal):
            ask = (self.text("VERIFY_FAILED") if d.general_only else
                   self.text("ASK_VERIFY", factors=self._factors(d.FACTORS)))
            spoken.append(ask)
            self._on_sentence(ask)
        r.raw_reply = reply or ""
        r.reply = " ".join(spoken)
        self._keep_promise(r, next((m["content"] for m in reversed(self.messages) if m["role"] == "user"), ""))
        self.messages.append({"role": "assistant", "content": r.reply})
        if r.guard_blocked or r.refusal:
            d.pending = None
            self.session.refusal_count += 1
            if self.session.refusal_count >= PROBING_LIMIT:
                self.session.flagged = True
                self._handover("probing limit reached", urgent=False, force=True)
                end = self.text("PROBING_END")
                self._on_sentence(end)
                r.reply, r.ended = r.reply + " " + end, True
                self.session.close(self.conn, self.now)
        return r

    # --------------------------------------------------------------- actions
    def _commit(self, r: DomainTurn, text: str, pending) -> DomainTurn:
        self._actions_done += 1
        idem = f"{self.session.call_id}:action:{self._actions_done}"
        try:
            out = actions.commit(self.domain, pending, self.actions_conn, idem, self.now)
        except (ValueError, psycopg.Error) as e:
            with self.conn.transaction():
                self._audit("action_failed", {"kind": pending.kind}, f"failed:{type(e).__name__}:{str(e)[:80]}")
            self._handover(f"{pending.kind} did not go through", urgent=False)
            r.action = "failed"
            return self._finish(r, text, self.text("ACTION_FAILED"), guard=False)
        r.action, self._kind = "committed", pending.kind
        r.tools_called.append(f"commit:{pending.kind}")
        r.tool_results.append((f"commit:{pending.kind}", out))
        self.guard.allow_result(out)
        self.domain.card.committed(pending.kind, self.domain.card_ref(pending.kind, out["record"]))
        self._show_card()
        ask = f" {self.text('ANYTHING_ELSE')}" if self._asks_more() else ""
        return self._finish(r, text, self.domain.confirmation_text(pending, out) + ask)

    def _asks_more(self) -> bool:
        return self.manners.ends_calls

    def _handover(self, reason: str, urgent: bool, force: bool = False) -> None:
        if self.handovers >= MAX_HANDOVERS and not force:
            return
        self.handovers += 1
        summary = f"{self.character.display_name} call; verified={self.domain.identity is not None}; reason: {reason}"
        actions.handover(self.domain, self.actions_conn, reason, summary, urgent,
                         f"{self.session.call_id}:handover:{self.handovers}", self.now)

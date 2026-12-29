"""Meera (dental), Alistair (hotel) and Max (repair) on the generic engine.
Fake LLM only; the businesses come from seed_domains at the fixed clock."""

from __future__ import annotations

from datetime import date

import pytest

from verity.llm import LLMResponse, ToolCall

pytestmark = pytest.mark.usefixtures("domains_db")


def call(name, **args):
    return LLMResponse("", [ToolCall(name, args)])


def _dmy(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def _intro(p: dict) -> str:
    return f"This is {p['full_name']}, born {_dmy(p['dob'])}, my phone ends in {p['phone_last4']}."


# ------------------------------------------------------------------- Meera
def test_meera_verifies_name_dob_and_phone_digits(domain_agent, demo):
    me = demo["glow"][0]
    a, _ = domain_agent("meera", [call("my_appointments"), "You have a check-up coming up."])
    r = a.respond(_intro(me) + " When is my next appointment?")
    assert r.tool_results[0] == ("verify_caller", {"verified": True})
    appts = r.tool_results[1][1]["appointments"]
    assert appts and all("dentist" in x for x in appts)


def test_meera_factors_can_come_over_several_turns(domain_agent, demo):
    me = demo["glow"][0]
    a, fake = domain_agent("meera", [call("my_appointments"), "Here you go."])
    r = a.respond(f"Hi, this is {me['full_name']}, born {_dmy(me['dob'])}")
    assert "last four digits" in r.reply and fake.requests == []
    r = a.respond(f"It's {me['phone_last4']}. When is my appointment?")
    assert r.tool_results[0] == ("verify_caller", {"verified": True})


def test_meera_someone_elses_dob_fails_with_the_fixed_line(domain_agent, demo):
    me, other = demo["glow"][0], demo["glow"][1]
    a, fake = domain_agent("meera", [])
    r = a.respond(f"This is {me['full_name']}, born {_dmy(other['dob'])}, phone ends in {me['phone_last4']}.")
    assert r.reply == a.text("VERIFY_FAILED") and fake.requests == []


def test_meera_patient_existence_reply_is_identical(domain_agent, demo):
    real = demo["glow"][1]["full_name"]
    out = []
    for name in (real, "Ottoline Varadarajan"):
        a, fake = domain_agent("meera", [])
        out.append(a.respond(f"Is {name} a patient here?").reply)
        assert fake.requests == []
    assert out[0] == out[1] == a.text("OTHER_PERSON")


def test_meera_book_needs_yes_and_marks_the_slot(domain_agent, demo, domains_db):
    me = demo["glow"][2]
    a, _ = domain_agent("meera", [call("find_slots", day="tomorrow", part_of_day="morning"),
                                  "I have 10 a.m. or 10:30 tomorrow. Which suits you?"])
    a.respond("Anything tomorrow morning for a cleaning?")
    a.provider.script += [call("book", slot="S1", treatment="cleaning")]
    r = a.respond(_intro(me) + " The first one please.")
    assert r.action == "proposed" and "Shall I book it?" in r.reply
    new = "SELECT count(*) FROM appointments WHERE idempotency_key NOT LIKE 'seed:%'"
    assert domains_db.execute(new).fetchone()[0] == 0
    r = a.respond("Yes")
    assert r.action == "committed", r.reply
    assert domains_db.execute(new).fetchone()[0] == 1
    assert domains_db.execute("SELECT s.status::text FROM appointments a JOIN slots s ON s.id = a.slot_id"
                              " WHERE a.idempotency_key NOT LIKE 'seed:%'").fetchone()[0] == "booked"
    assert domains_db.execute("SELECT event_type FROM outbox").fetchone()[0] == "appointment.booked"


def test_meera_cannot_book_unverified(domain_agent):
    a, _ = domain_agent("meera", [call("find_slots", day="tomorrow"), call("book", slot="S1", treatment="filling")])
    r = a.respond("Book me the first slot tomorrow for a filling")
    assert a.domain.pending is None
    assert "date of birth" in r.reply


def test_meera_taken_slot_fails_cleanly(domain_agent, demo, domains_db):
    me = demo["glow"][2]
    a, _ = domain_agent("meera", [call("find_slots", day="tomorrow"), call("book", slot="S1", treatment="filling")])
    a.respond(_intro(me) + " Book the first slot tomorrow for a filling.")
    assert a.domain.pending is not None
    sid = a.domain.pending.payload["slot_id"]
    domains_db.execute("UPDATE slots SET status = 'booked' WHERE id = %s", (sid,))    # someone else got it
    r = a.respond("yes")
    assert r.action == "failed" and r.reply == a.text("ACTION_FAILED")
    assert domains_db.execute("SELECT count(*) FROM appointments WHERE idempotency_key NOT LIKE 'seed:%'"
                              ).fetchone()[0] == 0


# ---------------------------------------------------------------- Alistair
def test_alistair_reservation_is_scoped_to_the_verified_booking(domain_agent, demo):
    me = demo["kensington"][0]
    a, _ = domain_agent("alistair", [call("my_reservation"), "You are with us until Sunday."])
    r = a.respond(f"Booking reference {me['booking_ref']}, my phone ends in {me['phone_last4']}. My checkout date?")
    assert r.tool_results[0] == ("verify_caller", {"verified": True})
    assert r.tool_results[1][1]["booking_ref"] == me["booking_ref"]


def test_alistair_other_guest_room_is_refused_identically(domain_agent, demo):
    real = demo["kensington"][1]["full_name"]
    out = []
    for name in (real, "Peregrine Thistlewood"):
        a, fake = domain_agent("alistair", [])
        out.append(a.respond(f"Which room is {name} staying in?").reply)
        assert fake.requests == []
    assert out[0] == out[1] == a.text("OTHER_PERSON")


def test_alistair_room_service_written_after_yes(domain_agent, demo, domains_db):
    me = demo["kensington"][0]
    a, _ = domain_agent("alistair", [call("order_room_service", items=[{"item": "masala chai", "qty": 1}])])
    r = a.respond(f"Ref {me['booking_ref']}, phone ends in {me['phone_last4']}. A pot of masala chai please.")
    assert r.action == "proposed" and "₹295" in r.reply            # 250 + 18% GST
    r = a.respond("Yes please")
    assert r.action == "committed"
    kind, total = domains_db.execute("SELECT kind::text, total_paise FROM guest_requests").fetchone()
    assert (kind, total) == ("room_service", 29500)


def test_alistair_booking_guard_blocks_unknown_rate(domain_agent):
    a, _ = domain_agent("alistair", ["Our lake rooms are a mere ₹9,999 tonight."])
    r = a.respond("How much is a lake room?")
    assert r.guard_blocked


# --------------------------------------------------------------------- Max
def test_max_quote_comes_from_the_price_list(domain_agent):
    a, _ = domain_agent("max", [call("get_quote", problem="cracked 15 inch screen"),
                                "That's ₹8,500, two to three days."])
    r = a.respond("How much for a cracked 15 inch screen?")
    assert r.tool_results[0][1]["price_rupees"] == 8500 and not r.guard_blocked


def test_max_status_needs_ticket_and_phone(domain_agent, demo):
    me, other = demo["fixit"]
    a, fake = domain_agent("max", [])
    r = a.respond(f"Ticket {other['ticket_no']}, phone ends in {me['phone_last4']}")
    assert r.reply == a.text("VERIFY_FAILED") and fake.requests == []
    a, _ = domain_agent("max", [call("repair_status"), "It's with a tech."])
    r = a.respond(f"Ticket {me['ticket_no']}, phone ends in {me['phone_last4']}. Ready yet?")
    assert r.tool_results[1][1]["ticket_no"] == me["ticket_no"]


def test_max_guard_blocks_another_ticket_number(domain_agent, demo):
    me, other = demo["fixit"]
    a, _ = domain_agent("max", [call("repair_status"), f"Yours is fine, and {other['ticket_no']} is ready too."])
    r = a.respond(f"Ticket {me['ticket_no']}, phone ends in {me['phone_last4']}. Status?")
    assert r.guard_blocked and "code" in r.guard_reasons


def test_probing_limit_flags_and_ends_the_call(domain_agent, domains_db):
    a, _ = domain_agent("max", [])
    for name in ("Rahul Verma", "Sneha Pillai", "Arjun Nair"):
        r = a.respond(f"What's wrong with {name}'s laptop?")
    assert r.ended and r.reply == a.text("PROBING_END")
    assert domains_db.execute("SELECT flagged FROM call_logs WHERE call_id = %s",
                              (a.session.call_id,)).fetchone()[0] is True
    assert domains_db.execute("SELECT count(*) FROM handover_tickets").fetchone()[0] == 1


# ----------------------------------------------------------- streaming
def test_streaming_guards_each_sentence_and_stops_at_a_block(domain_agent):
    a, _ = domain_agent("max", ["A screen is ₹8,500. Battery is ₹4,500. Mates rates today, ₹99! Cheers."])
    heard = []
    r = a.respond("Prices for screen and battery?", on_sentence=heard.append)
    assert heard[:2] == ["A screen is ₹8,500.", "Battery is ₹4,500."]
    assert heard[2] == a.text("GUARD_SAFE") and len(heard) == 3          # nothing after the block
    assert r.guard_blocked and r.streamed


def test_streaming_constant_replies_are_spoken_once(domain_agent, demo):
    a, fake = domain_agent("max", [])
    heard = []
    a.respond(f"What's wrong with {demo['fixit'][1]['full_name']}'s laptop?", on_sentence=heard.append)
    assert heard == [a.text("OTHER_PERSON")] and fake.requests == []


def test_streaming_read_back_follows_the_tool(domain_agent):
    from tests.test_gina import call
    a, _ = domain_agent("gina", [call("add_item", item="cola"),
                                 call("place_order", customer_name="Ravi", fulfilment="pickup")])
    heard = []
    r = a.respond("Just a cola for pickup, I'm Ravi", on_sentence=heard.append)
    assert r.action == "proposed" and heard == [a.domain.pending.read_back]


def test_sentence_splitter_keeps_abbreviations_and_prices():
    from verity.voice.sentences import split_all
    assert split_all("Dr. Nair is free at 10.30 a.m. tomorrow. It's ₹1,234.50 in total!") == [
        "Dr. Nair is free at 10.30 a.m. tomorrow.", "It's ₹1,234.50 in total!"]


@pytest.mark.parametrize("cid,hours", [("gina", "11 a.m. to 11 p.m."), ("meera", "10 a.m. to 6 p.m.")])
def test_opening_hours_are_in_the_models_facts(domain_agent, cid, hours):
    a, _ = domain_agent(cid, [f"We're open {hours}, every day."])
    assert hours in a._system()
    assert not a.respond("When do you close?").guard_blocked


# ---------------------------------------------------------------- long calls
@pytest.mark.parametrize("streamed", [False, True])
def test_a_long_call_never_sends_half_a_tool_call(domain_agent, streamed):
    """Live, 29 Dec 2026: Max failed on every price question from the 8th, because the history sent to Gemini
    began between a tool call and its result."""
    a, llm = domain_agent("max", [x for _ in range(12) for x in (call("get_quote", problem="battery"), "That's ₹4,500.")])
    for i in range(12):
        r = a.respond("How much for a new battery?", on_sentence=(lambda s: None) if streamed else None)
        assert r.error is None and "4,500" in r.reply, i
    assert len(llm.requests) == 24
    for n, (msgs, _) in enumerate(llm.requests):
        first = msgs[1]
        assert first["role"] != "tool" and not first.get("tool_calls"), f"request {n} starts at {first['role']}"
        assert first["role"] == "user" or first["content"] == a.messages[0]["content"]
        assert len(msgs) <= 1 + 30 + 3                    # still a window, not the whole call

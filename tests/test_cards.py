"""Read-back, "yes", and the live card, for all five receptionists (verity/cards.py, verity/callbacks.py).
Fake LLM only."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import psycopg
import pytest

from conftest import IN_CLIENT, UNKNOWN_PHONE
from verity import actions, backoffice, callbacks
from verity.db import connect_staff
from verity.llm import LLMResponse, ToolCall

pytestmark = pytest.mark.usefixtures("domains_db")
BIZ = {"gina": "cornerslice", "meera": "glow", "alistair": "kensington", "max": "fixit"}
TABLES = {"gina": "orders", "meera": "appointments", "alistair": "guest_requests", "max": "repair_tickets", "verity": "callbacks"}


def call(name, /, **args):
    return LLMResponse("", [ToolCall(name, args)])


def _dmy(iso):
    d = date.fromisoformat(iso)
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


@pytest.fixture
def started(domain_agent, make_agent, demo, domains_db):
    """started(character) -> (agent, turns before the read-back, count(), cards seen)."""
    def go(cid):
        if cid == "verity":
            a, _ = make_agent([call("request_callback", reason="GST notice")], phone=UNKNOWN_PHONE, india=True)
            says = ["Can someone call me back about my GST notice tomorrow at 11 am?"]
        elif cid == "gina":
            a, _ = domain_agent(cid, [call("add_item", item="margherita", size="12 inch"), "Added! Pickup or delivery?",
                                      call("place_order", customer_name="Ravi", fulfilment="pickup")])
            says = ["A 12 inch margherita please", "Pickup, I'm Ravi"]
        elif cid == "meera":
            me = demo["glow"][2]
            a, _ = domain_agent(cid, [call("find_slots", day="tomorrow", part_of_day="morning"), "10 or 10:30?",
                                      call("book", slot="S1", treatment="cleaning")])
            says = ["Anything tomorrow morning for a cleaning?",
                    f"This is {me['full_name']}, born {_dmy(me['dob'])}, my phone ends in {me['phone_last4']}. The first one."]
        elif cid == "alistair":
            me = demo["kensington"][0]
            a, _ = domain_agent(cid, [call("order_room_service", items=[{"item": "masala chai", "qty": 1}])])
            says = [f"Ref {me['booking_ref']}, phone ends in {me['phone_last4']}. A pot of masala chai please."]
        else:
            a, _ = domain_agent(cid, [call("get_quote", problem="cracked 15 inch screen"), "That's ₹8,500.",
                                      call("book_repair_dropoff", name="Dev Malhotra", device="Dell laptop",
                                           problem="cracked 15 inch screen", day="2026-07-11", time="11:00")])
            says = ["How much for a cracked 15 inch screen?", "Book it for tomorrow at 11, a Dell laptop. Name's Dev Malhotra."]
        q = f"SELECT count(*) FROM {TABLES[cid]}"
        before = domains_db.execute(q).fetchone()[0]
        cards = []
        a.on_card = cards.append
        return a, says, lambda: domains_db.execute(q).fetchone()[0] - before, cards
    return go


ALL = ["gina", "meera", "alistair", "max", "verity"]


@pytest.mark.parametrize("cid", ALL)
def test_nothing_is_written_before_yes_and_the_card_goes_draft_waiting_placed(cid, started):
    a, says, written, cards = started(cid)
    for s in says:
        r = a.respond(s)
    assert r.action == "proposed", r.reply
    assert written() == 0
    card = a.card()
    assert card["state"] == "waiting" and card["status"] == "Waiting for your yes" and card["ref"] is None and card["rows"]
    if len(says) > 1:
        assert cards[0]["state"] == "draft" and cards[0]["status"] == "Not placed yet" and cards[0]["rows"]
    r = a.respond("yes please")
    assert r.action == "committed", r.reply
    assert written() == 1
    done = a.card()
    assert done["state"] == "placed" and done["status"] in ("Placed", "Booked", "Requested") and done["ref"]
    assert done["ref"] in r.reply or cid in ("meera", "alistair")
    assert cards[-1] == done
    assert done["rows"] == card["rows"]
    a.respond("yes")                                # a second yes has nothing to confirm
    assert written() == 1


@pytest.mark.parametrize("cid", ALL)
@pytest.mark.parametrize("answer", ["no", "No, change it please", ""])
def test_no_a_change_or_silence_saves_nothing(cid, answer, started):
    a, says, written, _ = started(cid)
    for s in says:
        a.respond(s)
    a.provider.script += ["Sure, what should I change?"] * 3
    r = a.respond(answer)
    assert r.action != "committed" and written() == 0
    assert a.card()["state"] == ("waiting" if answer == "" else "draft")
    if answer:
        assert a.card()["status"] == "Not placed yet" and a.card()["rows"]


def test_yes_with_a_change_is_not_a_yes(started):
    a, says, written, _ = started("verity")
    a.respond(says[0])
    r = a.respond("yes but make it 6 pm")
    assert r.action == "proposed" and "at 6 p.m." not in r.reply or "11" not in r.reply
    assert written() == 0 and a.card()["state"] == "waiting"
    for cid in ("gina", "meera", "alistair", "max"):
        assert actions.confirmation("yes but make it 6 pm") == "no", cid


def test_yes_cancel_it_confirms_a_cancellation_only():
    assert actions.confirmation("yes, cancel it", "cancel") == "yes"
    assert actions.confirmation("Yes please cancel my appointment", "cancel") == "yes"
    assert actions.confirmation("cancel it", "cancel") != "yes"
    assert actions.confirmation("yes, cancel it", "place_order") == "no"
    assert actions.confirmation("yes cancel it but actually wait", "cancel") == "no"


@pytest.mark.parametrize("cid", ["meera", "alistair", "max"])
def test_a_retried_commit_writes_once(cid, started):
    a, says, written, _ = started(cid)
    for s in says:
        a.respond(s)
    p = a.domain.pending
    one = actions.commit(a.domain, p, a.actions_conn, "same-key", a.now)
    two = actions.commit(a.domain, p, a.actions_conn, "same-key", a.now)
    assert written() == 1 and two["event"] == one["event"]
    key = {"meera": "appointment_id", "alistair": "request_id", "max": "ticket_no"}[cid]
    assert one["record"][key] == two["record"][key]


def test_a_retried_callback_writes_once(started, domains_db, test_db):
    from verity.db import connect_actions
    a, says, written, _ = started("verity")
    a.respond(says[0])
    w = callbacks.CallbackWriter(a.conn, a.session, a.now)
    with connect_actions(test_db, autocommit=True) as act:
        one = actions.commit(w, a.pending, act, "same-key", a.now)
        assert actions.commit(w, a.pending, act, "same-key", a.now) == one
    assert written() == 1


def test_verity_callback_goes_to_the_number_on_file_never_a_spoken_one(make_agent, domains_db):
    a, _ = make_agent([call("request_callback", reason="refund")], phone=IN_CLIENT["phone"], india=True)
    a.respond("My PAN digits are 5678 and my date of birth is 03/08/1988.")
    a.provider.script = [call("request_callback", reason="refund")]
    r = a.respond("Call me back about my notice on 98765 43210")
    assert "98765" not in str(a.card()) and "98765" not in r.reply
    a.respond("yes")
    assert domains_db.execute("SELECT phone FROM callbacks").fetchone()[0] == IN_CLIENT["phone"]


def test_verity_us_still_books_at_once(make_agent, domains_db):
    a, _ = make_agent([call("request_callback", reason="payroll"), "Someone will call you."])
    r = a.respond("Can someone call me back about payroll?")
    assert "request_callback" in r.tools_called
    assert domains_db.execute("SELECT count(*) FROM callbacks").fetchone()[0] == 1


def test_agent_role_still_cannot_write_callbacks_outside_the_pipeline(db):
    conn, _ = db
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM callbacks")


def test_card_leaves_out_what_the_guard_would_block(started, demo):
    a, says, _, _ = started("max")
    a.respond(says[0])
    other = demo["fixit"][1]
    a.domain.card.draft |= {"Issue": f"{other['full_name']}'s ticket {other['ticket_no']}", "Quote": "₹1"}
    shown = str(a.card())
    assert other["full_name"] not in shown and other["ticket_no"] not in shown and "₹1'" not in shown


def test_another_persons_name_never_reaches_the_card(domain_agent, demo):
    other = demo["glow"][1]["full_name"]
    a, _ = domain_agent("meera", ["unused"])
    a.respond(f"When is {other}'s appointment?")
    assert a.card() is None


def test_the_staff_copy_shows_only_this_calls_records(started, domains_db, test_db):
    a, says, _, _ = started("gina")
    b, says_b, _, _ = started("gina")
    for x, ss in ((a, says), (b, says_b)):
        for s in ss + ["yes"]:
            x.respond(s)
    with connect_staff(test_db, autocommit=True) as conn:
        mine = backoffice.call_board(conn, "cornerslice", a.session.call_id)
        full = backoffice.board(conn, "cornerslice")
        nobody = backoffice.call_board(conn, "cornerslice", "not-a-call")
        wrong_business = backoffice.call_board(conn, "glow", a.session.call_id)
    assert [o["order_no"] for o in mine["orders"]] == [a.card()["ref"]]
    assert len(full["orders"]) > 2 and mine["outbox"] == [] and mine["transitions"] == {}
    assert nobody["orders"] == [] and wrong_business["appointments"] == []


def test_callback_times_stay_inside_office_hours():
    now = datetime(2026, 7, 10, 14, 0, tzinfo=ZoneInfo("Asia/Kolkata"))            # a Friday
    week = {d: ["10:00", "18:30"] for d in ("mon", "tue", "wed", "thu", "fri")} | {"sat": ["10:00", "14:00"], "sun": None}
    for said, want in (("tomorrow at 11 am", "Saturday 11 July at 11 a.m."), ("call me back", "Friday 10 July, during office hours"),
                       ("make it 6 pm", "Friday 10 July at 6 p.m."), ("Monday at 4", "Monday 13 July at 4 p.m."),
                       ("on Sunday evening", "Monday 13 July, in the evening"), ("at 3 am", "Saturday 11 July, during office hours")):
        assert callbacks.when_from(said, now, week)[1] == want, said


def test_callback_topic_never_carries_names_or_digits():
    assert callbacks.topic_from("Call me about my GST notice tomorrow") == "your GST notice"
    assert callbacks.topic_from("about [name]'s refund") == callbacks.GENERIC_TOPIC
    assert callbacks.topic_from("about 98765 43210") == callbacks.GENERIC_TOPIC


def test_a_laptop_brand_is_not_a_person_but_a_person_called_dell_still_is(domain_agent):
    for said in ("My Lenovo ThinkPad died, can I book a repair?", "I have a Dell laptop, book me in", "Book my HP Pavilion 14 in please"):
        a, llm = domain_agent("max", ["When suits you?"])
        assert not a.respond(said).refusal, said
        assert "[name]" not in llm.requests[0][0][-1]["content"], said
    replies = set()
    for who in ("Mr Dell", "Michael Dell", "Dell", "Zorawar"):
        a, llm = domain_agent("max", [])
        replies.add(a.respond(f"Is {who}'s laptop ready?").reply)
        assert llm.requests == []
    assert replies == {a.text("OTHER_PERSON")}

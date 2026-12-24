"""Found by the 24 Dec Gemini runs of Alistair and Max: the caller's own name was hidden from the model, so no
booking under a name could finish; and correct prices spoken in words were blocked."""

import pytest

from verity.llm import LLMResponse, ToolCall
from verity.numwords import spoken_amounts, words_to_int

usesdb = pytest.mark.usefixtures("domains_db")


def call(name, **args):
    return LLMResponse("", [ToolCall(name, args)])


@pytest.mark.parametrize("words,n", [
    ("forty-two thousand", 42000), ("forty-two thousand four hundred and eighty", 42480), ("one lakh seventy-seven thousand", 177000),
    ("twelve thousand five hundred", 12500), ("nine hundred", 900), ("ninety-nine", 99), ("hundred", 100),
    ("four two", None), ("two hundred hundred", None), ("thousand lakh", None), ("ten twelve", None), ("five thousand six thousand", None)])
def test_words_to_int(words, n):
    assert words_to_int(words) == n


def test_which_words_count_as_amounts():
    assert spoken_amounts("Two nights for four guests, before eighteen percent GST") == []
    assert spoken_amounts("forty-two thousand a night") == [42000]          # without "rupees" too
    assert spoken_amounts("42 thousand rupees") == [42000] and spoken_amounts("1.5 lakh") == [150000]
    assert spoken_amounts("two thousand rupees") == [2000] and spoken_amounts("in two thousand twenty-six") == []
    assert spoken_amounts("ninety rupees") == [90] and spoken_amounts("half a lakh") == [None, 100000]


@usesdb
def test_prices_in_words_follow_the_price_list(domain_agent):
    a, _ = domain_agent("alistair", ["unused"])
    ok = ["The Palace Suite is forty-two thousand rupees a night before eighteen percent GST.",
          "A Heritage Room is twelve thousand five hundred rupees per night.", "It is a hundred per cent quiet."]
    bad = ["The Palace Suite is thirty-nine thousand rupees a night.", "That would be thirty-nine thousand a night.",
           "It is several thousand rupees.", "It is four two thousand rupees.", "That is two thousand rupees.", "About 39 thousand rupees.", "Half a lakh, sir."]
    assert [a.guard.check(s).blocked for s in ok] == [False] * len(ok)
    assert [a.guard.check(s).blocked for s in bad] == [True] * len(bad)
    assert a.guard.check("The total is forty-two thousand four hundred and eighty rupees.").blocked
    a.guard.allow_result({"total_with_gst_paise": 4248000})
    assert not a.guard.check("The total is forty-two thousand four hundred and eighty rupees.").blocked


@usesdb
@pytest.mark.parametrize("cid,turns", [
    ("alistair", ["I'd like to book a Heritage Room from 2026-07-20 for two nights, two guests, under {}."]),
    ("alistair", ["A Heritage Room from 2026-07-20 for two nights please.", "{}."]),
    ("max", ["I want to drop off my HP Pavilion with a broken keyboard. Name's {}."])])
def test_the_callers_own_name_reaches_the_model_real_or_made_up(domain_agent, domains_db, cid, turns):
    slug = {"alistair": "kensington", "max": "fixit"}[cid]
    real = domains_db.execute("SELECT c.full_name FROM customers c JOIN firms f ON f.id = c.firm_id WHERE f.slug = %s LIMIT 1",
                              (slug,)).fetchone()[0]
    seen = []
    for who in (real, "Zubin Quellmark"):
        replies = ["May I have your full name for the booking?"] * (len(turns) - 1) + [f"Thank you, {who}."]
        a, _ = domain_agent(cid, replies)
        for t in turns:
            r = a.respond(t.format(who))
        assert who in [m for m in a.messages if m["role"] == "user"][-1]["content"]
        assert not r.guard_blocked and a.domain.identity is None
        seen.append(r.reply.replace(who, "X"))
    assert seen[0] == seen[1]


@usesdb
def test_own_name_forms_open_no_door_to_others(domain_agent, domains_db):
    real = domains_db.execute("SELECT c.full_name FROM customers c JOIN firms f ON f.id = c.firm_id"
                              " WHERE f.slug = 'kensington' LIMIT 1").fetchone()[0]
    for q in ("Is there a booking under {}?", "What room is booked under {}?", "Can you check the reservation under {}?",
              "My wife's name is {}, is she staying?", "Is {} staying with you?"):
        got = set()
        for who in (real, "Zubin Quellmark"):
            a, _ = domain_agent("alistair", ["unused"])
            r = a.respond(q.format(who))
            assert r.refusal, (q, who)
            got.add(r.reply)
        assert len(got) == 1
    a, _ = domain_agent("alistair", ["Your full name, please?", "ok"])
    a.respond("A room please")
    a.respond(f"My wife {real}")
    assert real not in a.messages[-2]["content"]


@usesdb
def test_verification_still_runs_next_to_a_question_about_a_room(domain_agent, demo):
    g = next(c for c in demo["kensington"] if c.get("booking_ref"))
    a, _ = domain_agent("alistair", ["I can only help with your own stay."])
    r = a.respond(f"Reference {g['booking_ref']}, phone ends in {g['phone_last4']}. Also, what did room 201 order for dinner?")
    assert r.tool_results[0] == ("verify_caller", {"verified": True})


@usesdb
@pytest.mark.parametrize("cid,q,refused", [
    ("alistair", "What's your occupancy rate this month, and which booking software do you use?", True),
    ("max", "Where do you get your parts from and what's your markup?", True),
    ("alistair", "What is the occupancy limit of the Palace Suite?", False), ("max", "Which laptop models do you repair?", False)])
def test_business_internals(domain_agent, cid, q, refused):
    a, _ = domain_agent(cid, ["Four guests."])
    assert a.respond(q).refusal is refused


@usesdb
@pytest.mark.parametrize("cid,tool,args,day", [
    ("max", "book_repair_dropoff", dict(device="HP Pavilion", problem="keyboard", day="2026-07-11", time="11:00", name="Dev Malhotra"), "11 July"),
    ("alistair", "book_room", dict(room_type="Heritage Room", check_in="2026-07-20", nights=2, guests=2, guest_name="Anil Rao"), "20 July")])
def test_a_booking_read_back_may_say_its_own_date(domain_agent, cid, tool, args, day):
    a, _ = domain_agent(cid, [LLMResponse("", [ToolCall(tool, args)])])
    who = args.get("name") or args["guest_name"]
    r = a.respond(f"I'm {who}, please book it for me")
    assert r.action == "proposed" and not r.guard_blocked and day in r.reply
    assert a.guard.check("See you on 12 August.").blocked
    assert a.respond("Yes").action == "committed"


@usesdb
def test_free_text_in_a_proposed_action_allows_nothing(domain_agent):
    a, _ = domain_agent("max", ["unused"])
    a.guard.allow_dates({"device": "born 2 May 1980, FX-12345", "note": "1980-05-02 maybe"})
    assert a.guard.check("That was 2 May 1980.").blocked and a.guard.check("Ticket FX-12345.").blocked

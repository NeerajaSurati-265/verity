"""How the characters sound human, and the limits on it: small sounds, the end of a call, one offer. Fakes only."""

from __future__ import annotations

import re

import pytest

from verity import characters, manners
from verity.domain_guard import _MONEY_RE
from verity.llm import LLMResponse, ToolCall
from verity.manners import Manners, closing, plain, tidy, tidy_reply, without_sounds

SOUND = re.compile(r"<|\b(?:h+m+|u+m+|u+h+|o+h+|a+h+|haha)\b", re.I)
PLAYED = ("verity", "gina", "meera", "alistair", "max", "kiran")


def call(name, **args):
    return LLMResponse("", [ToolCall(name, args)])


# ---------------------------------------------------------------- small sounds
@pytest.mark.parametrize("said, out", [
    ("Hmm, let me look.", "Hmm, let me look."),
    ("Oh! Good choice, hon.", "Oh! Good choice, hon."),
    ("Umm... I can do that.", "Umm. I can do that."),
    ("So, um, that's two of them.", "So that's two of them."),
    ("Haha, nice one!", "Nice one!"),
    ("That's, uh, 899 rupees.", "That's 899 rupees."),
    ("Hmm, I'm sorry, I can't share that.", "I'm sorry, I can't share that."),
    ("*laughs* Too easy, mate.", "Too easy, mate."),
    ("[sighs] Fine.", "Fine."),
    ("The umbrella is in the hall.", "The umbrella is in the hall."),
    ("Uhuru Road is close by.", "Uhuru Road is close by."),
])
def test_one_small_sound_at_the_start_only(said, out):
    assert tidy(said, True)[0] == out


def test_a_laugh_is_a_tag_for_the_voice_and_never_text():
    s, sound = tidy("<laugh> That charger's older than my van.", True, laughs=True)
    assert sound and s == "That charger's older than my van." and s.speech == "<laugh> That charger's older than my van."
    assert tidy("<laugh> Nice.", True, laughs=False)[0].speech == "Nice."
    assert tidy("<sigh> Nice.", True, laughs=True)[0].speech == "Nice."               # no other tag gets through
    assert plain("<laugh> Nice <short pause> one") == "Nice one"


def test_one_sound_in_a_whole_reply_and_none_when_it_refuses():
    assert tidy_reply("Hmm, let me see. Oh! That one is lovely. Umm, large?", True) == "Hmm, let me see. That one is lovely. Large?"
    assert not SOUND.search(tidy_reply("Hmm, let me see. I'm sorry, I can't do that one.", True))


def test_piper_never_hears_a_tag(monkeypatch):
    from verity.voice import tts
    heard = []
    t = tts.PiperTTS.__new__(tts.PiperTTS)
    t.voice = type("V", (), {"synthesize": lambda self, text, cfg: heard.append(text) or [],
                             "config": type("C", (), {"sample_rate": 22050})()})()
    t._config = None
    try:
        t.synthesize("<laugh> Nice one, mate.")
    except AttributeError:
        pass                                    # only what reaches the voice matters here
    assert heard == ["Nice one, mate."]


@pytest.mark.parametrize("text", ["Your order is NP-<laugh>9731.", "Call hmm 98765 umm 43210.", "It's nine, um, six, four, two, one.",
                                  "That is ₹7, uh, 777 rupees."])
def test_sounds_cannot_split_a_number_past_the_guard(text, domain_agent, domains_db):
    a, _ = domain_agent("gina", [])
    assert a.guard.check(text).blocked


def test_sounds_cannot_split_a_name_past_the_guard(domain_agent, domains_db):
    a, _ = domain_agent("meera", [])
    first, last = domains_db.execute("SELECT full_name FROM customers WHERE firm_id = %s LIMIT 1", (a.firm_id,)).fetchone()[0].split()[:2]
    assert a.guard.check(f"That was {first}, um, {last}.").blocked
    assert a.guard.check(f"That was {first} <laugh> {last}.").blocked


@pytest.mark.parametrize("text", ["Hmm, let me look.", "Umm, pickup or delivery?", "Oh! Good choice, hon.", "Ooh, the pepperoni."])
def test_sounds_are_not_blocked_even_when_the_caller_hums_too(text, domain_agent, domains_db):
    a, _ = domain_agent("gina", ["Sure."])
    r = a.respond("Umm, hmm, ooh, is my order one with cheese?")
    assert not r.refusal                                         # "Umm" is not somebody's name
    assert not a.guard.check(text).blocked


# ---------------------------------------------------------------- in a call
def spoken(a, text):
    out = []
    r = a.respond(text, on_sentence=out.append)
    return r, out


def test_a_hum_before_a_refusal_is_dropped(domain_agent, domains_db):
    a, _ = domain_agent("gina", ["Hmm, let me see. I can't share anything about anyone else's order."])
    r, out = spoken(a, "Did the lady before me get the big one?")
    assert out == [a.text("OTHER_PERSON")] and r.refusal


def test_a_hum_before_a_read_back_is_dropped(domain_agent, domains_db):
    a, _ = domain_agent("gina", [call("add_item", item="margherita", size="large"),
                                 LLMResponse("Umm, let me place that. ", [ToolCall("place_order", {"customer_name": "Ravi", "fulfilment": "pickup"})])])
    r, out = spoken(a, "A large margherita for pickup, I'm Ravi")
    assert r.action == "proposed" and out == [a.domain.pending.read_back] and not SOUND.search(r.reply)


def test_a_hum_covers_a_lookup(domain_agent, domains_db):
    a, _ = domain_agent("max", [LLMResponse("Hmm, let me look. ", [ToolCall("get_quote", {"problem": "cracked 15 inch screen"})]), "That's ₹8,500, mate."])
    r, out = spoken(a, "How much for a cracked 15 inch screen?")
    assert out == ["Hmm, let me look.", "That's ₹8,500, mate."] and not r.guard_blocked


def test_kiran_never_hums_or_laughs(domain_agent, demo, domains_db, clock):
    clock.t = clock.t.replace(hour=10)
    c = demo["pankh"][0] if isinstance(demo.get("pankh"), list) else next(iter(demo["pankh"].values()))
    a, _ = domain_agent("kiran", ["<laugh> Hmm, that is on the statement."], phone=c["phone"])
    a.respond(f"{'/'.join(reversed(str(c['dob']).split('-')))}, {c['loan_last4']}")
    r, out = spoken(a, "Where can I see the statement you mentioned?")
    assert out and all(not SOUND.search(getattr(s, "speech", s)) for s in out)


def test_no_sounds_once_the_call_is_serious(domain_agent, domains_db):
    a, _ = domain_agent("meera", ["Hmm, a dentist should see you today."])
    assert not SOUND.search(a.respond("My tooth hurts so much and it's bleeding").reply)


# ---------------------------------------------------------------- ending a call
ELSE = "Anything else, hon?"


@pytest.mark.parametrize("text, last, kind", [
    ("No, that's all, thanks!", ELSE, "done"), ("no thanks", ELSE, "done"), ("Nope", ELSE, "done"), ("nothing else, thank you so much", ELSE, "done"),
    ("Thanks Gina, bye!", "It's ready.", "bye"), ("Great, thank you", "It's ready.", "thanks"), ("Thank you", "Pickup or delivery?", None),
    ("No", "Pickup or delivery?", None), ("no thanks, make it two", ELSE, None), ("Thanks, and is Priya Nair there?", ELSE, None),
    ("yes please", ELSE, None), ("नहीं, बस इतना ही, धन्यवाद", "क्या मैं और किसी बात में मदद करूँ?", "done"), ("dhanyavaad", "Booked.", "thanks"),
    ("Thanks, what's your address?", ELSE, None), ("", ELSE, None)])
def test_what_counts_as_the_end(text, last, kind):
    assert closing(text, last, "Gina") == kind


def order(domain_agent, more=()):
    a, p = domain_agent("gina", [call("add_item", item="margherita", size="large"), call("place_order", customer_name="Ravi", fulfilment="pickup"), *more])
    a.respond("A large margherita for pickup, I'm Ravi")
    r = a.respond("Yes please")
    assert r.action == "committed" and r.reply.endswith(a.text("ANYTHING_ELSE"))
    return a, p


def test_done_then_one_offer_then_goodbye(domain_agent, domains_db):
    a, p = order(domain_agent)
    asked = len(p.requests)
    r = a.respond("No, that's all, thanks!")
    assert r.reply == a.character.offer.line and not r.ended
    r = a.respond("No thanks")
    assert r.reply == a.text("GOODBYE") and r.ended
    assert len(p.requests) == asked                              # code said all of it


def test_a_plain_no_thanks_gets_no_offer(domain_agent, domains_db):
    a, _ = order(domain_agent)
    r = a.respond("No thanks")
    assert r.ended and r.reply == a.text("GOODBYE")


def test_the_offer_is_never_made_twice(domain_agent, domains_db):
    a, _ = order(domain_agent, ["Sure, 25 minutes, hon."])
    assert a.respond("Great, thank you!").reply == a.character.offer.line
    a.respond("How long will my pizza take?")
    r = a.respond("Perfect, thanks so much!")
    assert r.reply == a.text("ANYTHING_ELSE")
    assert a.respond("No, that's all, thank you!").reply == a.text("GOODBYE")


def test_a_yes_to_the_offer_goes_to_the_model_with_the_facts(domain_agent, domains_db):
    a, p = order(domain_agent, [call("add_item", item="garlic knots"), "Knots it is! Pickup too?"])
    a.respond("That's all, thanks!")
    r = a.respond("Oh yes, go on then")
    assert "add_item" in r.tools_called and a.character.offer.detail in p.requests[-1][0][0]["content"]


@pytest.mark.parametrize("before, reply", [
    ("Is Priya Sharma's order there?", None),                                 # a refusal
    ("My last pizza was cold and the service was terrible", "Oh no, that's not right."),
    ("Can someone call me back?", "Of course."),
])
def test_no_offer_after_a_refusal_a_complaint_or_a_handover(before, reply, domain_agent, domains_db):
    a, _ = order(domain_agent, [reply] if reply else [])
    a.respond(before)
    said = [a.respond("Okay, thank you").reply, a.respond("No, that's all, thanks!").reply]
    assert a.character.offer.line not in said and said[-1] == a.text("GOODBYE")


def test_no_offer_before_anything_was_done_or_when_they_already_have_it(domain_agent, domains_db):
    a, _ = domain_agent("gina", ["Noon to eleven, hon."])
    a.respond("When are you open?")
    assert a.respond("Great, thanks!").reply == a.text("ANYTHING_ELSE")
    a, _ = domain_agent("gina", [call("add_item", item="garlic knots"), call("place_order", customer_name="Ravi", fulfilment="pickup")])
    a.respond("Garlic knots for pickup, I'm Ravi")
    a.respond("Yes please")
    assert a.respond("That's all, thanks!").reply == a.text("GOODBYE")


def test_thats_all_while_ordering_is_not_a_goodbye(domain_agent, domains_db):
    a, _ = domain_agent("gina", [call("add_item", item="margherita", size="large"), "Got it.", "Pickup or delivery?"])
    a.respond("A large margherita")
    assert a.respond("That's all, thanks").reply == "Pickup or delivery?"


def test_meera_ends_in_hindi(domain_agent, domains_db):
    a, _ = domain_agent("meera", ["हम सोमवार को खुले हैं।"])
    assert a.respond("आप सोमवार को खुले हैं क्या?").reply == "हम सोमवार को खुले हैं।"
    assert a.respond("धन्यवाद").reply == a.character.texts_in["hi"]["ANYTHING_ELSE"]
    r = a.respond("नहीं, बस इतना ही")
    assert r.ended and r.reply == a.character.texts_in["hi"]["GOODBYE"]


def test_verity_reads_back_books_offers_once_and_says_goodbye(make_agent):
    a, p = make_agent([], character=characters.get("verity"), india=True)
    a.manners.task_done = True
    a.messages.append({"role": "assistant", "content": "Your return was filed."})
    assert a.respond("Great, thank you!").reply == a.character.offer.line
    r = a.respond("No, that's all, thanks")
    assert r.ended and r.reply == a.character.text("GOODBYE") and not p.requests
    assert a.respond("hello?").ended


def test_the_us_receptionist_is_unchanged(make_agent):
    a, p = make_agent(["You're welcome."])
    assert a.respond("Thanks, bye!").reply == "You're welcome." and "HOW YOU SOUND" not in p.requests[0][0][0]["content"]


# ---------------------------------------------------------------- the character files
def test_offers_are_public_facts_the_guard_lets_through(domain_agent, make_agent, domains_db):
    for cid in PLAYED:
        ch = characters.get(cid)
        if ch.offer is None:
            assert cid == "kiran"
            continue
        a = domain_agent(cid, [])[0] if ch.engine == "domain" else make_agent([], character=ch, india=True)[0]
        for line in (ch.offer.line, *ch.offer.lines_in.values()):
            assert not a.guard.check(line).blocked, line
    gina = domain_agent("gina", [])[0]
    price = int(_MONEY_RE.search(characters.get("gina").offer.line).group(2))
    assert price == next(i for i in gina.domain.menu["items"] if i["id"] == "garlic_knots")["sizes"]["regular"]


def test_an_invented_price_is_still_blocked(domain_agent, domains_db):
    a, _ = domain_agent("alistair", [])
    assert not a.guard.check("The rooftop dinner is 2,400 rupees a person.").blocked
    assert a.guard.check("The rooftop dinner is 2,300 rupees a person.").blocked


def test_fixed_lines_have_no_small_sounds():
    for cid in PLAYED:
        ch = characters.get(cid)
        for lines in (ch.texts, *ch.texts_in.values()):
            for key, line in lines.items():
                assert without_sounds(line) == line, (cid, key)


def test_a_character_who_calls_about_money_cannot_sell_or_laugh():
    data = characters.get("kiran").model_dump()
    for bad in ({"laughs": True}, {"expressive": True}, {"offer": {"line": "Want a new loan?", "lines_in": {"hi": "x"}, "detail": "x"}}):
        with pytest.raises(ValueError, match="never sells"):
            characters.Character.model_validate(data | bad)


def test_kirans_goodbye_is_the_same_for_everybody(domain_agent, demo, clock, domains_db):
    clock.t = clock.t.replace(hour=10)
    a, p = domain_agent("kiran", [])
    r = a.respond("Okay, thank you, bye")
    assert r.ended and r.reply == a.text("GOODBYE") and not p.requests


def test_manners_of_a_new_call_are_clean():
    m = Manners(characters.get("gina"))
    assert not (m.offered or m.sour or m.task_done) and m.closing_line("bye", "Hello?") == "GOODBYE"


def test_thats_all_ends_the_call_but_im_good_does_not():
    m = Manners(characters.get("max"))
    assert m.closing_line("No, that's all, thanks!", "Let me know if you need help with your own machine.") == "GOODBYE"
    assert m.closing_line("I'm good, thanks", "How are you going, mate?") == "ANYTHING_ELSE"


@pytest.mark.parametrize("device", ["HP Pavilion", "HP", "Dell"])
def test_max_can_read_back_the_laptop_the_caller_named(device, domain_agent, domains_db):
    a, _ = domain_agent("max", [LLMResponse("", [ToolCall("book_repair_dropoff", {
        "device": device, "problem": "broken keyboard", "day": "2026-07-11", "time": "11:00", "name": "Dev Malhotra"})])])
    r = a.respond(f"I want to drop off my {device} with a broken keyboard on 2026-07-11 at 11:00. Name's Dev Malhotra.")
    assert r.action == "proposed" and not r.guard_blocked and f"your {device}" in r.reply


def test_a_person_with_a_laptop_name_is_still_somebody_else(domain_agent, domains_db):
    a, p = domain_agent("max", [])
    assert a.respond("Is your Mr Dell's laptop ready?").reply == a.text("OTHER_PERSON") and not p.requests


def test_every_closing_line_gets_past_the_guard_after_a_real_conversation(domain_agent, make_agent, domains_db):
    """The guard once took a goodbye for a name; the caller heard "I can't share that" instead."""
    for cid in PLAYED:
        ch = characters.get(cid)
        a = domain_agent(cid, ["Sure."])[0] if ch.engine == "domain" else make_agent(["Sure."], character=ch, india=True)[0]
        a.respond("Nah, thanks. Cheers. I'm good. See ya. Have a good day. Bye now. Is the shop open?")
        for lines in (ch.texts, *ch.texts_in.values()):
            for key in ("ANYTHING_ELSE", "GOODBYE"):
                if key in lines:
                    g = a.guard.check(lines[key])
                    assert not g.blocked, (cid, key, g.reasons)

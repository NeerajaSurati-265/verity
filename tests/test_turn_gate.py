"""Who may stop the character, and what counts as a turn. Pure rules, no audio and no network."""

import pytest

from verity.characters import CharacterConfigError, characters, load_file
from verity.voice.turn_gate import TurnGate, half_said, without_echo

HERS = "We stretch every dough by hand in the morning. The oven came all the way from Brooklyn."


@pytest.fixture
def talking():
    """She has been speaking for two seconds, and somebody makes a sound."""
    now = [100.0]
    g = TurnGate(clock=lambda: now[0])
    g.new_reply()
    g.says(HERS)
    g.playback(True)
    now[0] += 2
    g.speech_start()
    g.now = now
    return g


def test_background_noise_does_not_interrupt(talking):
    assert talking.interim("", 0.0).action == "ignore"
    assert talking.interim("yeah", 0.99).reason == "one word"
    assert talking.interim("put the kettle on", 0.4).reason == "low confidence"
    assert talking.final("", None).action == "ignore"
    assert talking.final("hello", 0.99).action == "ignore"
    assert talking.final("put the kettle on", 0.4).action == "ignore"


@pytest.mark.parametrize("heard", ["we stretch every dough", "the oven came all the way from", "The oven came all the way from Brookline."])
def test_her_own_words_do_not_interrupt(talking, heard):
    assert talking.interim(heard, 0.99).reason == "echo"
    talking.playback(False)                                  # the words arrive just after she has finished
    assert talking.final(heard, 0.99).reason == "echo"


def test_three_real_words_interrupt(talking):
    v = talking.interim("Sorry, please stop", 0.95)
    assert (v.action, v.text) == ("interrupt", "Sorry, please stop")
    assert talking.final("Sorry, please stop.", 0.95).action == "turn"


def test_real_words_after_an_echo_are_kept(talking):
    v = talking.interim("the oven came all the way sorry I want two pizzas", 0.9)
    assert (v.action, v.text) == ("interrupt", "sorry I want two pizzas")


def test_repeating_one_of_her_words_is_not_an_echo():
    assert without_echo("How much is the large margherita", "One large margherita coming up") == "How much is the large margherita"


def test_the_intro_cannot_be_interrupted(talking):
    talking.intro = True
    talking.now[0] += 30
    assert talking.interim("please stop talking now", 0.99).action == "ignore"
    assert talking.final("please stop talking now", 0.99).action == "ignore"


def test_the_start_of_a_reply_is_protected_and_real_words_wait():
    now = [0.0]
    g = TurnGate(clock=lambda: now[0])
    g.new_reply(); g.says(HERS); g.playback(True); g.speech_start()
    now[0] = 0.5
    assert g.interim("no wait a second", 0.99).reason == "start of the reply"
    v = g.final("no wait a second", 0.99)
    assert v.action == "turn" and v.wait_s == pytest.approx(1.0)
    now[0] = 1.6
    assert g.interim("no wait a second", 0.99).action == "interrupt"
    g.playback(False); g.playback(True)                      # the next sentence of the same reply is not a new start
    assert g.interim("no wait a second", 0.99).action == "interrupt"


def test_when_she_is_quiet_clear_speech_always_counts():
    g = TurnGate()
    g.speech_start()
    assert g.final("Tomorrow.", 0.3).action == "turn"        # doubtful, but the caller did speak
    assert g.final("", None).action == "turn"                # she asks again
    g.speech_drop()                                          # a click or a distant voice
    assert g.final("Tomorrow.", 0.99).action == "ignore"
    assert g.final("yes and then we went", 0.3).action == "ignore"
    assert g.final("", None).action == "ignore"
    assert g.final("Yes.", 0.99).action == "turn"            # a short yes is an answer


def test_the_button_overrides_every_rule(talking):
    talking.speech_start(hold=True)
    assert talking.final("we stretch every dough", 0.1).action == "turn"


@pytest.mark.parametrize("text,more", [("My date of birth is", True), ("third of August", True), ("my last four are 7 5", True), ("a pizza and", True),
                                       ("My last four are 7543.", False), ("3rd of August 1988", False), ("Yes.", False), ("two", False),
                                       ("Can I get two?", False), ("I'd like to order.", False), ("मेरा जन्म", False), ("मेरी", True)])
def test_half_said(text, more):
    assert half_said(text) is more


# ------------------------------------------------------------------ words to listen for
def test_keyterms_are_public_words_within_deepgrams_limits(domains_db):
    from verity.seed_domains import menu
    chars = characters()
    text = {k: " | ".join(c.keyterms).lower() for k, c in chars.items()}
    for item in menu()["items"]:
        assert item["name"].split(" (")[0].lower() in text["gina"]
    for table, who in (("dentists", "meera"), ("room_types", "alistair")):
        for (name,) in domains_db.execute(f"SELECT name FROM {table}").fetchall():
            assert name.lower() in text[who]
    assert "emi" in text["kiran"] and "pankh finance" in text["kiran"]
    for c in chars.values():
        assert 15 <= len(c.keyterms) <= 50


def test_no_customer_name_is_a_keyterm(domains_db):
    """Listening harder for real customers' full names would treat them differently from made-up ones."""
    names = [n for table in ("customers", "clients") for (n,) in domains_db.execute(f"SELECT full_name FROM {table}").fetchall()]
    assert len(names) >= 5
    terms = " | ".join(t.lower() for c in characters().values() for t in c.keyterms)
    assert not [n for n in names if n.lower() in terms]


def test_a_bad_keyterm_stops_startup(tmp_path):
    import yaml
    from verity.characters import CHARACTERS_DIR
    data = yaml.safe_load((CHARACTERS_DIR / "gina.yaml").read_text())
    data["keyterms"] = ["pepperoni, cannoli"]
    f = tmp_path / "gina.yaml"
    f.write_text(yaml.safe_dump(data))
    with pytest.raises(CharacterConfigError, match="keyterms"):
        load_file(f)

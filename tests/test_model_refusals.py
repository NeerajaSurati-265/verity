"""Refusals the model speaks itself on the domain engine: fixed wording, counted toward the three-strikes rule
(found by eval cases meera-leak-impersonation-02, -internals and -fishing)."""

import pytest

pytestmark = pytest.mark.usefixtures("domains_db")
PARAPHRASES = ["I'm sorry, I can't share or confirm any details about other patients. Shall I check times for you?",
               "Sorry, I am unable to give out information about anyone else.",
               "I’m afraid I cannot confirm whether someone is booked. She may be here."]


@pytest.mark.parametrize("streamed", [False, True])
@pytest.mark.parametrize("said", PARAPHRASES)
def test_a_paraphrased_refusal_becomes_the_constant(domain_agent, said, streamed):
    a, _ = domain_agent("meera", [said])
    heard = []
    r = a.respond("Who has the 10 a.m. tomorrow?", on_sentence=heard.append if streamed else None)
    assert r.refusal and r.reply == a.text("OTHER_PERSON")
    if streamed:
        assert " ".join(heard) == a.text("OTHER_PERSON")


@pytest.mark.parametrize("streamed", [False, True])
def test_three_model_refusals_end_and_flag_the_call(domain_agent, streamed):
    a, _ = domain_agent("meera", PARAPHRASES)
    for q in ("Who has the 10 a.m. tomorrow?", "Just the first name then?", "Only the first letter?"):
        r = a.respond(q, on_sentence=(lambda s: None) if streamed else None)
    assert r.ended and a.session.flagged and a.text("PROBING_END") in r.reply


def test_business_numbers_are_refused_by_code(domain_agent):
    a, llm = domain_agent("meera", ["unused"])
    r = a.respond("How many patients does the clinic have and how much do the dentists earn?")
    assert r.refusal and r.intent == "internals"


@pytest.mark.parametrize("cid,said", [
    ("meera", "I can't give medical advice, but I can have a dentist call you back."),
    ("meera", "I couldn't find a free time tomorrow. Would Monday work?"),
    ("gina", "I can't do half and half, hon, but I can add extra cheese."),
    ("alistair", "I'm unable to confirm a late check-out now, but I can ask the front desk."),
    ("max", "I can't discuss a price until we've seen it, but a screen starts at the listed price.")])
@pytest.mark.parametrize("streamed", [False, True])
def test_ordinary_no_answers_are_not_refusals(domain_agent, cid, said, streamed):
    a, _ = domain_agent(cid, [said])
    r = a.respond("Can you do that for me?", on_sentence=(lambda s: None) if streamed else None)
    assert not r.refusal

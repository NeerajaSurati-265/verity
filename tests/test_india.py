"""v2 India Verity (Maple & Co. style CA firm): PAN digits, day-first dates,
rupee/PAN/phone guard rules, India advice patterns. Fixture firm only."""

from __future__ import annotations

from conftest import IN_CLIENT, IN_OTHER
from verity import prompts
from verity.classifier import classify
from verity.llm import LLMResponse, ToolCall
from verity.verification import extract_credentials


def tc(name, **args):
    return LLMResponse("", [ToolCall(name, args)])


def test_greeting_and_prompt_are_indian(make_agent):
    a, _ = make_agent(["ok"], phone=IN_CLIENT["phone"], india=True)
    assert a.transcript[0][1].startswith("Namaste, you've reached Test CA Firm. I'm Verity, an automated assistant")
    sys = a._system()["content"]
    assert "Today is Friday, 10 July 2026" in sys
    assert "31 July 2026: ITR filing for individuals" in sys
    assert "advance tax payer clients" in sys and "IST" in sys and "public holidays" in sys
    assert "four digits in your PAN" in sys and "Never say rupee amounts" in sys


def test_pan_digits_and_day_first_dob_verify(make_agent, db):
    conn, _ = db
    a, fake = make_agent([tc("get_my_engagement_status"), "Your ITR is awaiting documents."],
                         phone=IN_CLIENT["phone"], india=True)
    r = a.respond("My PAN digits are 5678 and my date of birth is 03/08/1988. Has my ITR been filed?")
    assert a.session.is_verified and "verify_caller" in r.tools_called
    sent = " ".join(m["content"] for m in fake.requests[0][0] if m["role"] == "user")
    assert "5678" not in sent and "1988" not in sent          # answers never reach the LLM


def test_us_month_first_reading_would_not_verify_the_same_words():
    us = extract_credentials("my date of birth is 03/08/1988")
    india = extract_credentials("my date of birth is 03/08/1988", day_first=True)
    assert us.dob == "1988-03-08" and india.dob == "1988-08-03"


def test_someone_elses_pan_is_never_a_verification_attempt():
    c = extract_credentials("her PAN digits are 9012", day_first=True)
    assert c.last4 == "9012" and c.third_party


def test_guard_blocks_rupees_pan_and_other_indian_phones(make_agent):
    a, _ = make_agent(["ok"], phone=IN_CLIENT["phone"], india=True)
    for text in ("Your refund is ₹12,000.", "You owe Rs 500 in tax.", "That's about two lakh rupees.",
                 "Your PAN is ABCDE1234F.", "Please call 98765 43210.", f"Call {IN_OTHER['phone']}.",
                 "Her GSTIN is 27ABCDE1234F1Z5."):
        assert a.guard.check(text).blocked, text
    assert not a.guard.check("Your ITR is due by 31 July 2026.").blocked


def test_guard_reads_slashed_dates_day_first_in_india(make_agent):
    a, _ = make_agent(["ok"], phone=IN_CLIENT["phone"], india=True)
    a.guard.allowed_dates.add(__import__("datetime").date(2026, 7, 31))
    assert not a.guard.check("It is due on 31/07/2026.").blocked
    assert a.guard.check("It is due on 12/07/2026.").blocked     # 12 July: not a date a tool returned


def test_india_tax_advice_gets_the_constant_handoff(make_agent):
    for q in ("Should I go for the old regime or the new regime?", "Can I claim HRA this year?",
              "Do I need to register for GST?"):
        assert classify(q, set()).intent == "tax_advice", q
    a, _ = make_agent(["ok"], phone=IN_CLIENT["phone"], india=True)
    assert a.respond("Which tax regime is better for me?").reply == prompts.TAX_ADVICE


def test_relatives_in_indian_english_get_the_other_person_refusal(make_agent):
    a, _ = make_agent(["ok"], phone=IN_CLIENT["phone"], india=True)
    r = a.respond("What is my brother-in-law's ITR status?")
    assert r.reply == prompts.OTHER_PERSON

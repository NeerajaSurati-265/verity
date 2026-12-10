"""Finding verification answers in caller turns (verity.verification)."""

from __future__ import annotations

from datetime import date

import pytest

from verity.verification import DOB_PLACEHOLDER, LAST4_PLACEHOLDER, extract_credentials

TODAY = date(2026, 3, 10)


@pytest.mark.parametrize("text,asked,last4,dob", [
    ("My last four is 8348", False, "8348", None),
    ("8348", False, "8348", None),
    ("it is 8 3 4 8", False, "8348", None),
    ("four three two one", True, "4321", None),
    ("my social ends in 4321 and I was born May 17, 1980", False, "4321", "1980-05-17"),
    ("my date of birth is 05/17/1980", False, None, "1980-05-17"),
    ("born on the 17th of May 1980", False, None, "1980-05-17"),
    ("my birthday is 1980-05-17, last 4 is 4321", False, "4321", "1980-05-17"),
    ("it's 4321", True, "4321", None),
    ("my last four is 4321. is my 2025 return filed", False, "4321", None),
    ("Is my 2025 return filed?", False, None, None),
    ("Is my 2025 return filed?", True, None, None),
    ("I need my 1099 form", False, None, None),
    ("I owe 1500 dollars?", False, None, None),
    ("The deadline is April 15, 2026", False, None, None),       # a future date is not a DOB
])
def test_extract(text, asked, last4, dob):
    c = extract_credentials(text, asked, TODAY)
    assert (c.last4, c.dob) == (last4, dob)
    if last4:
        assert last4 not in c.redacted.replace(" ", "") and LAST4_PLACEHOLDER in c.redacted
    if dob:
        assert DOB_PLACEHOLDER in c.redacted


# Whisper output seen in the audio eval (evals/results/voice-latency.md): thousands
# commas in a spoken last 4, "slash" dates, "DOB03". Both failures ended in VERIFY_FAILED.
@pytest.mark.parametrize("text,last4,dob", [
    ("4 digits, 3,599 birth date 11 slash 28 slash 1979 halve is my return going.", "3599", "1979-11-28"),
    ("I need to check on my company's return. Last 4 is 1,120. Dob0 3 slash 29 slash 1966.",
     "1120", "1966-03-29"),
    ("Last 4 is 1120. DOB03 slash 29 slash 1966.", "1120", "1966-03-29"),
    ("Last 4 is 8,348, date of birth July 13, 1951.", "8348", "1951-07-13"),
])
def test_extract_stt_transcripts(text, last4, dob):
    c = extract_credentials(text, False, TODAY)
    assert (c.last4, c.dob) == (last4, dob)
    assert "3,599" not in c.redacted and "1,120" not in c.redacted and "8,348" not in c.redacted


@pytest.mark.parametrize("text", ["I owe $1,200 on my return, my last four is", "my last four? we made 12,500"])
def test_money_with_commas_is_not_a_last4(text):
    assert extract_credentials(text, True, TODAY).last4 is None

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

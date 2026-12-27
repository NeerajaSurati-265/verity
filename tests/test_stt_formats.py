"""Digits, dates and references as speech-to-text writes them (Whisper and Deepgram)."""

from datetime import date

import pytest

from verity.domains.base import extract_factors
from verity.verification import extract_credentials, normalise_stt

TODAY = date(2026, 7, 10)


@pytest.mark.parametrize("said", [
    "My last four digits are 5 6 7 8.", "It's 5678.", "5. 6. 7. 8.", "last four digits, 5. 6. 7. 8.", "5,678",
    "five six seven eight", "five, six, seven, eight.", "fifty six seventy eight", "The last four are fifty-six seventy-eight.",
    "PAN digits 5678 and date of birth 03/08/1988."])
def test_last_four(said):
    assert extract_credentials(said, asked_for_last4=True, today=TODAY, day_first=True).last4 == "5678"


@pytest.mark.parametrize("said,want", [("double five seven eight", "5578"), ("triple five one", "5551"),
                                       ("one double two three", "1223"), ("double 5 7 8", "5578"),
                                       ("last four four five six seven", "4567"),
                                       ("my last four is four five six seven", "4567")])
def test_repeated_digits(said, want):
    assert extract_credentials(said, asked_for_last4=True, today=TODAY, day_first=True).last4 == want


@pytest.mark.parametrize("said", [
    "03/08/1988", "03 08 1988", "3 8 1988.", "3rd August 1988", "3 August, 1988.", "August 3rd 1988", "1988-08-03",
    "third August nineteen eighty eight", "third of August, nineteen eighty-eight", "August third nineteen eighty eight",
    "three August 1988", "My date of birth is 3rd August 19 88.", "August 3rd 19 88", "3 8 19 88",
    "Three eight nineteen eighty eight"])
def test_date_of_birth_is_never_a_wrong_last_four(said):
    c = extract_credentials(said, asked_for_last4=True, today=TODAY, day_first=True)
    assert (c.dob, c.last4) == ("1988-08-03", None)
    assert "1988" not in c.redacted and "eighty" not in c.redacted


@pytest.mark.parametrize("said,want", [("twenty fifth December two thousand and one", "2001-12-25"),
                                       ("thirty first January two thousand", "2000-01-31"),
                                       ("2 March nineteen oh five", "1905-03-02"),
                                       ("It is the 25th of December 2001.", "2001-12-25")])
def test_more_dates_in_words(said, want):
    assert extract_credentials(said, today=TODAY, day_first=True).dob == want


@pytest.mark.parametrize("said", [
    "A battery is ₹4,500.", "forty two thousand rupees", "a double one please", "Two large pizzas and one coke",
    "my 2025 return", "I want twenty five garlic breads", "a table on 15 March", "He is fifty six, she is seventy eight"])
def test_ordinary_numbers_are_left_alone(said):
    assert normalise_stt(said) == said
    assert extract_credentials(said, today=TODAY, day_first=True).last4 is None


@pytest.mark.parametrize("said,key", [("My order is N P 1 0 2 3 and the phone ends in 4 5 6 7.", "order_no"),
                                      ("Order NP-1023, phone ends with 4567", "order_no"),
                                      ("Order n p one zero two three. Phone ends in four five six seven.", "order_no")])
def test_order_number_and_phone(said, key):
    f = extract_factors(said, [key, "phone_last4"], TODAY)
    assert f.found.get(key) == "NP-1023" and f.found.get("phone_last4") == "4567"

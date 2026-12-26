"""The words Kiran's rules read: days, times, hardship, opt-outs, polite replies (no database, no model)."""

from __future__ import annotations

from datetime import datetime

import pytest

from verity import tone
from verity.actions import confirmation
from verity.domains.lending import parse_day, parse_when
from verity.seed_domains import TZ

NOW = datetime(2026, 7, 10, 14, 0, tzinfo=TZ)


@pytest.mark.parametrize("said, want", [("the 5th", "2026-08-05"), ("on the 15th", "2026-07-15"), ("day after tomorrow", "2026-07-12"), ("Friday", "2026-07-17"), ("परसों", "2026-07-12"),
                                        ("August 3", "2026-08-03"), ("2026-07-31", "2026-07-31"), ("whenever", None), ("31 February", None)])
def test_parse_day(said, want):
    got = parse_day(said, NOW.date())
    assert (got.isoformat() if got else None) == want


@pytest.mark.parametrize("said, want", [("at 5", "10T17:00"), ("at 11 am", "11T11:00"), ("tomorrow morning", "11T10:00"), ("9 at night", "10T21:00"), ("half an hour", None), ("in 30 minutes", "10T14:30"),
                                        ("kal shaam 6 baje", "11T18:00"), ("आज शाम 6 बजे", "10T18:00"), ("16:30", "10T16:30"), ("I'm 45", None)])
def test_parse_when(said, want):
    got = parse_when(said, NOW)
    assert (got.strftime("%dT%H:%M") if got else None) == want


@pytest.mark.parametrize("said, want", [("I can't pay today but I'll pay on Friday", None), ("I can't afford it", "hardship"), ("I am in the hospital", "hardship"), ("yes speaking", None), ("I already paid", "dispute"),
                                        ("the amount is wrong", "dispute"), ("no money right now", "hardship"), ("I'll pay tomorrow", None), ("मेरे पास पैसे नहीं हैं", "hardship")])
def test_what_is_heard(said, want):
    assert tone.heard(said) == want


@pytest.mark.parametrize("said, want", [("don't call me now, call at six", False), ("stop calling", True), ("please call me later", False), ("I don't want to stop", False), ("never call me again", True)])
def test_opt_out_words(said, want):
    assert tone.opt_out(said) is want


def test_ordinary_polite_replies_are_not_tone_problems():
    for s in ("Would you like to pay now, or tell me a day that works for you?", "A colleague will call you back today.", "I've sent the link.", "Is your number still the same?",
              "धन्यवाद। आप अभी भुगतान करना चाहेंगे?", "I can call at a better time."):
        assert tone.problems(s) == [], s


def test_yes_fine_is_a_yes():
    assert confirmation("Yes, fine.") == "yes" and confirmation("fine, but later") != "yes"

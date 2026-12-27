"""Dates written in words -> digits, so the output guards' date rules see them.

A model may say "November twenty-eighth, nineteen seventy-nine" instead of "November 28, 1979".
The guard checks the normalised copy for dates (the spoken reply is never changed).
"""

from __future__ import annotations

import re

_UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
_TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
          "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
        "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14,
        "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18, "nineteenth": 19,
        "twentieth": 20, "thirtieth": 30}

_U = "|".join(_UNITS)
_T = "|".join(_TEENS)
_TN = "|".join(_TENS)
_O = "|".join(sorted(_ORD, key=len, reverse=True))
_SEP = r"[\s\-]+"

# 1..99 as words (cardinal), or 1..31 as an ordinal
_CARD = rf"(?:(?:{_TN})(?:{_SEP}(?:{_U}))?|{_T}|{_U})"
_ORDW = rf"(?:(?:twenty|thirty){_SEP}(?:{_O})|{_O})"
_YEAR = re.compile(rf"\b(nineteen|twenty)(?:{_SEP}(oh|hundred))?{_SEP}({_CARD})\b|\btwo{_SEP}thousand(?:{_SEP}and)?(?:{_SEP}({_CARD}))?\b",
                   re.I)
_MON = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
_DAY_AFTER = re.compile(rf"\b({_MON}){_SEP}(?:the{_SEP})?({_ORDW}|{_CARD})\b", re.I)
_DAY_BEFORE = re.compile(rf"\b(?:the{_SEP})?({_ORDW}|{_CARD})((?:{_SEP}of)?{_SEP}){_MON}\b", re.I)


def _card(s: str) -> int:
    n = 0
    for w in re.split(_SEP, s.lower()):
        n += _UNITS.get(w) or _TEENS.get(w) or _TENS.get(w) or 0
    return n


def _ordinal(s: str) -> int:
    ws = re.split(_SEP, s.lower())
    n = 0
    for w in ws:
        n += _ORD.get(w) or _TENS.get(w) or _UNITS.get(w) or _TEENS.get(w) or 0
    return n


def _year(m: re.Match) -> str:
    if m.group(1):
        century = 19 if m.group(1).lower() == "nineteen" else 20
        rest = _card(m.group(3))
        if m.group(2) and m.group(2).lower() == "hundred":
            return str(century * 100 + rest)
        return str(century * 100 + rest)
    return str(2000 + (_card(m.group(4)) if m.group(4) else 0))


def _num(word: str) -> int:
    return _ordinal(word) if re.search(rf"\b(?:{_O})\b", word, re.I) else _card(word)


def _day_after(m: re.Match) -> str:
    n = _num(m.group(2))
    return f"{m.group(1)} {n}" if 1 <= n <= 31 else m.group(0)


def _day_before(m: re.Match) -> str:
    n = _num(m.group(1))
    month = m.group(0)[m.end(2) - m.start(0):]
    return f"{n} {month}" if 1 <= n <= 31 else m.group(0)


def normalise_dates(text: str) -> str:
    out = _YEAR.sub(_year, text or "")
    out = _DAY_AFTER.sub(_day_after, out)
    return _DAY_BEFORE.sub(_day_before, out)


# ---------------------------------------------------------------- amounts
_SCALES = {"thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000,
           "million": 1_000_000, "crore": 10_000_000, "crores": 10_000_000}
_NUMTOK = "|".join([*_UNITS, *_TEENS, *_TENS, "hundred", *sorted(_SCALES, key=len, reverse=True)])
_AMOUNT = re.compile(rf"\b(?:(\d[\d,]*(?:\.\d+)?){_SEP})?((?:{_NUMTOK})(?:{_SEP}(?:and{_SEP})?(?:{_NUMTOK}))*)\b"
                     rf"(\s+rupees?\b|{_SEP}(?:per\s*cent|percent)\b)?", re.I)
_VAGUE = re.compile(rf"\b(?:few|several|half|quarter|some|dozen)(?:{_SEP}a)?{_SEP}(?:hundred|thousand|lakhs?|lacs?|crores?|million)\b", re.I)


def words_to_int(phrase: str, lead: float | None = None) -> int | None:
    """"forty-two thousand four hundred and eighty" -> 42480. None when it is not one well-formed number."""
    total, cur, last = 0, float(lead or 0), ("lead" if lead is not None else None)
    prev_scale = None
    for w in re.split(_SEP, phrase.lower()):
        if w == "and":
            continue
        if w in _UNITS or w in _TEENS:
            if last in ("unit", "lead") or (last == "ten" and w in _TEENS):
                return None
            cur, last = cur + (_UNITS.get(w) or _TEENS[w]), "unit"
        elif w in _TENS:
            if last in ("unit", "ten", "lead"):
                return None
            cur, last = cur + _TENS[w], "ten"
        elif w == "hundred":
            if last == "hundred" or cur >= 100:
                return None
            cur, last = (cur or 1) * 100, "hundred"
        else:
            sc = _SCALES[w]
            if last == "scale" or (prev_scale is not None and sc >= prev_scale):
                return None
            total, cur, last, prev_scale = total + (cur or 1) * sc, 0.0, "scale", sc
    return int(round(total + cur))


def spoken_amounts(text: str) -> list[int | None]:
    """Values of numbers written in words that could be an amount: followed by "rupees", or using hundred /
    thousand / lakh / crore. None stands for one that cannot be read (the guard then blocks)."""
    out: list[int | None] = [None for _ in _VAGUE.finditer(text or "")]
    for m in _AMOUNT.finditer(text or ""):
        tail = (m.group(3) or "").strip(" -").lower()
        if tail.startswith("per"):
            continue
        big = re.search(r"hundred|thousand|la(?:kh|c)|crore|million", m.group(2), re.I)
        if tail or big:
            lead = float(m.group(1).replace(",", "")) if m.group(1) else None
            v = words_to_int(m.group(2), lead)
            if tail or v is None or not 1900 <= v <= 2100:       # "two thousand twenty-six" alone is a year
                out.append(v)
    return out

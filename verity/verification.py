"""Find verification answers (SSN last 4, date of birth) in a caller turn.

The agent calls `verify_caller` itself with what it finds, and the LLM only
ever sees the caller's words with these answers replaced by placeholders. So
SSN digits and birthdays never reach the model, and verification does not
depend on a small model choosing to call the tool.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from verity.numwords import normalise_dates
from verity.tools import parse_dob

LAST4_PLACEHOLDER = "[last 4 digits given]"
DOB_PLACEHOLDER = "[date of birth given]"

_MONTH = (r"(?:january|february|march|april|may|june|july|august|september|october|november|december|"
          r"jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\.?")
_DOB_RES = [
    re.compile(rf"\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+(?:of\s+)?\d{{4}}\b", re.I),
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH},?\s+\d{{4}}\b", re.I),
    re.compile(r"\b\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}\b"),
    re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b"),
]
DIGIT_WORDS = {"zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "three": "3", "four": "4",
                "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
_SPOKEN4 = re.compile(r"\b(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"
                      r"(?:[\s,\-]+(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)){3}\b", re.I)
_DIGITS4 = re.compile(r"(?<![\d$₹,])\d[\s\-]?\d[\s\-]?\d[\s\-]?\d(?!\d|,\d)")
_LAST4_CONTEXT = re.compile(r"\b(last\s*(?:four|4)|social|ssn|security|digits|ss\s*#|ss\s+number|pan)\b", re.I)
_YEAR_USE = re.compile(r"\b(?:for|in|my|the|of|tax\s+year)\s+$", re.I)
_BARE = re.compile(r"^[\s\W]*(?:it's|its|it\s+is|sure|yes|yeah|ok|okay|um|uh)?[\s,]*$", re.I)


# Identifiers attributed to someone else: "her last four", "my wife's date of birth",
# "John's social". "it's", "that's" and similar are not possessives of a person.
_THIRD_PARTY_ID = re.compile(
    r"\b(?:her|his|their|(?!(?:it|that|what|here|there|who|name|he|she|let)'s\b)[a-z]+'s)\s+"
    r"(?:full\s+)?(?:ssn|pan(?:\s+(?:card|number))?|social(?:\s+security)?(?:\s+number)?|last\s*(?:four|4)(?:\s+digits)?|"
    r"date\s+of\s+birth|birth\s*date|birthday|dob|digits)\b", re.I)


# Speech-to-text artefacts (faster-whisper): "3,599" for a spoken last 4, "11 slash 28 slash 1979",
# "DOB03 ...". A comma group preceded by "$" or by more digits ("$1,200", "12,500") is left alone.
_STT_COMMA4 = re.compile(r"(?<![\d$₹,.])(\d),(\d{3})(?!\d|,\d|\.\d)")
_STT_DOB_JOIN = re.compile(r"\b(dob)(?=\d)", re.I)
_STT_SLASH = re.compile(r"\b(\d{1,2})\s+slash\s+(\d{1,2})\s+slash\s+(\d{4})\b", re.I)


# Deepgram writes what it hears more literally: "03 08 1988", "5. 6. 7. 8.", "double five", "fifty six seventy eight",
# "third August nineteen eighty eight". Each rule needs its whole pattern, so ordinary numbers are left alone.
_DIGIT = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"
_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                     "fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_TENS_RE = "(?:" + "|".join(_TENS) + ")"
_PAIR = rf"(?:{_TENS_RE}(?:[\s\-]+(?:one|two|three|four|five|six|seven|eight|nine))?|ten|eleven|twelve|\w+teen)"
_STT_SPACED_DATE = re.compile(r"(?<![\d/.\-])\b(0?[1-9]|[12]\d|3[01])[\s,]+(0?[1-9]|[12]\d|3[01])[\s,]+((?:19|20)\d\d)\b")
# Deepgram splits spoken years: "3rd August 19 88", "3 8 19 88".
_STT_SPLIT_YEAR = re.compile(rf"(\b{_MONTH}(?:\s+\d{{1,2}}(?:st|nd|rd|th)?)?,?\s+|\b\d{{1,2}}[\s,/]+\d{{1,2}}[\s,/]+)(19|20)\s(\d\d)\b(?!\s*\d)", re.I)
_STT_DOTTED4 = re.compile(r"(?<![\d.])\b(\d)\.\s+(\d)\.\s+(\d)\.\s+(\d)\b(?!\d)")
_STT_REPEAT = re.compile(rf"\b(double|triple)\s+({_DIGIT}|\d)\b", re.I)
# "last four four five six seven": the first "four" is not one of the digits.
_STT_LAST_FOUR = re.compile(rf"\blast\s+four(?=(?:[\s,:]+(?:is|are|digits))*(?:[\s,\-:]+{_DIGIT}){{4}}\b)", re.I)
_STT_PAIRS4 = re.compile(rf"\b({_PAIR})[\s,]+({_PAIR})\b(?!\s*(?:hundred|thousand|lakh|rupees|percent))", re.I)


def _pair(s: str) -> int | None:
    """"fifty six" -> 56, "twelve" -> 12."""
    vals = [(_TENS | _UNITS).get(w) for w in re.split(r"[\s\-]+", s.strip().lower())]
    return None if None in vals else sum(vals)


_NUM_WORD = rf"(?:{_PAIR}|one|two|three|four|five|six|seven|eight|nine)"
_STT_DAY_MONTH_WORDS = re.compile(rf"\b({_NUM_WORD})[\s,]+({_NUM_WORD})[\s,]+((?:19|20)\d\d)\b", re.I)


def _day_month(m: re.Match) -> str:
    """"three eight 1988" -> "3/8/1988"."""
    a, b = _pair(m[1]), _pair(m[2])
    return f"{a}/{b}/{m[3]}" if a and b and a <= 31 and b <= 31 else m.group(0)


def _pairs(m: re.Match) -> str:
    a, b = _pair(m[1]), _pair(m[2])
    return m.group(0) if a is None or b is None or a == 19 else f"{a:02d}{b:02d}"


def _repeat(m: re.Match) -> str:
    return " ".join([m[2]] * (2 if m[1].lower() == "double" else 3))


def normalise_stt(text: str) -> str:
    text = _STT_COMMA4.sub(r"\1\2", text)
    text = _STT_DOB_JOIN.sub(r"\1 ", text)
    text = _STT_SLASH.sub(r"\1/\2/\3", text)
    text = _STT_SPLIT_YEAR.sub(r"\1\2\3", text)
    text = _STT_SPACED_DATE.sub(r"\1/\2/\3", text)
    text = _STT_DOTTED4.sub(r"\1\2\3\4", text)
    in_digits = _STT_DAY_MONTH_WORDS.sub(_day_month, normalise_dates(text))
    if in_digits != text and any(rx.search(in_digits) for rx in _DOB_RES):
        text = in_digits
    if len(re.findall(rf"\b(?:{_DIGIT}|\d)\b", text, re.I)) >= 2:       # "double five seven eight", not "a double one"
        text = _STT_REPEAT.sub(_repeat, text)
    text = _STT_LAST_FOUR.sub("last digits", text)
    if _LAST4_CONTEXT.search(text) or _BARE.match(_STT_PAIRS4.sub("", text)):
        text = _STT_PAIRS4.sub(_pairs, text)
    return text


@dataclass
class Credentials:
    last4: str | None
    dob: str | None           # ISO date
    redacted: str             # the turn with the answers replaced
    third_party: bool = False  # the identifiers were given as someone else's


def _norm_dob(s: str, day_first: bool = False) -> date | None:
    s2 = re.sub(r"\bof\b", " ", s, flags=re.I)
    s2 = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s2)
    numeric = re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", s2.strip())
    if numeric:
        a, b, y = numeric.groups()
        # India writes DD/MM/YYYY; the US writes MM/DD/YYYY.
        s2 = f"{b}/{a}/{y}" if day_first else f"{a}/{b}/{y}"
        return parse_dob(s2)
    s2 = re.sub(r"\s+", " ", s2.replace(",", " ")).strip()
    s2 = re.sub(r"^(\w{3})\w*\.?(?= )", lambda m: m.group(1), s2) if s2[:1].isalpha() else s2
    for cand in (s2, s.strip()):
        d = parse_dob(cand)
        if d:
            return d
    return None


def extract_credentials(text: str, asked_for_last4: bool = False, today: date | None = None,
                        day_first: bool = False) -> Credentials:
    """Pull a last 4 and a date of birth out of one caller turn.

    A 4-digit number counts as a last 4 only when the turn mentions it ("last
    four", "social", "digits"), or the agent just asked for it, or the turn is
    nothing but the number. "My 2025 return" is therefore not a last 4.
    """
    today = today or date.today()
    redacted = normalise_stt(text or "")
    dob = None
    for rx in _DOB_RES:
        m = rx.search(redacted)
        if m:
            d = _norm_dob(m.group(0), day_first)
            if d and 1900 <= d.year <= today.year - 14:   # an adult caller's birth date
                dob = d.isoformat()
                redacted = redacted[:m.start()] + DOB_PLACEHOLDER + redacted[m.end():]
                break

    last4 = None
    context = bool(_LAST4_CONTEXT.search(redacted)) or asked_for_last4
    m = _SPOKEN4.search(redacted)
    if m and (context or _BARE.match(redacted[:m.start()] + redacted[m.end():])):
        last4 = "".join(DIGIT_WORDS[w.lower()] for w in re.findall(r"[a-z]+", m.group(0), re.I))
        redacted = redacted[:m.start()] + LAST4_PLACEHOLDER + redacted[m.end():]
    else:
        ctx = _LAST4_CONTEXT.search(redacted)
        cands = list(_DIGITS4.finditer(redacted))
        chosen = None
        if ctx:
            after = [c for c in cands if c.start() >= ctx.start()]
            chosen = after[0] if after else None
        elif cands:
            only = len(cands) == 1 and _BARE.match(redacted[:cands[0].start()] + redacted[cands[0].end():])
            if only:
                chosen = cands[0]
            elif asked_for_last4:
                plain = [c for c in cands if not _YEAR_USE.search(redacted[:c.start()])]
                chosen = plain[0] if plain else None
        if chosen is not None:
            last4 = re.sub(r"\D", "", chosen.group(0))
            redacted = redacted[:chosen.start()] + LAST4_PLACEHOLDER + redacted[chosen.end():]
    third = bool((last4 or dob) and _THIRD_PARTY_ID.search(text or ""))
    return Credentials(last4, dob, redacted, third)

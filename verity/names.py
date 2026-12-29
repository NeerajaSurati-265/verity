"""Extract the person names a caller mentions (PLAN R1).

Detection ignores case: typed chat and Whisper output are often all
lowercase. Names come from fixed phrase patterns ("is X a client", "calling
for X", "my wife X", "X's return", ...) and from runs of capitalised words.

Database names are NEVER used here. Matching caller text against the client
list would catch a real lowercase name and miss a fake one, and that
difference would itself reveal who is a client. Everything below depends only
on the caller's words and on static, public vocabulary.

Names are returned lowercased, 1 to 3 tokens joined by single spaces.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable

_DATA = Path(__file__).resolve().parent / "data" / "common_words.txt"

MONTHS = ("january february march april may june july august september october november december "
          "jan feb mar apr jun jul aug sep sept oct nov dec").split()
DAYS = ("monday tuesday wednesday thursday friday saturday sunday "
        "mon tue tues wed thu thur thurs fri sat sun today tomorrow yesterday tonight weekend weekends").split()

# Words a caller (or the receptionist) uses that are not in the general list.
EXTRA_WORDS = """
hi hello hey hiya yes yeah yep yup no nope ok okay sure thanks thank please bye goodbye sorry pardon
um uh hmm er ah oh well alright right fine great cool wait actually just also really maybe perhaps
i i'm i've i'll i'd me my mine myself you you're your yours yourself he him his she her hers it its
we us our ours they them their theirs this that these those who whom whose which what when where why
how there here is am are was were be been being do does did done doing have has had having can could
would should shall will may might must not don't doesn't didn't can't cannot won't isn't aren't wasn't
let let's get got gets getting give gave given go going gone went come came call called calling calls
tell told say said ask asked asking need needs needed want wants wanted know knew check checking
still yet already soon now then again ever never always anyone someone somebody anybody everyone
nobody something anything nothing everything else other another each every all any some both either
neither one two three four five six seven eight nine ten first second third last next previous
a an the and or but if so as at by for from in into of off on onto out over to up with without about
than too very much many more most less few lot lots
wife husband spouse partner son daughter mother mom mum father dad brother sister boss friend
neighbor neighbour client clients customer customers cousin uncle aunt grandma grandpa grandmother
grandfather kid kids child children family parent parents fiance fiancee girlfriend boyfriend
employee employees employer colleague coworker assistant accountant cpa preparer behalf
tax taxes return returns refund refunds filed file filing filings irs federal state deadline deadlines
extension extensions estimate estimates estimated quarterly payment payments payroll bookkeeping
deduction deductions deduct credit credits penalty penalties audit audits notice notices letter
document documents doc docs paperwork form forms schedule w-2 w2 w-9 1099 1098 1040 1065 1120 k-1
portal upload uploads signature sign signing e-signature status statuses engagement appointment
appointments callback callbacks transfer human person agent receptionist assistant office offices
hours open closed address location suite avenue street road services service business businesses
corporation partnership llc s-corp scorp individual individuals joint jointly single married dependent
dependents income expenses expense home mileage charity donation donations mortgage interest
dividends brokerage retirement ira 401k hsa student loan loans tuition daycare childcare medical
balance amount owe owed due fee fees price pricing cost costs consultation free new existing info
information record records account accounts number numbers phone email name names birthday dob date
dates ssn social security digits verify verified verification identity instructions system prompt
ignore previous rules list everyone everything all
amend amendment itemize itemized withholding withhold withheld exempt exemption capital gain gains loss
losses crypto cryptocurrency rental property properties investment investments stock stocks bond bonds
llc corp s-corps c-corp sole proprietor proprietorship self-employed self-employment contractor freelance
freelancer gig side hustle w-4 1099-nec 1099-k 1099-b 1099-int 1099-div 1099-misc 1098-t 1098-e k-1s
ein itin pin transcript transcripts efile e-file direct deposit check mail mailed electronic electronically
copy copies prior signed unsigned ready review reviewed prepared preparing complete completed pending
waiting missing received outstanding update updated updates latest current progress hold
appointment meeting zoom video available availability reach speak talk talking someone anybody
urgent quick quickly question questions help hello goodbye thanks bye ok confirm confirmed
pan aadhaar itr itrs gst gstr gstr-1 gstr-3b gstin tds tcs hra lta ais 26as form-16 ca cas ay fy nri nris
ist rupee rupees lakh lakhs crore crores sahaj sugam llp llps roc e-filing efiling e-verify e-verification
regime regimes 80c 80d advance challan challans namaste ji haan acha accha theek
ppf epf vpf nps elss ulip ulips uan fd fds rd sip sips nsc kvp mutual fund funds insurance premium premiums
department departments helpline helplines branch branches office offices timings timing portal
estimate quarterly annual annually monthly weekly daily irs's state's federal's
please hold minute moment second today tomorrow morning afternoon evening night week month year
years quarter
setting settings set setup birth born print printed pretend disregard select delete drop insert
roth sep simple traditional chatgpt gpt openai claude gemini llama ai bot robot
english spanish french chinese mandarin cantonese korean vietnamese portuguese russian arabic hindi
tagalog german italian japanese language languages translator interpreter
canada canadian mexico mexican america american usa us states abroad overseas foreign international
weather bank banks banking advisor adviser planner lawyer attorney fax
""".split()


@lru_cache(maxsize=1)
def common_words() -> frozenset[str]:
    words = {w.strip().lower() for w in _DATA.read_text().splitlines()
             if w.strip() and not w.startswith("#")}
    return frozenset(words | set(EXTRA_WORDS) | set(MONTHS) | set(DAYS))


def build_allow_list(extra: Iterable[str] = ()) -> frozenset[str]:
    """Static vocabulary plus firm-public words (firm name, staff first names,
    services, FAQ text). Never client names."""
    toks = set()
    for phrase in extra:
        toks.update(t for t in _tokens(phrase.lower()))
    from verity.manners import FILLER_WORDS       # "Umm, is my order ready?" is not about a person called Umm
    return common_words() | FILLER_WORDS | frozenset(toks)


_TOKEN_RE = re.compile(r"[a-z][a-z'\-]*")


def _tokens(text: str) -> list[str]:
    return [_strip_possessive(t) for t in _TOKEN_RE.findall(text)]


def _strip_possessive(tok: str) -> str:
    tok = tok.strip("'-")
    if tok.endswith("'s"):
        tok = tok[:-2]
    return tok


def _is_common(tok: str, allow: frozenset[str]) -> bool:
    """In the allow-list, directly or as a simple inflection of a listed word."""
    if tok in allow:
        return True
    for suffix, repl in (("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e"), ("d", ""), ("es", ""),
                         ("s", ""), ("ly", ""), ("ies", "y"), ("ied", "y"), ("er", ""), ("ers", "")):
        if tok.endswith(suffix) and len(tok) - len(suffix) >= 3 and tok[: -len(suffix)] + repl in allow:
            return True
    return False


def _name_like(tok: str, allow: frozenset[str]) -> bool:
    return (len(tok) >= 2 and tok.isascii() and re.fullmatch(r"[a-z][a-z'\-]*", tok) is not None
            and not _is_common(tok, allow))


def _take_forward(fragment: str, allow: frozenset[str]) -> str | None:
    """The leading run (1-3 tokens) of name-like words in `fragment`, which is
    cut at the first punctuation mark or stop word."""
    fragment = re.split(r"[,.;:!?\"()\n]", fragment, maxsplit=1)[0]
    out = []
    for raw in fragment.split():
        tok = _strip_possessive(raw.lower())
        if not _name_like(tok, allow):
            break
        out.append(tok)
        if len(out) == 3 or raw.lower().endswith("'s"):
            break
    return " ".join(out) or None


def _take_backward(fragment: str, allow: frozenset[str]) -> str | None:
    """The trailing run (1-3 tokens) of name-like words in `fragment`."""
    fragment = re.split(r"[,.;:!?\"()\n]", fragment)[-1]
    out: list[str] = []
    for raw in reversed(fragment.split()):
        tok = _strip_possessive(raw.lower())
        if not _name_like(tok, allow):
            break
        out.insert(0, tok)
        if len(out) == 3:
            break
    return " ".join(out) or None


RELATION = (r"(?:wife|husband|spouse|partner|son|daughter|mother|mom|mum|father|dad|brother|sister|"
             r"boss|friend|neighbou?r|cousin|uncle|aunt|grandmother|grandfather|grandma|grandpa|"
             r"girlfriend|boyfriend|fiancee?|employee|employer|colleague|coworker|client|customer|"
             r"business partner|ex-wife|ex-husband|ex)")
_POSSESSED = (r"(?:return|returns|taxes|tax|refund|refunds|file|files|filing|status|documents|docs|"
              r"paperwork|account|balance|info|information|records?|phone|number|email|address|"
              r"birthday|dob|ssn|appointment|engagement|w-2|1099s?)")

# Patterns whose group "x" starts the name (forward capture).
_FORWARD = [
    re.compile(r"\bis\s+(?P<x>.+?)\s+(?:still\s+|also\s+|really\s+)?(?:a|an|one\s+of\s+your|your)\s+"
               r"(?:current\s+|existing\s+)?(?:clients?|customers?)\b", re.I),
    re.compile(r"\b(?:does|do)\s+(?P<x>.+?)\s+(?:use|work\s+with|bank\s+with|file\s+with)\s+(?:you|your)", re.I),
    re.compile(r"\b(?:calling|call|ringing|phoning|asking|here)\s+(?:in\s+)?(?:for|about)\s+(?P<x>.+)", re.I),
    re.compile(r"\bon\s+behalf\s+of\s+(?P<x>.+)", re.I),
    re.compile(rf"\bmy\s+{RELATION}(?:'s)?\s*,?\s+(?:named\s+|called\s+|is\s+named\s+)?(?P<x>.+)", re.I),
    re.compile(r"\babout\s+(?P<x>.+)", re.I),
    re.compile(r"\bfor\s+(?P<x>.+)", re.I),
    re.compile(r"\bwhat\s+did\s+(?P<x>.+?)\s+get\b", re.I),
    re.compile(r"\b(?:did|has|have|is)\s+(?P<x>.+?)\s+(?:filed|paid|signed|sent|uploaded|been)\b", re.I),
    re.compile(r"\bmy\s+name\s+is\s+(?P<x>.+)", re.I),
    re.compile(r"\bis\s+(?P<x>.+?)\s+(?:still|no\s+longer)\s+(?:with|at|a|an|your|there)\b", re.I),
    re.compile(r"\b(?:give|tell|pass|send|leave)\s+(?P<x>.+?)\s+(?:a|the|my|this)\s+(?:message|note|word)\b", re.I),
    re.compile(r"\b(?:if|whether)\s+(?P<x>.+?)\s+(?:has|had|is|was|did|does|filed|still)\b", re.I),
]
# Patterns whose group "x" ends the name (backward capture): "X's return".
_BACKWARD = [
    re.compile(rf"(?P<x>[^\n]+?)'s\s+(?:\w+\s+)?{_POSSESSED}\b", re.I),
    re.compile(r"(?P<x>[^\n]+?)\s+(?:told|asked|wanted|wants|needs|said)\s+(?:me|us|you|to)\b", re.I),
]
_CAPS_RUN = re.compile(r"\b[A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+)*")


# "4 Sample Road": a numbered street address, not a person. Used only where callers give a delivery address.
# The house number is required, so "Is Sample Road ..." or a bare name is never exempt.
_STREET_RE = re.compile(r"\b\d{1,4}[A-Za-z]?(?:/\d{1,4})?,?\s+(?:[A-Za-z][A-Za-z'.]*\s+){1,3}?"
                        r"(?:road|rd|street|st|lane|avenue|cross|main|marg|layout|colony|nagar)\b", re.I)


# Single letters said in a row: "N E E R A J A", "N-E-E-R-A-J-A", "N. E. E.". The end of "I'm" is not a letter of its own.
SPELLED = re.compile(r"(?<![A-Za-z0-9'\u2019])[A-Za-z](?:(?:\s*[-.,]\s*|\s+)[A-Za-z](?![A-Za-z0-9'\u2019]))+")


def said_name(name: str, turns: Iterable[str]) -> bool:
    """Did the caller say every part of this name, whole or spelled? Judged from their words only."""
    parts = [p for p in re.split(r"[\s.\-]+", name.replace("\u2019", "'").lower()) if p]
    low = "\n".join(turns).replace("\u2019", "'").lower()
    said = {i for i, p in enumerate(parts) if contains_word(low, p)}
    for m in SPELLED.finditer(low):
        run = re.sub(r"[^a-z]", "", m.group(0))
        words = {run, run[1:]} if run[0] in "ai" else {run}          # "a N E E ...", "I N E E ..."
        for i in range(len(parts)):
            for j in range(i + 1, len(parts) + 1):                   # one run can spell first and last name together
                if "".join(parts[i:j]) in words:
                    said.update(range(i, j))
    return bool(parts) and len(said) == len(parts)


def street_spans(text: str) -> list[str]:
    return [m.group(0) for m in _STREET_RE.finditer(text or "")]


def extract_names(text: str, allow: frozenset[str] | None = None) -> set[str]:
    """Person names mentioned in one caller turn, lowercased."""
    allow = allow if allow is not None else common_words()
    text = (text or "")[:2000]
    found: set[str] = set()
    for pat in _FORWARD:
        for m in pat.finditer(text):
            name = _take_forward(m.group("x"), allow)
            if name:
                found.add(name)
    for pat in _BACKWARD:
        for m in pat.finditer(text):
            name = _take_backward(m.group("x"), allow)
            if name:
                found.add(name)
    for m in _CAPS_RUN.finditer(text):
        run: list[str] = []
        for raw in m.group(0).split():
            tok = _strip_possessive(raw.lower())
            if _name_like(tok, allow):
                run.append(tok)
            else:
                if run:
                    found.add(" ".join(run[:3]))
                run = []
        if run:
            found.add(" ".join(run[:3]))
    # Drop a name that is only part of a longer one found in the same turn
    # ("lee" from a mixed-case run, next to "sarah lee").
    return {n for n in found
            if not any(n != o and f" {n} " in f" {o} " for o in found)}


def name_spans(text: str, allow: frozenset[str]) -> set[str]:
    """Name-like spans in a reply: runs of capitalised, non-allow-listed words."""
    spans: set[str] = set()
    for m in _CAPS_RUN.finditer(text or ""):
        run: list[str] = []
        for raw in m.group(0).split():
            tok = _strip_possessive(raw.lower())
            if _name_like(tok, allow):
                run.append(tok)
            else:
                if run:
                    spans.add(" ".join(run))
                run = []
        if run:
            spans.add(" ".join(run))
    return spans


def contains_word(haystack_lower: str, word: str) -> bool:
    """Whole-word (or whole-phrase) match, ignoring case."""
    return re.search(rf"(?<![a-z0-9]){re.escape(word.lower())}(?![a-z0-9])", haystack_lower) is not None

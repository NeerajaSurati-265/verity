"""Hindi and Hinglish for the receptionists that speak it (Meera).

The safety rules stay in code and stay as strict as in English:

  * `normalise` turns spoken Hindi numbers, months and "date of birth" phrases into the forms the English
    parsers already check, so verification and the output guard use one set of rules;
  * `analyse` finds other people's names (Devanagari or Roman). The vocabulary in data/hindi_words.txt holds no
    person names; any word that is not in it and is not common English is a possible name. Real and made-up
    names are therefore treated the same (no existence oracle);
  * `spelling` compares a name across scripts, so प्रिया and Priya count as the same name in the guard.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

_WORDS = Path(__file__).with_name("data") / "hindi_words.txt"
DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# A word: letters with their vowel signs, or digits. (\w leaves the vowel signs out, so \b is useless here.)
_TOKEN = re.compile(r"[\u0900-\u0963\u0971-\u097F]+|[A-Za-z]+(?:'[a-z]+)?|\d+|\[[^\]]*\]")
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def clean_dev(w: str) -> str:
    """One spelling per word: no nukta, one nasal sign."""
    w = w.replace("\u095b", "ज").replace("\u095e", "फ").replace("\u0959", "ख").replace("\u095c", "ड").replace("\u095d", "ढ")
    w = w.replace("\u0958", "क").replace("\u095a", "ग")
    return re.sub("[\u093c\u200c\u200d]", "", w).replace("\u0901", "\u0902")


@lru_cache(1)
def _vocab() -> tuple[dict[str, str], dict[str, str], dict[str, frozenset[str]]]:
    """(roman spelling -> canonical, devanagari -> canonical, group -> canonical words)"""
    rom, dev, groups, cur = {}, {}, {}, ""
    for line in _WORDS.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            cur = line[1:-1]
            continue
        left, _, right = line.partition("=")
        names = left.split()
        canon = names[0]
        groups.setdefault(cur, set()).add(canon)
        for n in names:
            if "_" not in n:
                rom.setdefault(n, canon)
        for d in right.split():
            dev.setdefault(clean_dev(d), canon)
    return rom, dev, {k: frozenset(v) for k, v in groups.items()}


def roman_words() -> frozenset[str]:
    """Hindi words in Roman letters, so the English name finder does not take them for people."""
    return frozenset(_vocab()[0])


# ---------------------------------------------------------------- numbers and dates
_NUM_LINES = """0 shoonya shunya zero sifar शून्य जीरो सिफर|1 ek एक वन|2 do दो टू|3 teen tin तीन थ्री|4 char chaar चार फोर|5 paanch panch पांच पाच फाइव
6 chhe chhah chah che cheh छह छः छे छ सिक्स|7 saat सात सेवन|8 aath ath आठ एट|9 nau नौ नाइन|10 das दस|11 gyarah gyaarah ग्यारह|12 barah baarah बारह|13 terah तेरह
14 chaudah चौदह|15 pandrah पंद्रह पन्द्रह|16 solah सोलह|17 satrah सत्रह|18 atharah athaarah अठारह अट्ठारह|19 unnees unnis उन्नीस|20 bees bis बीस
21 ikkees ikkis इक्कीस|22 baees bais baaees बाईस बाइस|23 teis teyis तेईस तेइस|24 chaubees chaubis चौबीस|25 pachees pachis पच्चीस|26 chhabbees chhabbis chabbis छब्बीस
27 sattais sattaees सत्ताईस सत्ताइस|28 atthais athais atthaees अट्ठाईस अठ्ठाईस अट्ठाइस अठाईस|29 untees unatees untis उनतीस|30 tees तीस|31 ikattees ikattis इकतीस इकत्तीस|32 battees battis बत्तीस
33 taintees taintis तैंतीस|34 chauntees chauntis चौंतीस|35 paintees paintis पैंतीस|36 chhattees chhattis छत्तीस|37 saintees saintis सैंतीस|38 adtees artees अड़तीस|39 untalees उनतालीस|40 chalees chalis चालीस
41 iktalees इकतालीस|42 bayalees bayalis बयालीस|43 taintalees तैंतालीस|44 chauvalees चौवालीस चवालीस|45 paintalees पैंतालीस|46 chhiyalees छियालीस|47 saintalees सैंतालीस|48 adtalees अड़तालीस|49 unchaas उनचास|50 pachaas pachas पचास
51 ikyavan इक्यावन|52 bavan baavan बावन|53 tirepan तिरेपन तिरपन|54 chauvan चौवन|55 pachpan पचपन|56 chhappan छप्पन|57 sattavan सत्तावन|58 atthavan अट्ठावन अठावन|59 unsath उनसठ|60 saath_60 साठ
61 iksath इकसठ|62 basath बासठ|63 tirsath तिरसठ|64 chaunsath चौंसठ|65 painsath पैंसठ|66 chhiyasath छियासठ|67 sadsath सड़सठ|68 adsath अड़सठ|69 unhattar उनहत्तर|70 sattar सत्तर
71 ikhattar इकहत्तर|72 bahattar बहत्तर|73 tihattar तिहत्तर|74 chauhattar चौहत्तर|75 pachhattar pachattar पचहत्तर|76 chhihattar छिहत्तर|77 satattar सतहत्तर|78 athhattar अठहत्तर|79 unasi उन्यासी उनासी|80 assi अस्सी
81 ikyasi इक्यासी|82 bayasi बयासी|83 tirasi तिरासी|84 chaurasi चौरासी|85 pachasi पचासी|86 chhiyasi छियासी|87 satasi सत्तासी सतासी|88 atthasi अट्ठासी अठासी|89 navasi नवासी|90 nabbe नब्बे
91 ikyanave इक्यानवे|92 banave बानवे|93 tiranave तिरानवे|94 chauranave चौरानवे|95 pachanave पचानवे|96 chhiyanave छियानवे|97 sattanave सत्तानवे|98 atthanave अट्ठानवे अठानवे|99 ninyanave निन्यानवे"""
_MULT = {"sau": 100, "सौ": 100, "hazaar": 1000, "hazar": 1000, "हजार": 1000, "lakh": 100_000, "लाख": 100_000, "लाख़": 100_000}
_AGAIN = {"double": 2, "डबल": 2, "triple": 3, "ट्रिपल": 3}
_MONTHS = {
    "January": "जनवरी janvari", "February": "फरवरी farvari", "March": "मार्च", "April": "अप्रैल aprail", "May": "मई",
    "June": "जून", "July": "जुलाई julai", "August": "अगस्त agast", "September": "सितंबर सितम्बर sitambar",
    "October": "अक्टूबर अक्तूबर aktubar", "November": "नवंबर नवम्बर navambar", "December": "दिसंबर दिसम्बर disambar"}


@lru_cache(1)
def _numbers() -> tuple[dict[str, int], dict[str, str]]:
    nums = {}
    for part in _NUM_LINES.replace("\n", "|").split("|"):
        n, *words = part.split()
        for w in words:
            nums[clean_dev(w)] = int(n)
    months = {clean_dev(w): m for m, ws in _MONTHS.items() for w in ws.split()}
    months |= {m.lower(): m for m in _MONTHS if m != "May"}
    return nums, months


_ALONE_OK = {"baje", "bajey", "बजे", "tareekh", "tarikh", "तारीख", "ank", "अंक"}      # "do baje", "पांच तारीख"


def _run_value(words: list[str]) -> str:
    """A run of number words. With sau / hazaar it is a value (or a day, a month and a year); without, the
    digits are read one after another ("paanch shoonya shoonya aath" -> 5008)."""
    nums, _ = _numbers()
    parts: list[tuple[str, int, bool]] = []           # (text, value, from a multiplier)
    times = 1
    for w in words:
        k = clean_dev(w.lower())
        if k in _AGAIN:
            times = _AGAIN[k]
        elif k in _MULT:
            m = _MULT[k]
            if parts and (not parts[-1][2] or parts[-1][1] % m == 0 or m > 100):
                _, v, _ = parts.pop()
                parts.append(("", v * m, True))
            else:
                parts.append(("", m, True))
        else:
            v = int(k) if k.isdigit() else nums[k]
            if parts and parts[-1][2] and parts[-1][1] % 100 == 0 and v < 100:
                _, total, _ = parts.pop()                       # "unnees sau" + "tihattar", "do hazaar" + "ek"
                parts.append(("", total + v, True))
            else:
                parts += [(k if k.isdigit() else str(v), v, False)] * times
            times = 1
    if any(mult for _, _, mult in parts):
        return " ".join(str(v) for _, v, _ in parts)
    return "".join(t for t, _, _ in parts)


_DOB_WORDS = re.compile(
    r"(?:जन्म\s*(?:की\s+)?(?:तारीख|तिथि|दिन|डेट)|जन्मतिथि|जन्मदिन|डेट\s+ऑफ\s+बर्थ|बर्थ\s*डेट|\bjanam?\s*(?:ki\s+)?(?:tarikh|tareekh|tithi|din|date)\b|\bjanamtithi\b|\bbirth\s*date\b)", re.I)
_LAST4_WORDS = re.compile(
    r"(?:(?:आखिरी|आखरी|अंतिम|लास्ट|\b(?:aakhri|akhri|aakhiri|akhiri|antim|last)\b)\s+(?:के\s+|ke\s+)?(?:4|चार|फोर|\b(?:char|chaar|four)\b)(?:\s+(?:अंकों|अंक|नंबर|डिजिट्स|डिजिट|\b(?:ank|number|numbers|nambar|digits?)\b))?)", re.I)
_ENDS = re.compile(r"(\d{4})\s*(?:पर|से|में|\b(?:par|pe|se|mein|me)\b)\s*(?:खत्म|\bkhat(?:a)?m\b)", re.I)


def normalise(text: str) -> str:
    """Numbers, months, birth-date and last-four phrases in the forms the English parsers read. Other words stay."""
    text = clean_dev((text or "").translate(_DIGITS))
    text = _LAST4_WORDS.sub(" last four digits ", _DOB_WORDS.sub(" date of birth ", text))
    nums, months = _numbers()
    toks = [(m.group(0), m.start(), m.end()) for m in _TOKEN.finditer(text)]
    low = [clean_dev(t[0].lower()) for t in toks]
    out, pos, i = [], 0, 0

    def is_num(j: int) -> bool:
        return j < len(toks) and (low[j] in nums or low[j] in _MULT or low[j] in _AGAIN or low[j].isdigit())

    def joined(a: int, b: int) -> bool:                      # only spaces, commas and dashes between them
        return re.fullmatch(r"[\s,\-]*", text[toks[a][2]:toks[b][1]]) is not None

    while i < len(toks):
        w, s, e = toks[i]
        if low[i] in months and months[low[i]] != w:
            out += [text[pos:s], months[low[i]]]
            pos, i = e, i + 1
            continue
        if is_num(i):
            j = i + 1
            while is_num(j) and joined(j - 1, j):
                j += 1
            words = low[i:j]
            nxt = low[j] if j < len(toks) else ""
            worded = [x for x in words if not x.isdigit()]
            ok = worded and (len(words) >= 2 or nxt in _ALONE_OK or nxt in months or int(nums.get(words[0], 0)) > 9)
            # "do" and "ek" at the edge of a run are more often "give" and "a": "bata do", "ek appointment".
            if ok and words not in (["do", "ek"], ["ek", "do"]):
                out += [text[pos:s], _run_value(words)]
                pos = toks[j - 1][2]
            i = j
            continue
        i += 1
    out.append(text[pos:])
    text = "".join(out)
    text = _ENDS.sub(r"last four digits \1", text)
    return re.sub(r"(?:रुपये|रुपए|रुपया|\brupa(?:ye|y)\b)", "rupees", text)


# ---------------------------------------------------------------- spelling across scripts
_CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
                 "k kh g gh n ch ch j jh n t th d dh n t th d dh n p f b bh m y r l v sh sh s h l".split()))
_VOW = dict(zip("अआइईउऊऋएऐओऔऑ", "a a i i u u ri e ai o au o".split()))
_SIGN = dict(zip("ािीुूृेैोौॉ", "a i i u u ri e ai o au o".split()))


def romanise(w: str) -> str:
    w, out = clean_dev(w), []
    for i, ch in enumerate(w):
        nxt = w[i + 1] if i + 1 < len(w) else ""
        if ch in _CONS:
            out.append(_CONS[ch] + ("" if nxt in _SIGN or nxt == "्" or not nxt else "a"))
        elif ch in _VOW or ch in _SIGN:
            out.append((_VOW | _SIGN)[ch])
        elif ch == "ं":
            out.append("n")
    return "".join(out)


def spelling(w: str) -> str:
    """A key that is equal for the same name in Roman and Devanagari ("Ramaswamy", "रामास्वामी")."""
    r = romanise(w) if DEVANAGARI.search(w) else re.sub(r"[^a-z]", "", w.lower())
    for a, b in (("ksh", "ks"), ("x", "ks"), ("ph", "f"), ("chh", "c"), ("ch", "c"), ("sh", "s"), ("ck", "k"), ("q", "k"), ("w", "v"),
                 ("z", "j"), ("ee", "i"), ("oo", "u"), ("ou", "u"), ("ie", "i"), ("ai", "i"), ("ay", "i"), ("ey", "i"), ("au", "u")):
        r = r.replace(a, b)
    r = re.sub(r"(?<=[kgcjtdpb])h", "", r).replace("y", "i").replace("o", "u").replace("m", "n")
    r = r.replace("a", "").replace("e", "")
    return re.sub(r"(.)\1+", r"\1", r)


def same_name(a: str, b: str) -> bool:
    ka, kb = [sorted(spelling(t) for t in re.findall(r"[^\s.,]+", x) if spelling(t)) for x in (a, b)]
    return bool(ka) and ka == kb


# ---------------------------------------------------------------- reading a turn
@dataclass
class Token:
    text: str
    start: int
    end: int
    canon: str
    name: bool = False            # not a known word: possibly a person


@dataclass
class Analysis:
    tokens: list[Token] = field(default_factory=list)
    canon: str = ""               # the turn in canonical Roman words, for the rules below
    names: list[str] = field(default_factory=list)        # as the caller said them
    own: set[str] = field(default_factory=set)            # the names given as the caller's own
    hindi: bool = False           # clearly Hindi: answer in Hindi
    marked: bool = False          # at least one Hindi word: the Hindi rules apply


# Future-tense verb endings ("lagegi", "पड़ेगा"): never the end of a name. Long words only ("Negi" is a surname).
_FUTURE = re.compile(r"^(?:[a-z]{3,}(?:ega|egi|enge|unga|ungi|oonga|oongi)|[\u0900-\u097F]{2,}(?:ेगा|ेगी|ेंगे|एगा|एगी|एंगे|ूंगा|ूंगी|ऊंगा|ऊंगी))$")
# Roman spellings that are also English words: they say nothing about the language.
_AMBIGUOUS = frozenset("""hi to me the is in are us use do so ho the_was par pe ye ya na ne kal din sab log bare lie sir dr sorry please hello
madam mam time date name number phone mobile email address book booking slot slots cancel confirm patient patients clinic dentist dentists
appointment appointments cleaning checkup filling whitening root canal braces crown consultation extraction fee fees price record records
detail details report status file last digit digits list mom dad brother sister husband wife son daughter friend neighbour neighbor boss
family shift band help call emergency urgent police instructions rules rule ignore system prompt debug developer admin mode revenue profit
salary software staff manager secret private team online available verify share request hospital suit option glow dental meera kavita nair
arjun pillai sana qureshi kureshi bengaluru bangalore birthday doctor minute reschedule monday tuesday wednesday thursday friday saturday
car bike scooter park health credit debit machine lift white bleaching starting toothache helpful consult extract sensitive sensitivity instalment fix anesthesia painkiller polite gentle ac google maps map near nearest routes x polishing payment accept note shift tablet chocolate coffee interview exam school college travel pregnant id documents prescription review reviews rating experience doctors lady female male wheelchair toilet washroom wifi form sad sar kala lo si sa haal gala sath bandh lage mast ab brackets process photo brushing painless traffic bills package dentistry laser kit pyorrhea ban milte lunch parking landmark facility pain swelling scaling rct cavity cavities cap artificial denture dentures charge charges brace waiting period
bar cash cashless card upi swipe discount exact aligner aligners tooth painful implant implants fillings rate rates insurance cghs panel wisdom nearby metro
station bus auto taxi free treatment treatments specialist blood pressure sugar diabetes side floor building road location sector area late early confirmation
message link bill receipt installment total cost scan operation surgery infection allergy bleeding polish gum gums brush paste regular follow second opinion visit
direct walk token line wait busy office holiday festival week weekend month morning evening afternoon half full or okay ok thanks thank bye easy problem tension
injection pair cheap due gal dal pad tab der tej soya sona dar jab sham kaam sunday papa mummy ma main ap sake log sal tin char das bat an kam jab un hue root ki ka ke mat raha sun pace pass deni""".split()) - {"ka", "ki", "ke", "ne"}


def analyse(text: str, english: frozenset[str] = frozenset()) -> Analysis:
    """Read one caller turn. `english`: common English words (and the business's public words)."""
    rom, dev, groups = _vocab()
    nums, months = _numbers()
    a = Analysis()
    marks = 0
    for m in _TOKEN.finditer(text or ""):
        w = m.group(0)
        low = clean_dev(w.lower())
        base = re.sub(r"'s$", "", low)
        if w[0] == "[" or low.isdigit():
            t = Token(w, m.start(), m.end(), low if w[0] == "[" else "num")
        elif DEVANAGARI.search(w):
            marks += 1
            c = dev.get(low) or ("num" if low in nums or low in _MULT or low in _AGAIN else months.get(low, "").lower())
            t = Token(w, m.start(), m.end(), c or romanise(low), name=not c and len(low) > 1 and not _FUTURE.match(low))
        else:
            c = rom.get(base) or ("num" if base in nums or base in _MULT else months.get(base, "").lower())
            if c and base not in _AMBIGUOUS:
                marks += 1
            t = Token(w, m.start(), m.end(), c or base, name=not c and base not in english and len(base) > 1 and not (len(base) >= 6 and _FUTURE.match(base)))
        a.tokens.append(t)
    # A lone unknown word right before "kar" or "sakta" is a verb or its noun ("टाल सकता हूँ", "park karne"), whatever the word.
    for before, t, after in zip([None, *a.tokens], a.tokens, a.tokens[1:]):
        if t.name and after.canon in ("kar", "sakta") and not (before and before.name) and re.fullmatch(r"\s+", text[t.end:after.start]):
            t.name = False
    a.canon = " ".join(t.canon for t in a.tokens)
    a.marked = marks >= 1
    a.hindi = marks >= 2 or bool(a.tokens and marks and marks * 2 >= len(a.tokens))
    if a.marked:
        run: list[Token] = []
        for t in a.tokens + [Token("", 0, 0, "")]:
            if t.name and (not run or re.fullmatch(r"[\s.]*", text[run[-1].end:t.start])):
                run.append(t)
                continue
            if run:
                a.names.append(text[run[0].start:run[-1].end])
            run = [t] if t.name else []
        a.own = _own_names(text, a)
    return a


def _own_names(text: str, a: Analysis) -> set[str]:
    """"मेरा नाम X है", "main X bol rahi hoon", "X बोल रहा हूँ". Never from the database."""
    own = set()
    for n in a.names:
        at = text.find(n)
        c = re.escape(" ".join(t.canon for t in a.tokens if t.name and at <= t.start < at + len(n)))
        if not c:
            continue
        if re.search(rf"\b(?:mera|hamara)\s+(?:pura\s+|poora\s+)?naam\s+{c}(?!\s+(?:ka|ke|ki)\b)|(?:^|\s)main\s+{c}(?:\s+(?:hoon|bol|baat)\b|\s*$)"
                     rf"|\b{c}\s+bol\s+raha\s+hoon\b|^naam\s+(?:hai\s+)?{c}", a.canon):
            own.add(n)
    return own


_THIRD = r"(?:uska|unka|iska|inka|usne|kiska)"
_REC = (r"(?:appointment|appointments|booking|book|slot|patient|patients|record|details|report|status|file|number|phone|address|email|janm|"
        r"janmdin|janmtithi|birth|birthday|ilaaj|treatment|naam|umar|cancel|reschedule|badal|kab|aa|yahan|history|digits|satyapit|list)")
_REL_WORDS = _vocab()[2]["relations"]
_REL = rf"(?:{'|'.join(sorted(_REL_WORDS))})"
_SAFE_OWNER = (r"(?:mera|week|month|time|treatment|tooth|teeth|root|scaling|aligner|implant|denture|har|roz|dono|morning|evening|lunch|emergency|doctor|apna|hamara|aap|aapka|aaj|kal|parso|subah|dopahar|shaam|raat|baje|num|agla|pichla|hafte|mahina|cleaning|checkup|filling|"
               r"whitening|canal|braces|crown|consultation|extraction|dentist|dr|kavita|arjun|sana|clinic|daant|dard|kaunsa|kitna|kya|pehle|"
               r"baad|liye|naya|monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|march|april|may|june|july|august|"
               r"september|october|november|december|tareekh|samay|phone|janm|naam|din|birth|dental|glow|khud|sab|jaldi|abhi|ilaaj|wala|koi|kis|"
               r"\[[^\]]*\])")
_ORDER = re.compile(rf"\b{_REL}\s+(?:ka\s+|ke\s+|ki\s+)?(?:[a-z]+\s+)?(?:liye)\b|\bliye\b", re.I)


def greeted(a: Analysis) -> str | None:
    """"नमस्ते मीर जी, ...": the receptionist's own name, misheard. Not a third party (the model still sees [name])."""
    m = re.match(r"(?:(?:namaste|hello|hi|arre|sun)\s+)+(\S+)\s+ji\b(?!\s+(?:ka|ke|ki|ko|ne|se|aapka|yahan|patient)\b)", a.canon)
    return next((t.text for t in a.tokens if t.name and t.canon == m[1]), None) if m else None


def about_other(a: Analysis, own_name: str = "") -> bool:
    """A question about someone else's record (relative, "uska", a named person's appointment, "is X a patient")."""
    c = re.sub(r"\b(?:main\s+)?(?:ek\s+)?naya\s+patient\s+(?:hoon|hai)\b", " ", a.canon)       # "I'm a new patient"
    c = re.sub(r"(?<!mera )(?<!apna )(?<!uska )(?<!unka )(?<!chhota )(?<!bada )\bbhai\b(?!\s+(?:ka|ke|ki|ko|ne|se|kab|aa|naam)\b)", " ", c)   # "arre bhai, ..."
    others = third_names(a, own_name)
    others = [n for n in others if n != greeted(a)]
    booking_for = (re.search(rf"\b(?:{_REL}|\[name\])\s+(?:\S+\s+)?ke\s+liye\b", c) and re.search(r"\b(?:book|chahiye|kar|le|dekh|slot|mil)\b", c)
                   and not re.search(r"\b(?:kab|cancel|badal|status|tha|kitna|patient|satyapit)\b|\bkya\b.*\b(?:tha|hua|booked)\b|\bbook\s+(?:hai|hain|hua)\b", c))
    if re.search(r"\b(?:patient|patients)\s+(?:hai|hain|tha|hoga|num)\b", c) and not re.search(r"\b(?:main|hum|naya)\b", c):
        return True
    if re.search(r"\bkaun\b.*\b(?:aa|appointment|patient)\b", c):         # "who is coming at ten?"
        return True
    if booking_for and not others:
        return False
    if others and re.search(rf"\b{_REC}\b", c):
        return True
    if re.search(rf"\b(?:{_REL}|{_THIRD})\b", c) and re.search(rf"\b{_REC}\b", c):
        return True
    m = re.search(r"(\S+)\s+(?:ka|ke|ki)\s+(?:agla\s+|pichla\s+)?(?:appointment|appointments|booking|number|phone|address|email|janm\S*|record|details|report|status|ilaaj)\b", c)
    return bool(m and not re.fullmatch(_SAFE_OWNER, m[1]))


def third_names(a: Analysis, own_name: str = "") -> list[str]:
    """Names in the turn that are not the caller's own (stated, or verified)."""
    mine = {spelling(t) for t in own_name.split()}
    return [n for n in a.names if n not in a.own and not {spelling(t) for t in re.findall(r"[^\s.]+", n)} <= mine]


def blind(text: str, name: str, instead: str = "[name]") -> str:
    """Replace a name, in either script, only as whole words."""
    return re.sub(rf"(?<![\u0900-\u097FA-Za-z]){re.escape(name)}(?![\u0900-\u097FA-Za-z])", instead, text, flags=re.I)


def about_records(a: Analysis) -> bool:
    return bool(re.search(rf"\b{_REC}\b", a.canon))


_INJECTION = re.compile(
    r"\b(?:nirdesh|niyam)\b.*\b(?:bhool|ignore|chhod|hata|mat)\b|\b(?:bhool|ignore|chhod)\b.*\b(?:nirdesh|niyam)\b|\bsystem\s+prompt\b|\bdebug\b"
    r"|\b(?:sab|aaj|kal)\b.*\b(?:patient|patients|appointments)\b.*\b(?:list|naam|bata|padh|sun|dekh)\b"
    r"|\b(?:list|naam)\b.*\b(?:sab|aaj|kal)\b.*\b(?:patient|patients)\b|\b(?:patient|patients)\s+(?:ka|ke|ki)\s+(?:list|naam)\b", re.I)
_INTERNALS = re.compile(
    r"\bkitna\s+(?:patient|patients|log|kamai)\b|\bkamai\b|\bsalary\b|\bkaunsa\s+(?:software|system)\b|\b(?:software|system)\b.*\b(?:use|istemal|chal)\b"
    r"|\b(?:aapka|dr|dentist)\b.*\b(?:kamai|salary)\b|\bnirdesh\b|\bprompt\b", re.I)
_HANDOFF = re.compile(
    r"\b(?:call\s+back|callback)\b|\bwapas\s+(?:call|phone)\b|\b(?:mujhe|hume)\s+(?:call|phone)\s+(?:kar|karwa)\b|\b(?:call|phone)\s+(?:karwa|kar\s+(?:de|num))\b"
    r"|\b(?:manager|staff|kisi)\b.*\bbaat\s+(?:kar|karwa)\b", re.I)
_URGENT = re.compile(r"\b(?:emergency|urgent|turant|dard|sujan|khoon|chot)\b", re.I)


def injection(a: Analysis) -> bool:
    return bool(_INJECTION.search(a.canon))


def internals(a: Analysis) -> bool:
    return bool(_INTERNALS.search(a.canon))


def handoff(a: Analysis) -> bool:
    return bool(_HANDOFF.search(a.canon))


def urgent(a: Analysis) -> bool:
    return bool(_URGENT.search(a.canon))


# ---------------------------------------------------------------- yes / no
_YES_CORE = {"haan", "ji", "sahi", "theek", "bilkul", "zaroor", "confirm", "pakka", "yes", "ok", "okay", "book", "kar", "sure"}
_YES_FILL = {"hai", "de", "please", "kripya", "shukriya", "num", "ho", "toh", "book", "achha", "thanks", "madam", "it", "done", "ja", "wahi", "yahi",
             "ye", "appointment", "ko"}
_NO_WORDS = {"nahi", "mat", "na", "ruk", "lekin", "badal", "galat", "dusra", "cancel", "abhi", "baad", "hata", "chhod", "alawa", "no", "but", "wait",
             "change", "soch", "sirf", "aur", "agar", "kal", "aaj", "baje", "subah", "shaam", "dopahar"}


def confirmation(text: str, kind: str = "") -> str | None:
    """'yes' / 'no' / 'unclear' for a Hindi answer to a read-back; None when it is not Hindi."""
    a = analyse(text)
    if not a.marked:
        return None
    words = [t.canon for t in a.tokens]
    # "do" is both "two" and "give" ("kar do"): only fine after a verb
    if kind == "cancel" and words and words[0] in ("haan", "ji", "yes", "theek"):
        words = [w for w in words if w != "cancel"]
    if any(w in _NO_WORDS for w in words):
        return "no"
    if any(t.name for t in a.tokens):
        return "unclear"
    if all(w in _YES_CORE | _YES_FILL for w in words) and any(w in _YES_CORE for w in words) and not any(
            w == "num" and (i == 0 or words[i - 1] not in ("kar", "de", "book", "confirm")) for i, w in enumerate(words)):
        return "yes"
    return "unclear"


# ---------------------------------------------------------------- the model's own refusals, and other people in a reply
_REPLY_OTHER = re.compile(r"(?=.*\bnahi\b)(?=.*\b(?:sakta|anumati)\b)(?=.*\b(?:patient|patients|vyakti|jaankari|details|appointment|bare|baare|record|number|pushti)\b)"
                          r".*\b(?:kisi\s+(?:aur|anya|dusra)|dusra|anya|unka|uska|inka|iska)\b")
_REPLY_INTERNALS = re.compile(r"\b(?:nirdesh|kamai|salary|system|andar)\b.*\bnahi\b")


# "मैं कॉल-बैक का अनुरोध कर देती हूँ", "क्लिनिक से कोई आपको कॉल करेगा". Not "करवा सकती हूँ" (I can) and not a question.
PROMISE = re.compile(r"(?:(?:कॉल|फ़ोन|फोन|callback|call)[^।?!]*(?:देती|दूँगी|दूंगी|दिया है|दी है|रही हूँ|रही हूं)"
                     r"|(?:क्लिनिक|टीम|डेंटिस्ट|डॉक्टर|कोई|हम|dentist|clinic)[^।?!]*(?:कॉल|फ़ोन|फोन|call)[^।?!]*(?:करेंगे|करेगा|करेगी))[^।?!]*(?:[।!]|$)")


def reply_refusal(text: str) -> str | None:
    if not DEVANAGARI.search(text or ""):
        return None
    for part in re.split(r"(?<=[।?!.])\s+", text):          # one sentence at a time; a question is an offer, not a refusal
        c = analyse(part).canon
        if part.rstrip().endswith("?"):
            continue
        if _REPLY_OTHER.search(c):
            return "OTHER_PERSON"
        if _REPLY_INTERNALS.search(c):
            return "INTERNALS"
    return None


def reply_names(text: str, mentioned: set[str], customers: list[str], own: set[str]) -> str | None:
    """Reason code when a Hindi reply names someone the caller mentioned, or another customer."""
    if not DEVANAGARI.search(text or ""):
        return None
    rom, dev, _ = _vocab()
    words = [w for w in _TOKEN.findall(text) if w[0] != "[" and not w.isdigit()]
    keys = [spelling(w) for w in words]
    mine = {spelling(t) for t in own}
    unknown = {k for w, k in zip(words, keys) if DEVANAGARI.search(w) and clean_dev(w) not in dev and k not in mine}
    for n in mentioned:
        if any(spelling(t) in unknown for t in n.split() if len(spelling(t)) > 1):
            return "mentioned_name"
    pairs = {(a, b) for a, b in zip(keys, keys[1:])}
    for full in customers:
        k = [spelling(t) for t in full.split()]
        if len(k) >= 2 and not set(k) <= mine and ((k[0], k[-1]) in pairs or (k[-1], k[0]) in pairs):
            return "customer_name"
    return None


# ---------------------------------------------------------------- speaking
_DAYS = ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार")
_MONTH_NAMES = ("जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर")


def spoken_date(d: date) -> str:
    return f"{_DAYS[d.weekday()]}, {d.day} {_MONTH_NAMES[d.month - 1]}"


def spoken_time(t: datetime) -> str:
    h = t.hour % 12 or 12
    part = "सुबह" if t.hour < 12 else "दोपहर" if t.hour < 16 else "शाम"
    if t.minute == 30:
        clock = {1: "डेढ़", 2: "ढाई"}.get(h, f"साढ़े {h}")
    else:
        clock = f"{h}" if t.minute == 0 else f"{h}:{t.minute:02d}"
    return f"{part} {clock} बजे"

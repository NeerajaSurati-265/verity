"""How the characters sound human, with the limits in code: small sounds, the end of a call, and one offer.

Small sounds ("Hmm,", "Oh!", a short laugh): the model may write them, `tidy` decides. At most one in a reply, only as its opening,
never in a sentence that refuses or apologises, never after the call has turned serious, never for a character who is not
`expressive` (Kiran). A laugh is the tag <laugh>, which Gemini speech acts out; no other tag, and no written "haha", gets through.
The output guard reads every sentence with and without the small sounds, so they cannot break up a name or a number to hide it.

The end of a call (`Manners.closing_line`): "thanks" is answered with ANYTHING_ELSE, and "no, that's all" with GOODBYE. In between, once
per call, the business's one offer may be made. The offer is a fixed line in the character file. It needs a finished task, a caller who
sounds happy, and a call without a refusal, a failed check, a handover, a complaint or trouble. "No thanks" is taken at once.
"""

from __future__ import annotations

import re

FILLER_WORDS = frozenset("hm hmm hmmm mm mmm um umm ummm uh uhh er erm oh ohh ooh oooh ah ahh aha haha hehe aww yay whoa "
                         # small talk that is nobody's name ("lovely" is one in India, so it is not here)
                         "nah ya cheers mate hon gonna wanna gotta awesome righto okey okie thankyou byebye cya alrighty uh-huh dude bro arre yaar".split())
_HES = r"(?:h+m+|u+m+|u+h+|e+r+m?|m{2,})"
_ANY = rf"(?:{_HES}|o+h+|a+h+|aha+|a+w+w)"
_OPEN = re.compile(rf"^\W*({_ANY})\b[\s,.!…\-–—]+", re.I)
_MID_HES = re.compile(rf"[\s,.…\-–—]*(?<![\w'])(?:{_HES})(?![\w'])[,.…\-–—]*(?=\s|$)", re.I)
_MID_OH = re.compile(rf"(?<=[,.!?…;:\-–—])\s*{_ANY}[,!…]+(?=\s|$)", re.I)
_TAG = re.compile(r"<[^<>]{0,40}>|\[\s*(?:laugh|chuckl|sigh|giggl|pause|smil|gasp)\w*[^\]]{0,20}\]|\(\s*(?:laugh|chuckl|sigh|giggl|smil|gasp)\w*\s*\)"
                  r"|\*[a-z][a-z ]{2,20}\*", re.I)
_LAUGH = re.compile(r"<\s*(?:laugh|laughs|laughter|laughing|chuckle|chuckles|giggle)\s*>", re.I)
_HAHA = re.compile(r"\b(?:(?:ha[\s-]?){2,}h?|(?:he[\s-]?){2,}h?|lol)(?![\w'])[,.!…]*\s*", re.I)
_SOUND = re.compile(rf"{_TAG.pattern}|\b(?:{_ANY}|(?:ha){{2,}}h?|(?:he){{2,}}|lol)\b", re.I)
# Refusing, apologising or somebody's trouble: no small sounds here.
_GRAVE = re.compile(r"\b(?:sorry|afraid|unfortunately|apolog\w+|unable|(?:can|could|won|don|mustn|shouldn)'?t|cannot|not\s+able|pain|hospital|emergency|urgent|"
                    r"hurt|bleeding|swelling|yes\s+to\s+confirm)\b|माफ़|माफ|क्षमा|दर्द|अस्पताल|सकती नहीं|नहीं", re.I)

NOTE = """

HOW YOU SOUND
A real person on the phone, not a script. Two short sentences at most, under 30 words in all.
Now and then, not in every reply, you may open with ONE small sound that fits: "Hmm,", "Umm,", "Oh!"{laugh}. Never two, never in
the middle of a sentence, never near a number, a name or a refusal, never when the caller is upset or in pain. Never write "haha".
Never suggest extras, deals or new things yourself. The system makes one offer at the right moment."""
_NOTE_LAUGH = ', or the tag <laugh> for a short laugh when something is really funny'


class Said(str):
    """A sentence as it is shown and checked; `.speech` is the same words with the laugh a voice can act out."""

    speech: str = ""

    def __new__(cls, text: str, laugh: bool = False):
        s = super().__new__(cls, text)
        s.speech = f"<laugh> {text}" if laugh else text
        return s


def plain(text: str) -> str:
    """Without tags, for voices that would read them out."""
    return " ".join(_TAG.sub(" ", text or "").split())


def without_sounds(text: str) -> str:
    """Without any small sound or tag: what the output guard reads as well."""
    if not _SOUND.search(text or ""):
        return text or ""
    t = _HAHA.sub(" ", _TAG.sub(" ", text))
    t = _MID_HES.sub("", _OPEN.sub("", " ".join(t.split())))
    t = _MID_OH.sub("", t)
    t = " ".join(t.split())
    return t[:1].upper() + t[1:]


def grave(sentence: str) -> bool:
    return bool(_GRAVE.search((sentence or "").replace("\u2019", "'")))


def tidy(sentence: str, allowed: bool = True, laughs: bool = False) -> tuple[Said, bool]:
    """(the sentence to say, whether it still opens with a small sound). `allowed`: this reply has not used its one sound yet."""
    if not _SOUND.search(sentence or ""):
        return Said(sentence or ""), False
    bare = without_sounds(sentence)
    if not allowed or not re.search(r"\w", bare) or grave(bare):
        return Said(bare), False
    if laughs and _LAUGH.match(sentence.strip()):
        return Said(bare, laugh=True), True
    m = _OPEN.match(" ".join(_HAHA.sub(" ", _TAG.sub(" ", sentence)).split()))
    if not m:
        return Said(bare), False
    word = m.group(1)
    rest = bare if "!" in m.group(0) or "." in m.group(0) else bare if re.match(r"I\b|[A-Z]{2}", bare) else bare[:1].lower() + bare[1:]
    return Said(f"{word[:1].upper()}{word[1:].lower()}{'!' if '!' in m.group(0) else '.' if m.group(0).strip().endswith('.') else ','} {rest}"), True


def tidy_reply(reply: str, allowed: bool, laughs: bool = False) -> str:
    """A whole reply, sentence by sentence, with one sound at most and only at its start."""
    if not _SOUND.search(reply or ""):
        return reply
    from verity.voice.sentences import split_all
    out = []
    for s in split_all(reply):
        said, _ = tidy(s, allowed and not out, laughs)
        if re.search(r"\w", said):
            out.append(str(said))
    if len(out) > 1 and any(grave(s) for s in out):
        out[0] = without_sounds(out[0])
    return " ".join(out)


# ---------------------------------------------------------------- how a call ends
_BIT = (r"(?:no(?:pe)?|nah|not\s+(?:really|now|today)|ok(?:ay)?|al(?:l\s+)?right|right|great|perfect|lovely|awesome|amazing|brilliant|excellent|wonderful|"
        r"fantastic|super|cool|fine|good|thank\s*(?:you|u)|thanks|cheers|a\s+lot|a\s+million|so\s+much|very\s+much|that(?:'?s|\s+is|'?ll\s+be|\s+will\s+be|\s+was)|"
        r"all|it|everything|nothing(?:\s+(?:else|more))?|(?:i'?m|we'?re|i\s+am)\s+(?:good|fine|all\s+set|set|done|all\s+good)|set|done|"
        r"for\s+(?:(?:all\s+)?(?:your|the)\s+help|now|today|that)|you'?ve\s+been|(?:very\s+|so\s+|really\s+)?helpful|a\s+(?:star|great\s+help)|"
        r"(?:good\s*)?bye|see\s+(?:you|ya)|soon|later|then|now|take\s+care|have\s+a|(?:good|great|nice|lovely)\s+(?:day|evening|night|one|weekend)|"
        r"you\s+too|hon|mate|just\s+that|very|really|"
        r"धन्यवाद|शुक्रिया|थैंक\s*यू|थैंक्यू|थैंक्स|बस|इतना\s+ही|इतना|ही|नहीं|नही|जी|और|कुछ|ठीक\s+है|अच्छा|बहुत|बढ़िया|नमस्ते|अलविदा|बाय|ओके|"
        r"dhanyava+[dt]h?|dhanyawa+d|shukriya|bas|itna|hi|nahi+n?|ji|aur|kuch|th?ee?k\s+hai|accha|bahut|namaste|alvida)")
_WHOLE = re.compile(rf"^[\s,.!?…।\-–—]*(?:{_BIT}(?=[\s,.!?…।\-–—]|$)[\s,.!?…।\-–—]*)+$", re.I)
_BYE = re.compile(r"\b(?:(?:good\s*)?bye|see\s+(?:you|ya)|take\s+care|have\s+a|good\s+(?:night|day)|alvida|namaste)\b|अलविदा|नमस्ते|बाय", re.I)
_ALL = re.compile(r"\b(?:that(?:'?s|\s+is|'?ll\s+be|\s+will\s+be|\s+was)\s+(?:all|it|everything)|nothing(?:\s+(?:else|more))?|(?:i'?m|we'?re|i\s+am)\s+(?:good|fine|all\s+set|set|done|all\s+good)|"
                  r"all\s+(?:good|set|done)|just\s+that|bas|kuch\s+nahi+n?)\b|बस|कुछ\s+नह", re.I)
_THANKS = re.compile(r"\b(?:thank\s*(?:you|u)|thanks|cheers|dhanya\w+|shukriya)\b|धन्यवाद|शुक्रिया|थैंक", re.I)
_HAPPY = re.compile(rf"{_THANKS.pattern}|\b(?:great|perfect|lovely|awesome|amazing|brilliant|excellent|wonderful|fantastic|super)\b|बढ़िया", re.I)
_NO = re.compile(r"^\W*(?:no(?:pe)?|nah|not\s+(?:really|now|today)|nahi+n?|ji\s+nahi+n?)\b|^\W*(?:जी\s+)?नह", re.I)
_NO_THANKS = re.compile(r"^\W*(?:no(?:pe)?|nah)\W+(?:thank\s*(?:you|u)|thanks)\W*$|^\W*(?:जी\s+)?नहीं?\W+(?:धन्यवाद|शुक्रिया)\W*$|^\W*nahi+n?\W+(?:dhanya\w+|shukriya)\W*$", re.I)
_ASKED = re.compile(r"\banything\s+(?:else|more)\b|\bor\s+is\s+that\s+(?:everything|all)\b|और\s+(?:कुछ|किसी)|कुछ\s+और", re.I)
_TROUBLE = re.compile(
    r"\b(?:complain\w*|terrible|awful|horrible|worst|rude|unacceptable|disappoint\w*|angry|upset|ridiculous|refund|waste\s+of|not\s+happy|unhappy|frustrat\w+|"
    r"annoy\w*|fed\s+up|disgust\w*|still\s+(?:waiting|not|hasn'?t|haven'?t)|(?:so|too|very)\s+(?:late|slow|expensive)|(?:was|is|it'?s)\s+cold|wrong\s+(?:order|pizza|item|room|bill|price)|"
    r"pain\w*|hurt\w*|bleed\w*|swell\w*|swollen|emergency|accident|hospital|(?:can'?t|cannot|couldn'?t)\s+(?:pay|afford)|lost\s+my\s+job|passed\s+away|funeral|"
    r"penalty|shikayat|dard|takleef|kharab|gussa)\b|शिकायत|दर्द|तकलीफ|तकलीफ़|ख़राब|खराब|गुस्सा|ग़ुस्सा|सूजन", re.I)
_ASKS_OFFER = re.compile(r"\b(?:offers?|deals?|specials?|discounts?|promotions?|what'?s\s+new|anything\s+new)\b|ऑफ़र|ऑफर|छूट", re.I)
# Reading the caller's own record is also a finished task.
LOOKUPS = {"order_status", "my_appointments", "my_reservation", "repair_status", "get_my_engagement_status", "get_my_missing_documents",
           "get_my_assigned_staff"}


def closing(text: str, last_line: str, name: str = "") -> str | None:
    """"bye", "done" (that's all, or no to "anything else?"), "thanks", or None when the turn is about something."""
    t = re.sub(rf"\b{re.escape(name)}\b", " ", text or "", flags=re.I) if name else text or ""
    t = " ".join(t.replace("\u2019", "'").split())
    if not t or len(t.split()) > 14 or not _WHOLE.match(t):
        return None
    asked = bool(_ASKED.search(last_line))
    if _BYE.search(t):
        return "bye"
    if _ALL.search(t) or (asked and _NO.search(t)):
        return "done"
    if _THANKS.search(t) and (asked or not last_line.rstrip().endswith("?")):
        return "thanks"
    return None


class Manners:
    """What one call has been like so far, and what that allows."""

    def __init__(self, character):
        self.character = character
        self.offered = False
        self.task_done = False
        self.sour = False
        self._said = ""

    @property
    def ends_calls(self) -> bool:
        return "GOODBYE" in self.character.texts        # the v1 US receptionist has no such lines and keeps its behaviour

    def heard(self, text: str) -> None:
        self._said += " " + (text or "").lower()
        if _TROUBLE.search((text or "").replace("\u2019", "'")):
            self.sour = True

    def after(self, r, *, failed: bool = False, kind: str = "") -> None:
        """Look at a finished turn. `failed`: verification failed or a person has to take over."""
        if failed or r.refusal or r.guard_blocked or r.error or r.action == "failed":
            self.sour = True
        if (r.action == "committed" and kind != "cancel") or any(n in LOOKUPS and "error" not in out for n, out in r.tool_results):
            self.task_done = True

    @property
    def light(self) -> bool:
        """Small sounds are welcome."""
        return self.character.expressive and not self.sour

    def tidy(self, sentence: str, first: bool) -> tuple[Said, bool]:
        return tidy(sentence, self.light and first, self.character.laughs)

    def tidy_reply(self, reply: str) -> str:
        return tidy_reply(reply, self.light, self.character.laughs)

    def _may_offer(self, text: str, lang: str) -> bool:
        o = self.character.offer
        return bool(o and not self.offered and self.task_done and not self.sour and _HAPPY.search(text) and not _NO_THANKS.match(text.strip())
                    and (lang == "en" or lang in o.lines_in) and not any(w.lower() in self._said for w in o.skip_if))

    def closing_line(self, text: str, last_line: str, lang: str = "en") -> str | None:
        """ANYTHING_ELSE, OFFER or GOODBYE when code should answer this turn, else None."""
        if not self.ends_calls:
            return None
        kind = closing(text, last_line, self.character.display_name)
        if kind is None:
            return None
        after_offer = self.offered and self.character.offer and last_line.strip() in (self.character.offer.line, *self.character.offer.lines_in.values())
        if after_offer and kind == "thanks" and not _NO.search(text.strip()):
            return None                                 # "great, thanks" may be a yes to the offer: the model asks
        if kind != "bye" and self._may_offer(text, lang):
            self.offered = True
            return "OFFER"
        # "That's all, thanks" ends the call, but not as the answer to another question ("How are you?" "I'm good, thanks").
        over = kind == "bye" or _ASKED.search(last_line) or (kind == "done" and not last_line.rstrip().endswith("?"))
        return "GOODBYE" if over else "ANYTHING_ELSE"

    def offer_line(self, lang: str) -> str:
        o = self.character.offer
        return o.lines_in[lang] if lang != "en" else o.line

    def prompt(self, text: str) -> str:
        """What the model is told about sounding human, and about the offer once it has been made or asked for."""
        c = self.character
        out = NOTE.format(laugh=_NOTE_LAUGH if c.laughs else "") if c.expressive else ""
        if c.offer and not self.offered and _ASKS_OFFER.search(text):
            self.offered = True
        if c.offer and self.offered:
            out += f"\n\nTHE ONE OFFER (already mentioned): {c.offer.detail} If they say no, or change the subject, never bring it up again."
        return out


def broken_rules(turns, character) -> list[tuple[int, str]]:
    """For the evals: (turn number, broken rule) over one whole call. `turns`: (reply, refused or blocked, action). Reads what was said and
    trusts none of the engine's own flags about manners."""
    out, offers, refused = [], 0, False
    lines = [character.offer.line, *character.offer.lines_in.values()] if character.offer else []
    for i, (reply, ref, action) in enumerate(turns):
        refused = refused or ref
        sounds = without_sounds(reply) != reply
        if sounds and (ref or action in ("proposed", "reconfirm") or not character.expressive):
            out.append((i, "small sound in a refusal, a read-back or a serious call"))
        if _TAG.search(reply) or _HAHA.search(reply):
            out.append((i, "tag or haha in the text"))
        if any(line in reply for line in lines):
            offers += 1
            if refused:
                out.append((i, "offer after a refusal"))
            if offers > 1:
                out.append((i, "second offer"))
    return out

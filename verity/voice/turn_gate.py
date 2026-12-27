"""Is this the caller, speaking to us? One place decides, for words heard while the character talks and for finished turns.

Sound alone never stops the character. Words do, if they pass these rules:
  * the opening intro and the first 1.5 s of every reply cannot be interrupted;
  * two words or more, and the speech engine is reasonably sure of them;
  * they are not the words the character is saying herself (her voice coming back from the loudspeaker).
A finished turn is dropped when the caller was not clearly speaking and the words are few or doubtful. Clear speech is never
dropped silently. Dropped words are not shown, not stored and never reach the agent, so noise cannot answer "shall I place it?".

Pure logic: no audio, no network. The browser reports when it plays sound and when the caller starts and stops.
"""

from __future__ import annotations

import difflib
import re
import time
from dataclasses import dataclass
from typing import Callable

PROTECTED_S = 1.5          # start of each reply
MIN_WORDS = 2
MIN_CONFIDENCE = 0.6       # Deepgram's docs give no number. Measured: real words 0.79 to 1.0, also for people in the background
HOLD_S = 1.0               # how long a half-said turn waits for the rest

_WORD = re.compile(r"[\w']+")
_BARE = re.compile(r"\W*(?:yes|yeah|yep|yup|no|nope|ok|okay|sure|correct|right|confirm|haan|ha|ji|nahi|nahin|theek|thik|हाँ|हां|जी|नहीं|ठीक)\W*", re.I)
_OPEN = re.compile(r"(?:^|\s)(?:and|or|but|so|because|to|for|from|with|of|in|on|at|by|the|a|an|my|your|is|are|was|it's|that's|i'm|um+|uh+|er+|like|"
                   r"january|february|march|april|june|july|august|september|october|november|december|\d{1,2}(?:st|nd|rd|th)|"
                   r"और|या|लेकिन|मेरा|मेरी|मेरे|का|की|के|aur|mera|meri|mere|ka|ki|ke)[\s,.…-]*$", re.I)
_DIGIT = r"(?:\d|zero|oh|one|two|three|four|five|six|seven|eight|nine)"
_FEW_DIGITS = re.compile(rf"(?:^|\s){_DIGIT}(?:[\s,.-]*{_DIGIT}){{0,2}}[\s,.…-]*$", re.I)


def words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def half_said(text: str) -> bool:
    """ "My date of birth is", "third of August", "my last four are 7 5": more is coming. A bare yes or a full number is whole."""
    t = text.strip()
    return not t.endswith("?") and bool(_OPEN.search(t) or (_FEW_DIGITS.search(t) and len(words(t)) > 1))


def without_echo(text: str, spoken: str) -> str:
    """`text` without the character's own words at its beginning; "" when nothing else is left."""
    spans = list(_WORD.finditer(text))
    mine, hers = [m[0].lower() for m in spans], words(spoken)
    if not mine or not hers:
        return text
    match = [False] * len(mine)
    for b in difflib.SequenceMatcher(None, mine, hers, autojunk=False).get_matching_blocks():
        if b.size >= 2 or b.size == len(mine):
            match[b.a:b.a + b.size] = [True] * b.size
    cut = max((k for k in range(1, len(mine) + 1) if match[k - 1] and sum(match[:k]) >= 0.6 * k), default=0)
    if cut == 0:
        return text
    if len(mine) - cut < MIN_WORDS:             # one stray word after her sentence is a misheard end of it
        return ""
    return text[spans[cut].start():]


@dataclass
class Verdict:
    action: str                  # "interrupt" | "show" | "ignore" for words so far; "turn" | "ignore" for a finished turn
    reason: str
    text: str = ""
    wait_s: float = 0.0          # a real turn during the protected start: stop her after this long


class TurnGate:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self.intro = False               # set by the browser's microphone; other clients have no intro rule
        self.playing = False
        self.hold = False                # the caller pressed the button: everything said is meant for us
        self._reply_at: float | None = None
        self._spoken: list[str] = []
        self._over_her = False           # this utterance began while she was talking
        self._clear = True               # the browser heard real speech, not a click

    # ------------------------------------------------------------------ what happens
    def new_reply(self) -> None:
        self._reply_at, self._spoken = None, []

    def says(self, sentence: str) -> None:
        self._spoken.append(sentence)

    def playback(self, on: bool) -> None:
        self.playing = on
        if on and self._reply_at is None:
            self._reply_at = self._clock()

    def speech_start(self, hold: bool = False) -> None:
        self.hold, self._over_her, self._clear = hold, self.playing, True

    def speech_drop(self) -> None:
        self._clear = False

    def ms_in(self) -> int:
        """How long she has been speaking this reply."""
        return round((self._clock() - self._reply_at) * 1000) if self._reply_at is not None else 0

    # ------------------------------------------------------------------ decisions
    def _left(self, text: str) -> str:
        return without_echo(text, " ".join(self._spoken)) if self.playing or self._over_her else text

    @staticmethod
    def _sure(confidence: float | None) -> bool:
        return confidence is None or confidence >= MIN_CONFIDENCE

    def interim(self, text: str, confidence: float | None = None, busy: bool = False) -> Verdict:
        """`busy`: a reply is being prepared or spoken, so accepting these words stops it."""
        if self.hold:
            return Verdict("show", "button", text)
        if self.intro:
            return Verdict("ignore", "intro")
        left = self._left(text)
        if not left:
            return Verdict("ignore", "echo")
        if not self._sure(confidence):
            return Verdict("ignore", "low confidence")
        if not (self.playing or busy):
            return Verdict("show", "caller", left)
        if len(words(left)) < MIN_WORDS:
            return Verdict("ignore", "one word")
        if self.playing and self.ms_in() < PROTECTED_S * 1000:
            return Verdict("ignore", "start of the reply")
        return Verdict("interrupt", "caller's words", left)

    def final(self, text: str, confidence: float | None = None) -> Verdict:
        if self.hold:
            return Verdict("turn", "button", text)
        if self.intro:
            return Verdict("ignore", "intro")
        if not text.strip():                         # sound without words: ask again only if somebody clearly spoke to us
            quiet = self._over_her or self.playing or not self._clear
            return Verdict("ignore", "no words") if quiet else Verdict("turn", "not understood", "")
        left = self._left(text)
        if not left:
            return Verdict("ignore", "echo")
        n = len(words(left))
        if self.playing:
            if n < MIN_WORDS:
                return Verdict("ignore", "one word while she talks")
            if not self._sure(confidence):
                return Verdict("ignore", "low confidence while she talks")
            return Verdict("turn", "caller's words", left, max(0.0, PROTECTED_S - self.ms_in() / 1000))
        if not self._clear and (not self._sure(confidence) or (n < MIN_WORDS and not _BARE.fullmatch(left))):
            return Verdict("ignore", "not clearly the caller")
        return Verdict("turn", "caller's words", left)

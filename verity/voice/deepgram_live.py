"""One live Deepgram transcription per call (`/v1/listen`, Nova-3), through the official SDK.

Audio is sent while the caller is still talking. Deepgram answers with interim words (live captions), final
pieces, and an end-of-speech mark (`speech_final`, or `UtteranceEnd` when background noise hides the pause).
`TurnAssembler` turns those messages into "words so far" and "the caller has finished: this is the turn".

The socket runs in its own thread. Nothing here logs audio, words or the key.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Callable

CONNECT_TIMEOUT_S = 4.0
KEEPALIVE_S = 4.0            # Deepgram closes a silent connection after about 12 s; it asks for one every 3 to 5 s


class DeepgramFailure(RuntimeError):
    """`reason` is a fixed word, safe to log and to show: invalid_key, no_credit, rate_limit, timeout, error."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def failure_reason(e: BaseException) -> str:
    if isinstance(e, DeepgramFailure):
        return e.reason
    status = getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)
    if status in (401, 403):
        return "invalid_key"
    if status == 402:
        return "no_credit"
    if status == 429:
        return "rate_limit"
    return "timeout" if isinstance(e, TimeoutError) or "timeout" in type(e).__name__.lower() else "error"


# Deepgram's short pause (END_OF_SPEECH_MS) must not cut these off. They wait for the longer pause (the browser's 0.7 s,
# or UtteranceEnd):
#  * digits, dates and spelled numbers, which people say in groups;
#  * a sentence that stops on a word that cannot end one ("my date of birth is", "and", "um");
#  * a bare yes or no: "yes... actually, make that two" must not save anything on the "yes".
_NUMBER = (r"(?:\d[\d,.:/-]*(?:st|nd|rd|th)?|zero|oh|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thir\w+|fourteen|fif\w+|"
           r"six\w+|seven\w+|eigh\w+|nine\w+|twent\w+|fort\w+|hundred|thousand|lakh|double|triple|first|second|third|fourth|"
           r"january|february|march|april|may|june|july|august|september|october|november|december)")
_OPEN_END = (r"(?:and|or|but|so|because|to|for|from|with|of|in|on|at|by|the|a|an|my|your|his|her|is|are|was|it's|that's|i'm|um+|uh+|er+|like|"
             r"और|या|लेकिन|मेरा|मेरी|मेरे|का|की|के|aur|mera|meri|mere|ka|ki|ke)")
_BARE_ANSWER = (r"(?:yes|yeah|yep|yup|ya|no|nope|ok|okay|sure|correct|right|confirm|haan|han|ha|ji|nahi|nahin|theek|thik|hai|please|"
                r"हाँ|हां|जी|नहीं|ठीक|है)")
_UNFINISHED = re.compile(rf"(?:^|\s)(?:{_NUMBER}|{_OPEN_END})[\s,.…-]*$|^\W*{_BARE_ANSWER}(?:[\s,.!]+{_BARE_ANSWER}){{0,3}}[\s,.!।]*$", re.I)


def unfinished(text: str) -> bool:
    """The caller has probably only paused. A question mark means the sentence is whole."""
    return not text.rstrip().endswith("?") and bool(_UNFINISHED.search(text))


class Words(str):
    """What was heard, with how sure the engine was (0 to 1, None = it does not say) and what ended the turn."""
    confidence: float | None = None
    ended_by: str | None = None

    @classmethod
    def of(cls, text: str, confidence: float | None = None, ended_by: str | None = None) -> "Words":
        w = cls(text)
        w.confidence, w.ended_by = confidence, ended_by
        return w


def _average(scored: list[tuple[str, float | None]]) -> float | None:
    """Confidence of several pieces together, by their number of words."""
    known = [(len(t.split()), c) for t, c in scored if c is not None and t]
    return sum(n * c for n, c in known) / sum(n for n, _ in known) if known else None


class TurnAssembler:
    """Pure logic: Deepgram messages in, ("interim", text) / ("final", text) / ("flushed", "") out.
    "flushed" answers our Finalize when there were no more words."""

    def __init__(self):
        self.parts: list[tuple[str, float | None]] = []

    def feed(self, m) -> list[tuple[str, str]]:
        kind = getattr(m, "type", None)
        if kind == "UtteranceEnd":
            return self._flush("utterance_end")
        if kind != "Results":
            return []
        alts = m.channel.alternatives
        text = (alts[0].transcript if alts else "").strip()
        piece = (text, getattr(alts[0], "confidence", None) if alts else None)
        if not m.is_final:
            return [("interim", self._joined(self.parts + [piece]))] if text else []
        if text:
            self.parts.append(piece)
        if m.from_finalize or (m.speech_final and not unfinished(self._joined(self.parts))):
            return self._flush("finalize" if m.from_finalize else "speech_final") + ([("flushed", "")] if m.from_finalize else [])
        return [("interim", self._joined(self.parts))] if text else []

    @staticmethod
    def _joined(parts, ended_by: str | None = None) -> Words:
        return Words.of(" ".join(t for t, _ in parts), _average(parts), ended_by)

    def _flush(self, ended_by: str) -> list[tuple[str, str]]:
        text, self.parts = self._joined(self.parts, ended_by), []
        return [("final", text)] if text else []


class DeepgramLive:
    def __init__(self, client, params: dict, on_event: Callable[[str, str], None], on_error: Callable[[str], None]):
        self._client, self._params = client, params
        self._on_event, self._on_error = on_event, on_error
        self._conn = None
        self._ready = threading.Event()
        self._closed = threading.Event()
        self._failure: BaseException | None = None
        self._last_sent = time.monotonic()
        self._turns = TurnAssembler()

    def open(self) -> "DeepgramLive":
        threading.Thread(target=self._run, daemon=True, name="deepgram-live").start()
        if not self._ready.wait(CONNECT_TIMEOUT_S):
            self.close()
            raise DeepgramFailure("timeout")
        if self._failure:
            raise DeepgramFailure(failure_reason(self._failure))
        threading.Thread(target=self._keep_alive, daemon=True, name="deepgram-keepalive").start()
        return self

    def _run(self) -> None:
        from deepgram.core.events import EventType
        try:
            with self._client.listen.v1.connect(**self._params) as conn:
                self._conn = conn
                conn.on(EventType.MESSAGE, self._message)
                conn.on(EventType.ERROR, lambda e: self._fail(e if isinstance(e, BaseException) else RuntimeError()))
                self._ready.set()
                if not self._closed.is_set():
                    conn.start_listening()
            self._fail(RuntimeError())            # the server hung up although we had not
        except Exception as e:
            self._fail(e)

    def _fail(self, e: BaseException) -> None:
        if self._closed.is_set():
            return
        opened = self._ready.is_set()
        self._failure = e
        self._closed.set()
        self._ready.set()
        if opened:                                # before that, open() raises
            self._on_error(failure_reason(e))

    def _message(self, m) -> None:
        if getattr(m, "type", None) == "Error":
            self._fail(RuntimeError())
            return
        for kind, text in self._turns.feed(m):
            self._on_event(kind, text)

    def _keep_alive(self) -> None:
        while not self._closed.wait(1.0):
            if time.monotonic() - self._last_sent >= KEEPALIVE_S:
                self._send("send_keep_alive")

    def _send(self, method: str, *args) -> None:
        if self._closed.is_set():
            return
        self._last_sent = time.monotonic()
        try:
            getattr(self._conn, method)(*args)
        except Exception as e:
            self._fail(e)

    def send(self, pcm: bytes) -> None:
        self._send("send_media", pcm)

    def finalize(self) -> None:
        """The browser heard the caller stop: give us what you have now."""
        self._send("send_finalize")

    def close(self) -> None:
        if not self._closed.is_set():
            self._send("send_close_stream")
            self._closed.set()

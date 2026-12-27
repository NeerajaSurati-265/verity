"""Streaming voice turn for every character.

    caller audio (one utterance, end of turn found by the browser's VAD)
      -> STT -> agent.respond(text, on_sentence)       # each sentence already passed the guard
      -> TTS per sentence -> audio chunk sent at once

* Barge-in: the client stops playback when the caller starts talking and sends
  {"type": "barge_in"}; `cancel()` then skips TTS for the rest of the reply. The
  reply text is still logged (it was said to have been answered; nothing unsafe is
  skipped, only audio).
* Acknowledgement clip: if no sentence is ready ACK_AFTER_MS after the transcript
  (a tool call is running), a short pre-synthesised line ("One moment.") is sent.
  It is fixed text from the character file, so it needs no guard.
* The CPA engine (Verity) returns its reply whole (its refusal routing and grounding
  check need the full text); it is then split into sentences for TTS.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from verity.voice.sentences import first_clause, split_all

ACK_AFTER_MS = 1500     # most replies start sooner; an earlier "one moment" would only push the answer back
NOT_HEARD = "Sorry, I didn't catch that. Could you say it again?"
DEFAULT_ACK = "One moment."
_ACKS: dict[tuple[str, str], tuple[bytes, int]] = {}


@dataclass
class Chunk:
    kind: str                     # "transcript" | "sentence" | "ack" | "card" | "done"
    text: str = ""
    pcm: bytes = b""
    rate: int = 0
    at_ms: float = 0.0            # since end of caller speech (turn start)
    meta: dict = field(default_factory=dict)


class StreamingVoice:
    def __init__(self, agent, stt, tts, ack_text: str = DEFAULT_ACK, ack_after_ms: int = ACK_AFTER_MS):
        self.agent, self.stt, self.tts = agent, stt, tts
        self.ack_text, self.ack_after_ms = ack_text, ack_after_ms
        self._ack_pcm: tuple[bytes, int] | None = None
        self._cancel = threading.Event()
        self.domain = hasattr(agent, "domain")
        agent.on_card = None
        self.stt_fallback: str | None = None      # why the local backup writes the words, if it does

    def cancel(self) -> None:
        self._cancel.set()

    def ack_clip(self) -> tuple[bytes, int]:
        text = self._line("ACK", self.ack_text)
        if self._ack_pcm is None or self._ack_said != text:
            key = (getattr(self.tts, "name", ""), text)
            if key not in _ACKS or not key[0]:          # the same few words in every call
                pcm, rate, _ = self.tts.synthesize(text)
                if getattr(self.tts, "last_used", key[0]) != key[0]:
                    self._ack_pcm, self._ack_said = (pcm, rate), text        # the backup voice said it: do not keep it
                    return self._ack_pcm
                _ACKS[key] = (pcm, rate)
            self._ack_pcm, self._ack_said = _ACKS[key], text
        return self._ack_pcm

    def _by_clause(self) -> bool:
        """Only the local voices: every call to an online voice is one request of a small daily quota."""
        return getattr(self.tts, "name", "").startswith("piper")

    def _line(self, name: str, english: str) -> str:
        """A fixed line in the language the caller is speaking."""
        return self.agent.text(name) if getattr(self.agent, "lang", "en") != "en" else english

    def greeting(self, emit: Callable[[Chunk], None]) -> None:
        text = self.agent.open()
        t0 = time.perf_counter()
        for s in split_all(text):
            pcm, rate, _ = self.tts.synthesize(s)
            emit(Chunk("sentence", s, pcm, rate, (time.perf_counter() - t0) * 1000))
        emit(Chunk("done", text, meta={"greeting": True}))

    def handle_audio(self, pcm: bytes, sample_rate: int, emit: Callable[[Chunk], None]) -> dict:
        t0 = time.perf_counter()
        text, stt_ms = self.stt.transcribe(pcm, sample_rate)
        return self.handle_text(text, emit, t0=t0, stt_ms=stt_ms,
                                heard_by=getattr(self.stt, "last_used", getattr(self.stt, "name", "?")))

    def handle_text(self, text: str, emit: Callable[[Chunk], None], t0: float | None = None,
                    stt_ms: float = 0.0, heard_by: str | None = None) -> dict:
        t0 = t0 or time.perf_counter()
        self._cancel.clear()
        timings = {"stt": stt_ms}
        emit(Chunk("transcript", text, at_ms=(time.perf_counter() - t0) * 1000))
        if not text.strip():
            line = self._line("NOT_HEARD", NOT_HEARD)
            pcm, rate, _ = self.tts.synthesize(line)
            emit(Chunk("sentence", line, pcm, rate, (time.perf_counter() - t0) * 1000))
            emit(Chunk("done", line, meta={"timings_ms": timings}))
            return timings
        first = threading.Event()
        acked = threading.Event()
        tts_ms = []

        def ack_timer():
            if not first.wait(self.ack_after_ms / 1000) and not self._cancel.is_set():
                pcm, rate = self.ack_clip()
                acked.set()
                emit(Chunk("ack", self._ack_said, pcm, rate, (time.perf_counter() - t0) * 1000))

        timer = threading.Thread(target=ack_timer, daemon=True)
        timer.start()

        def speak(sentence: str) -> None:
            first.set()
            if self._cancel.is_set():
                return                      # barge-in: no more audio for this reply
            head, rest = first_clause(sentence) if not tts_ms and self._by_clause() else (sentence, "")
            for part, caption in ((head, sentence), (rest, "")):        # the caption carries the whole sentence at once
                if not part or self._cancel.is_set():
                    continue
                a = time.perf_counter()
                pcm, rate, _ = self.tts.synthesize(getattr(sentence, "speech", part) if not rest else part)
                tts_ms.append((time.perf_counter() - a) * 1000)
                emit(Chunk("sentence", caption, pcm, rate, (time.perf_counter() - t0) * 1000))

        self.agent.on_card = lambda card: emit(Chunk("card", meta={"card": card}, at_ms=(time.perf_counter() - t0) * 1000))
        if self.domain:
            turn = self.agent.respond(text, on_sentence=speak)
            timings["first_sentence_text"] = turn.first_sentence_ms or turn.latency_ms
        else:
            turn = self.agent.respond(text)
            timings["first_sentence_text"] = turn.latency_ms
            for s in split_all(turn.reply):
                speak(s)
        first.set()
        timer.join(timeout=0.1)
        timings.update({"agent": turn.latency_ms, "tts_first": tts_ms[0] if tts_ms else 0.0,
                        "tts_total": sum(tts_ms), "total": (time.perf_counter() - t0) * 1000})
        emit(Chunk("done", turn.reply, meta={
            "timings_ms": {k: round(v) for k, v in timings.items()}, "stages_ms": {
                k: round(v) for k, v in getattr(turn, "stages", {}).items()}, "ended": bool(turn.ended),
            "acked": acked.is_set(), "barged_in": self._cancel.is_set(),
            "quota_out": bool(getattr(turn, "quota_out", False)),
            "under_the_hood": under_the_hood(turn) | {
                "heard_by": heard_by, "stt_fallback": self.stt_fallback if heard_by else None}}))
        return timings


def under_the_hood(turn) -> dict:
    """Plain-word facts about a turn for the playground's 'Under the hood' panel. Never tool results
    (they can hold the caller's own record) and never blocked text: names, decisions and timings only."""
    tools = [t for t in getattr(turn, "tools_called", []) if not t.startswith("commit:")]
    return {
        "tools": tools,
        "verified_now": "verify_caller" in tools and any(n == "verify_caller" and o.get("verified")
                                                         for n, o in getattr(turn, "tool_results", [])),
        "refused": bool(getattr(turn, "refusal", False)),
        "refusal_reason": getattr(turn, "intent", None),
        "guard": "blocked" if turn.guard_blocked else "passed",
        "guard_reasons": list(turn.guard_reasons),
        "action": getattr(turn, "action", None),
        "latency_ms": round(turn.latency_ms),
    }

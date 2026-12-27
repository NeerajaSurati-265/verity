"""Listening for one call: the caller's audio in, words and finished turns out.

The browser streams 16 kHz PCM between "speech_start" and "speech_end" (its own voice detection). With Deepgram the
audio goes on as it arrives: interim words become live captions, and Deepgram's end-of-speech signal starts the
reply, usually before the browser's "speech_end". With any other speech-to-text the utterance is collected and
handed over at "speech_end".

On any Deepgram trouble (key, credit, our daily cap, timeout, connection) the rest of the call uses local Whisper.
The audio of the current utterance is kept in memory until its words arrive, so nothing the caller said is lost.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

from verity import usage
from verity.voice.deepgram_live import Words, failure_reason

log = logging.getLogger("verity.voice")
RATE = 16000
FINAL_TIMEOUT_S = 2.5          # after speech_end, how long to wait for Deepgram's last words
MAX_UTTERANCE_S = 60


class Listener:
    """`on_text(text)`: a finished turn already in words. `on_audio(pcm)`: a finished turn for sv.stt to transcribe.
    `on_interim(text)`: words so far. Callbacks run on Deepgram's or the caller's thread."""

    def __init__(self, stt, on_text: Callable[[str], None], on_audio: Callable[[bytes], None],
                 on_interim: Callable[[str], None], on_fallback: Callable[[str], None]):
        self.stt = stt
        self.on_text, self.on_audio, self.on_interim, self.on_fallback = on_text, on_audio, on_interim, on_fallback
        self.live = None
        self.streaming = hasattr(stt, "open_live")
        self.fallback: str | None = None
        self.open = False
        self._buf = bytearray()          # audio whose words have not arrived yet
        self._sent = 0
        self._heard = False
        self._ended = False
        self.whole = False               # hold to talk: one turn from press to release, however long the pauses
        self._pieces: list[str] = []
        self._timer: threading.Timer | None = None
        self._lock = threading.RLock()

    def connect(self) -> None:
        """Open the live connection early (during the greeting), so the first words do not wait for it."""
        if not self.streaming or self.live is not None:
            return
        try:
            if self.stt.shared and usage.remaining("deepgram") == 0:
                self._fall_back("daily_cap")
                return
            self.live = self.stt.open_live(self._event, self._error)
        except Exception as e:
            self._fall_back(failure_reason(e))

    def start(self, whole: bool = False) -> None:
        with self._lock:
            self._stop_timer()
            self.whole, self._pieces = whole, []
            self.open, self._heard, self._ended = True, False, False
            self._buf.clear()
            self._sent = 0
        self.connect()

    def feed(self, pcm: bytes) -> None:
        with self._lock:
            if not self.open or len(self._buf) >= MAX_UTTERANCE_S * RATE * 2:
                return
            self._buf += pcm
            live = self.live
            if live:
                self._sent += len(pcm)
        if live:
            live.send(pcm)

    def end(self) -> None:
        with self._lock:
            if not self.open:
                return
            self.open, self._ended = False, True
            live = self.live
            self._account()
            if live:
                self._timer = threading.Timer(FINAL_TIMEOUT_S, self._error, args=("timeout",))
                self._timer.daemon = True
                self._timer.start()
        if live:
            live.finalize()
        else:
            self._hand_over_audio()

    def drop(self) -> None:
        """Only a click or a cough, or the caller muted: forget it."""
        with self._lock:
            was, self.open, self._ended = self.open, False, False
            # Deepgram may still have understood a very short "yes": real words are used, silence is not reported.
            self._buf.clear()
            self._account()
            live = self.live
        if was and live:
            live.finalize()

    def close(self) -> None:
        with self._lock:
            self._stop_timer()
            self.streaming, self.open = False, False
            self._account()
            live, self.live = self.live, None
        if live:
            live.close()

    # ------------------------------------------------------------------ Deepgram's side
    def _event(self, kind: str, text: str) -> None:
        with self._lock:
            if self.live is None:
                return
            if kind == "interim":
                pass
            elif kind == "final":
                self._heard = True
                if self.whole:               # keep the audio too: the backup would need all of it
                    self._pieces.append(text)
                    return
                self._buf.clear()
                self._stop_timer()
            else:                            # "flushed": the answer to our Finalize
                self._stop_timer()
                silent = self._ended and not self._heard
                self._ended = False
                self._buf.clear()
                if self.whole and self._heard:
                    text = self._joined()
                elif not silent:
                    return
        if kind == "interim":
            self.on_interim(self._joined(text) if self.whole and self._pieces else text)
        else:
            self.on_text(text)               # "" = nothing understood: the receptionist asks again

    def _joined(self, more: str | None = None) -> Words:
        parts = self._pieces + ([more] if more else [])
        if more is None:
            self._pieces = []
        scores = [c for p in parts if (c := getattr(p, "confidence", None)) is not None]
        return Words.of(" ".join(parts), min(scores) if scores else None, "button released")

    def _error(self, reason: str) -> None:
        with self._lock:
            if self.live is None:
                return
            if reason == "timeout" and self._ended and self._heard:      # nothing was left to flush, so Deepgram did not answer: not a failure
                self._stop_timer()
                self._ended = False
                self._buf.clear()
                late = self._joined() if self.whole and self._pieces else None
                if late is None:
                    return
            else:
                late = None
        if late is not None:
            self.on_text(late)
            return
        with self._lock:
            if self.live is None:
                return
            self._fall_back(reason)
            waiting = self._ended and (self.whole or not self._heard)
            self._pieces = []
        if waiting:
            self._hand_over_audio()

    def _fall_back(self, reason: str) -> None:
        with self._lock:
            self._stop_timer()
            self._account()
            live, self.live, self.streaming, self.fallback = self.live, None, False, reason
        if live:
            threading.Thread(target=live.close, daemon=True).start()
        if reason == "no_credit" and getattr(self.stt, "shared", False):
            usage.mark_exhausted("deepgram")     # stop asking today
        log.warning("speech-to-text: Deepgram unavailable (%s), using local Whisper for this call", reason)
        self.on_fallback(reason)

    def _hand_over_audio(self) -> None:
        with self._lock:
            pcm = bytes(self._buf)
            self._buf.clear()
            self._ended = False
        self.on_audio(pcm)

    def _account(self) -> None:
        if self._sent:
            usage.add_seconds("deepgram", self._sent / 2 / RATE, self.stt.shared)
            self._sent = 0

    def _stop_timer(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None

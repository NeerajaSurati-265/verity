"""One live Deepgram transcription per call (`/v1/listen`, Nova-3), through the official SDK.

Audio is sent while the caller is still talking. Deepgram answers with interim words (live captions), final
pieces, and an end-of-speech mark (`speech_final`, or `UtteranceEnd` when background noise hides the pause).
`TurnAssembler` turns those messages into "words so far" and "the caller has finished: this is the turn".

The socket runs in its own thread. Nothing here logs audio, words or the key.
"""

from __future__ import annotations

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


class TurnAssembler:
    """Pure logic: Deepgram messages in, ("interim", text) / ("final", text) / ("flushed", "") out.
    "flushed" answers our Finalize when there were no more words."""

    def __init__(self):
        self.parts: list[str] = []

    def feed(self, m) -> list[tuple[str, str]]:
        kind = getattr(m, "type", None)
        if kind == "UtteranceEnd":
            return self._flush()
        if kind != "Results":
            return []
        alts = m.channel.alternatives
        text = (alts[0].transcript if alts else "").strip()
        if not m.is_final:
            return [("interim", " ".join(self.parts + [text]))] if text else []
        if text:
            self.parts.append(text)
        if m.speech_final or m.from_finalize:
            return self._flush() + ([("flushed", "")] if m.from_finalize else [])
        return [("interim", " ".join(self.parts))] if text else []

    def _flush(self) -> list[tuple[str, str]]:
        text, self.parts = " ".join(self.parts), []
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

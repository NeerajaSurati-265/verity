"""Bring your own key (BYOK) for the playground.

* The browser keeps the visitor's Gemini key (and, optionally, a Deepgram key) in sessionStorage (localStorage only if they tick
  "remember on this device") and sends it in the first WebSocket message of a call, never in a URL.
* The server holds it in the call's provider object only: never written to the database, a file or a
  log, and dropped when the call ends. BYOK requests do not count against the shared daily cap.
* `validate()` makes one cheap metadata call (models.get) before the key is used.
* `KeyRedactingFilter` replaces anything key-shaped in every log record, as a second line of defence.
"""

from __future__ import annotations

import logging
import re

KEY_RE = re.compile(r"AIza[0-9A-Za-z_\-]{35}")
DEEPGRAM_KEY_RE = re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{40}(?![0-9a-fA-F])")
_GENERIC_SECRET_RE = re.compile(r"(?i)(api[_-]?key|x-goog-api-key|authorization)(['\"]?\s*[:=]\s*['\"]?)((?:token\s+|bearer\s+)?[^\s'\",}]+)")


def looks_like_key(key: str) -> bool:
    return bool(KEY_RE.fullmatch((key or "").strip()))


def redact(text: str) -> str:
    text = DEEPGRAM_KEY_RE.sub("[key]", KEY_RE.sub("[key]", text))
    return _GENERIC_SECRET_RE.sub(lambda m: m.group(1) + m.group(2) + "[key]", text)


class KeyRedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        clean = redact(msg)
        if clean != msg:
            record.msg, record.args = clean, None
        return True


def install_log_filter() -> None:
    """Attach the filter to the root logger's handlers and the loggers uvicorn and the SDK use."""
    f = KeyRedactingFilter()
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "google_genai", "google", "deepgram", "websockets",
                 "websockets.client", "verity.voice"):
        lg = logging.getLogger(name)
        if not any(isinstance(x, KeyRedactingFilter) for x in lg.filters):
            lg.addFilter(f)
        for h in lg.handlers:
            if not any(isinstance(x, KeyRedactingFilter) for x in h.filters):
                h.addFilter(f)


def validate(key: str, model: str | None = None) -> bool:
    """One cheap call with the visitor's key. Returns False for a bad or unusable key; never raises
    and never includes the key in an error."""
    if not looks_like_key(key):
        return False
    import os

    from google import genai
    try:
        client = genai.Client(api_key=key.strip(), http_options={"api_version": "v1beta", "timeout": 10_000})
        client.models.get(model=model or os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite")
        return True
    except Exception:
        return False


def validate_deepgram(key: str) -> bool:
    """One cheap call (list projects, no audio) with the visitor's Deepgram key. Never raises, never logs the key."""
    if not DEEPGRAM_KEY_RE.fullmatch((key or "").strip()):
        return False
    from deepgram import DeepgramClient
    try:
        DeepgramClient(api_key=key.strip(), timeout=10, max_retries=0).manage.v1.projects.list()
        return True
    except Exception:
        return False

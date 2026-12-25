"""Daily request counters per provider (free-tier budgeting).

`count("gemini")` adds one request to today's counter (Pacific time, the day
Google's free-tier quotas reset) and raises LLMQuotaError when the cap for
that provider is reached. Three counters, each with its own cap from env:
  gemini      the language model      GEMINI_DAILY_CAP      [400]
  gemini_stt  Gemini speech to text   GEMINI_STT_DAILY_CAP  [60]
  gemini_tts  Gemini text to speech   GEMINI_TTS_DAILY_CAP  [50]
  deepgram    seconds of audio        DEEPGRAM_DAILY_SECONDS_CAP [3600]  (paid from a fixed credit, so no script lifts it)
0 means no local cap (evals use that: the real quota stops them). Google counts
requests per project and per model, and the LLM and STT default to the same
model, so keep those two caps together below that model's daily limit (about
500 observed for Flash-Lite on 2026-12-21; AI Studio shows yours).
`mark_exhausted()` records that Google itself said the day's quota is gone, so
new demo calls get the break screen at once.

Counts live in one small JSON file (USAGE_FILE, default .cache/usage.json).
It holds only dates, provider names and integers: never keys, prompts or
caller text. Requests made with a visitor's own key (BYOK) are not counted
against the shared cap (`shared=False`).
"""

from __future__ import annotations

import json
import math
import os
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

_LOCK = threading.Lock()
_TZ = ZoneInfo("America/Los_Angeles")
_ROOT = Path(__file__).resolve().parent.parent


DEFAULT_CAPS = {"gemini": 400, "gemini_stt": 60, "gemini_tts": 50, "deepgram": 3600}
CAP_ENV = {"deepgram": "DEEPGRAM_DAILY_SECONDS_CAP"}


def _file() -> Path:
    return Path(os.environ.get("USAGE_FILE") or _ROOT / ".cache" / "usage.json")


def today() -> str:
    return datetime.now(_TZ).date().isoformat()


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def cap(provider: str) -> int:
    default = DEFAULT_CAPS.get(provider, 0)
    try:
        raw = os.environ.get(CAP_ENV.get(provider, f"{provider.upper()}_DAILY_CAP"), "").strip()
        return int(raw) if raw else default
    except ValueError:
        return default              # a typo must not switch the cap off


def exhausted(provider: str) -> bool:
    """True once the provider itself said today's quota is used up."""
    return bool(_load(_file()).get(today(), {}).get(f"{provider}.exhausted"))


def mark_exhausted(provider: str) -> None:
    _add(f"{provider}.exhausted", 1, 0)


def is_daily_quota_error(e: Exception) -> bool:
    """A 429 whose QuotaFailure names a per-day quota (quotaId "...PerDay..."), not a per-minute one."""
    return getattr(e, "code", None) == 429 and "perday" in str(getattr(e, "details", "")).lower()


def used(provider: str, day: str | None = None) -> int:
    return int(_load(_file()).get(day or today(), {}).get(provider, 0))


def remaining(provider: str) -> int | None:
    if exhausted(provider):
        return 0
    c = cap(provider)
    return None if c <= 0 else max(c - used(provider), 0)


def count(provider: str, n: int = 1, shared: bool = True) -> int:
    """Record n requests; raise LLMQuotaError if the shared daily cap is reached."""
    if not shared or os.environ.get("USAGE_DISABLED") == "1":
        return 0
    return _add(provider, n, cap(provider))


def add_seconds(provider: str, seconds: float, shared: bool = True) -> None:
    """Record audio seconds already sent. Never raises: the cap is checked before the next utterance."""
    if shared and seconds > 0 and os.environ.get("USAGE_DISABLED") != "1":
        _add(provider, math.ceil(seconds), 0)


def no_local_caps() -> None:
    """For eval, bench and red-team runs: only the provider's real quota stops them."""
    for p in ("gemini", "gemini_stt", "gemini_tts"):
        os.environ[f"{p.upper()}_DAILY_CAP"] = "0"


def _add(provider: str, n: int, c: int) -> int:
    from verity.llm import LLMQuotaError
    if os.environ.get("USAGE_DISABLED") == "1":
        return 0
    path = _file()
    with _LOCK:
        data = _load(path)
        day = today()
        data = {day: data.get(day, {})}           # keep today only
        cur = int(data[day].get(provider, 0))
        if c > 0 and cur + n > c:
            raise LLMQuotaError(f"daily cap for {provider} reached ({c})", daily=True)
        data[day][provider] = cur + n
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(path)
        except OSError:
            pass
        return cur + n

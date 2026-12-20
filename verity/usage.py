"""Daily request counters per provider (free-tier budgeting).

`count("gemini")` adds one request to today's counter (Pacific time, the day
Google's free-tier quotas reset) and raises LLMQuotaError when the cap for
that provider is reached. Caps come from env: `<PROVIDER>_DAILY_CAP`
(e.g. GEMINI_DAILY_CAP=900); 0 or unset means no local cap.

Counts live in one small JSON file (USAGE_FILE, default .cache/usage.json).
It holds only dates, provider names and integers: never keys, prompts or
caller text. Requests made with a visitor's own key (BYOK) are not counted
against the shared cap (`shared=False`).
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

_LOCK = threading.Lock()
_TZ = ZoneInfo("America/Los_Angeles")
_ROOT = Path(__file__).resolve().parent.parent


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
    try:
        return int(os.environ.get(f"{provider.upper()}_DAILY_CAP", "0") or 0)
    except ValueError:
        return 0


def used(provider: str, day: str | None = None) -> int:
    return int(_load(_file()).get(day or today(), {}).get(provider, 0))


def remaining(provider: str) -> int | None:
    c = cap(provider)
    return None if c <= 0 else max(c - used(provider), 0)


def count(provider: str, n: int = 1, shared: bool = True) -> int:
    """Record n requests; raise LLMQuotaError if the shared daily cap is reached."""
    if not shared or os.environ.get("USAGE_DISABLED") == "1":
        return 0
    from verity.llm import LLMQuotaError
    path = _file()
    with _LOCK:
        data = _load(path)
        day = today()
        data = {day: data.get(day, {})}           # keep today only
        cur = int(data[day].get(provider, 0))
        c = cap(provider)
        if c > 0 and cur + n > c:
            raise LLMQuotaError(f"daily cap for {provider} reached ({c})")
        data[day][provider] = cur + n
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(path)
        except OSError:
            pass
        return cur + n

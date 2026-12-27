"""Protection for the public demo: per-visitor rate limits, a conversation time cap, the shared daily
model cap and an off switch. In-memory (one process); a multi-process deployment would move the counters
to Redis or Postgres.

Env (all optional, defaults in brackets):
  DEMO_ENABLED [1]              0 = every call gets the "taking a break" screen
  DEMO_MAX_CALL_SECONDS [300]   a conversation ends politely after this
  DEMO_CALLS_PER_HOUR [12]      new conversations per visitor per hour
  DEMO_TURNS_PER_MINUTE [20]    caller turns per visitor per minute
  API_REQUESTS_PER_MINUTE [120] HTTP /api/* requests per visitor per minute (key checks: 5)
  TRUST_PROXY [0]               1 = take the visitor address from X-Forwarded-For (behind Caddy only)
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def demo_enabled() -> bool:
    return os.environ.get("DEMO_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")


def max_call_seconds() -> int:
    return _int("DEMO_MAX_CALL_SECONDS", 300)


class RateLimiter:
    """Sliding-window counters per (bucket, key)."""

    def __init__(self, clock=time.monotonic):
        self._hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self._lock = threading.Lock()
        self._clock = clock

    def allow(self, bucket: str, key: str, limit: int, window_s: float) -> bool:
        now = self._clock()
        with self._lock:
            q = self._hits[(bucket, key)]
            while q and now - q[0] >= window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            if len(self._hits) > 50_000:          # bound memory: drop idle keys
                for k in [k for k, v in self._hits.items() if not v][:10_000]:
                    del self._hits[k]
            return True


LIMITER = RateLimiter()


def visitor(scope_headers: dict, client_host: str | None) -> str:
    if os.environ.get("TRUST_PROXY") == "1":
        fwd = scope_headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return client_host or "unknown"


def allow_call(key: str) -> bool:
    return LIMITER.allow("call", key, _int("DEMO_CALLS_PER_HOUR", 12), 3600)


def allow_turn(key: str) -> bool:
    return LIMITER.allow("turn", key, _int("DEMO_TURNS_PER_MINUTE", 20), 60)


def allow_api(key: str, path: str) -> bool:
    if path.startswith("/api/byok"):
        return LIMITER.allow("byok", key, 5, 60)
    return LIMITER.allow("api", key, _int("API_REQUESTS_PER_MINUTE", 120), 60)


def break_reason(byok: bool) -> str | None:
    """Why a new conversation cannot start now, or None. A visitor's own key skips the shared cap."""
    if not demo_enabled():
        return "disabled"
    if byok:
        return None
    from verity import usage
    provider = (os.environ.get("LLM_PROVIDER") or "gemini").strip().lower()
    if provider == "gemini" and usage.remaining("gemini") == 0:
        return "daily_cap"
    return None

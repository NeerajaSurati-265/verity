"""Opt-in: why did the character stop, and what was heard? VOICE_DEBUG_LOG=1 writes one JSON line per event to
.cache/voice-debug.jsonl (gitignored). Off by default, never in production; with the switch off, starting the server
deletes the file. Digits are written as [redacted], so a date of birth or last 4 said aloud does not land here.

    tail -f .cache/voice-debug.jsonl
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from verity import production
from verity.db import PROJECT_ROOT

FILE = Path(os.environ.get("VOICE_DEBUG_LOG_FILE") or PROJECT_ROOT / ".cache" / "voice-debug.jsonl")
_LOCK = threading.Lock()
_NUM = (r"(?:\d[\d,.:/-]*|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|"
        r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|double|triple)")
_NUMBERS = re.compile(rf"\b{_NUM}(?:[\s,-]+{_NUM})+\b|\d{{2,}}[\d,.:/-]*", re.I)


def enabled() -> bool:
    return os.environ.get("VOICE_DEBUG_LOG") == "1" and not production.is_production()


def on_startup() -> None:
    if not enabled():
        FILE.unlink(missing_ok=True)


def clean(value):
    if isinstance(value, str):
        return _NUMBERS.sub("[redacted]", value)[:300]
    if isinstance(value, float):
        return round(value, 3)
    return value


def write(call: str, event: str, **facts) -> None:
    if not enabled():
        return
    row = {"at": time.strftime("%H:%M:%S") + f".{int(time.time() * 1000) % 1000:03d}", "call": call[-6:], "event": event}
    row |= {k: clean(v) for k, v in facts.items() if v is not None}
    with _LOCK:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        with FILE.open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

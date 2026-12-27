"""Opt-in: hear exactly what the server hears. VOICE_DEBUG_SAVE_AUDIO=1 keeps the last 5 utterances as WAV files in
.cache/debug-audio/ (gitignored). Off by default, never for production; with the switch off, starting the server
deletes the folder."""

from __future__ import annotations

import os
import shutil
import time

from verity import production
from verity.db import PROJECT_ROOT
from verity.voice.audio import wav_bytes

DIR = PROJECT_ROOT / ".cache" / "debug-audio"
KEEP = 5


def enabled() -> bool:
    return os.environ.get("VOICE_DEBUG_SAVE_AUDIO") == "1" and not production.is_production()


def on_startup() -> None:
    if not enabled():
        shutil.rmtree(DIR, ignore_errors=True)


def save(pcm: bytes, rate: int = 16000) -> None:
    if not enabled() or not pcm:
        return
    DIR.mkdir(parents=True, exist_ok=True)
    (DIR / f"{time.time_ns()}.wav").write_bytes(wav_bytes(pcm, rate))
    for old in sorted(DIR.glob("*.wav"))[:-KEEP]:
        old.unlink(missing_ok=True)

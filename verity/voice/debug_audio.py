"""Opt-in: hear exactly what the server hears. VOICE_DEBUG_SAVE_AUDIO=1 keeps the last 30 utterances as WAV files in
.cache/debug-audio/ (gitignored), and heard.jsonl next to them says what each was heard as. Off by default, never for production; with the switch off, starting the server
deletes the folder."""

from __future__ import annotations

import json
import os
import shutil
import time

from verity import production
from verity.db import PROJECT_ROOT
from verity.voice.audio import wav_bytes

DIR = PROJECT_ROOT / ".cache" / "debug-audio"
KEEP = 30


def enabled() -> bool:
    return os.environ.get("VOICE_DEBUG_SAVE_AUDIO") == "1" and not production.is_production()


def on_startup() -> None:
    if not enabled():
        shutil.rmtree(DIR, ignore_errors=True)


def save(pcm: bytes, rate: int = 16000, **heard) -> None:
    if not enabled() or not pcm:
        return
    DIR.mkdir(parents=True, exist_ok=True)
    name = f"{time.time_ns()}.wav"
    (DIR / name).write_bytes(wav_bytes(pcm, rate))
    with (DIR / "heard.jsonl").open("a") as f:
        f.write(json.dumps({"file": name} | heard, ensure_ascii=False) + "\n")
    for old in sorted(DIR.glob("*.wav"))[:-KEEP]:
        old.unlink(missing_ok=True)

"""Local speech to text: faster-whisper (WHISPER_MODEL), int8 on CPU. Models download to models/hf."""

from __future__ import annotations

import math
import os
import re
import time

import numpy as np

from verity.db import PROJECT_ROOT
from verity.voice.audio import pcm16_to_float, resample
from verity.voice.deepgram_live import Words

MODEL_DIR = PROJECT_ROOT / "models" / "hf"
DEFAULT_MODEL = "small.en"      # about 1.1 s an utterance on a laptop CPU, base.en 0.45 s (docs/v2/latency.md)


UNSURE = 0.3                    # below this average word probability the text is a guess
# Whisper fills noise with invented lines, often one phrase over and over.
_LOOP = re.compile(r"\b(\w+(?:\W+\w+){2,9}?)(?:\W+\1\b){1,}", re.I)


def invented(text: str) -> bool:
    m = _LOOP.search(text)
    return bool(m) and len(m[0]) >= 0.5 * len(text)


class WhisperSTT:
    def __init__(self, model: str | None = None, compute_type: str = "int8", cpu_threads: int = 4):
        from faster_whisper import WhisperModel   # heavy import, only when used

        model = model or os.environ.get("WHISPER_MODEL") or DEFAULT_MODEL
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        self.name = f"faster-whisper:{model}:{compute_type}"
        self.model = WhisperModel(model, device="cpu", compute_type=compute_type,
                                  cpu_threads=cpu_threads, download_root=str(MODEL_DIR))

    def transcribe(self, pcm: bytes, sample_rate: int = 16000, keyterms: tuple[str, ...] = ()) -> tuple[str, float]:
        t0 = time.perf_counter()
        audio = resample(pcm16_to_float(pcm), sample_rate, 16000)
        if len(audio) < 1600:          # under 0.1 s: nothing to transcribe
            return "", (time.perf_counter() - t0) * 1000
        segments, _ = self.model.transcribe(np.asarray(audio, dtype=np.float32), language="en",
                                            beam_size=1, vad_filter=True, condition_on_previous_text=False,
                                            hotwords=", ".join(keyterms) or None)
        kept = [s for s in segments if s.no_speech_prob < 0.6 or s.avg_logprob > -0.7]
        text = " ".join(s.text.strip() for s in kept).strip()
        sure = math.exp(sum(s.avg_logprob for s in kept) / len(kept)) if kept else None
        if text and (invented(text) or sure < UNSURE):
            text = ""                                # better to ask again than to act on it
        return Words.of(text, sure, "browser_pause"), (time.perf_counter() - t0) * 1000

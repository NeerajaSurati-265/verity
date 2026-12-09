"""Text to speech: Piper with the en_US-lessac-medium voice (models/piper)."""

from __future__ import annotations

import time
import warnings

from verity.db import PROJECT_ROOT

VOICE_DIR = PROJECT_ROOT / "models" / "piper"
DEFAULT_VOICE = "en_US-lessac-medium"


class PiperTTS:
    def __init__(self, voice: str = DEFAULT_VOICE):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            from piper import PiperVoice
        path = VOICE_DIR / f"{voice}.onnx"
        if not path.exists():
            raise FileNotFoundError(
                f"{path} missing. Run: python -m piper.download_voices {voice} --data-dir models/piper")
        self.name = f"piper:{voice}"
        self.voice = PiperVoice.load(str(path))
        self.sample_rate = self.voice.config.sample_rate

    def synthesize(self, text: str) -> tuple[bytes, int, float]:
        """16-bit mono PCM, its sample rate, and the time taken in ms."""
        t0 = time.perf_counter()
        pcm = b"".join(chunk.audio_int16_bytes for chunk in self.voice.synthesize(text))
        return pcm, self.sample_rate, (time.perf_counter() - t0) * 1000

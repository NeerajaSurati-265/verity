"""Text to speech: Piper voices from models/piper (default en_US-lessac-medium)."""

from __future__ import annotations

import threading
import time
import warnings

from verity.db import PROJECT_ROOT
from verity.manners import plain

VOICE_DIR = PROJECT_ROOT / "models" / "piper"
DEFAULT_VOICE = "en_US-lessac-medium"


_loaded: dict[str, object] = {}          # one copy of each voice file, however many characters speak with it
_load_lock = threading.Lock()


class PiperTTS:
    def __init__(self, voice: str = DEFAULT_VOICE, speaker: str = ""):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            from piper import PiperVoice
        path = VOICE_DIR / f"{voice}.onnx"
        if not path.exists():
            raise FileNotFoundError(
                f"{path} missing. Run: python -m piper.download_voices {voice} --data-dir models/piper")
        self.name = f"piper:{voice}" + (f"#{speaker}" if speaker else "")
        with _load_lock:
            if str(path) not in _loaded:
                _loaded[str(path)] = PiperVoice.load(str(path))
            self.voice = _loaded[str(path)]
        self._config = None
        if speaker:                            # one voice out of a multi-speaker model
            from piper import SynthesisConfig
            ids = self.voice.config.speaker_id_map
            if speaker not in ids:
                raise ValueError(f"{voice} has no speaker {speaker!r}")
            self._config = SynthesisConfig(speaker_id=ids[speaker])
        self.sample_rate = self.voice.config.sample_rate

    def synthesize(self, text: str) -> tuple[bytes, int, float]:
        """16-bit mono PCM, its sample rate, and the time taken in ms."""
        t0 = time.perf_counter()
        text = plain(text)                    # Piper would read <laugh> out
        pcm = b"".join(chunk.audio_int16_bytes for chunk in self.voice.synthesize(text, self._config))
        return pcm, self.sample_rate, (time.perf_counter() - t0) * 1000

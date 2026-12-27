"""Speech-to-text side by side on the recordings in models/test_wavs -> docs/v2/stt.json

    python -m scripts.compare_stt [--engines base.en,small.en,deepgram] [--indian]

Synthetic speech, so real voices will score lower. --indian also says the same lines with the local
Indian-accented voice (Piper l2arctic, speaker TNI). Whisper runs first, alone, so its times are clean.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import numpy as np

from scripts.voice_latency import word_accuracy
from verity.db import PROJECT_ROOT, load_dotenv
from verity.numwords import normalise_dates
from verity.verification import normalise_stt
from verity.voice.audio import pcm16_to_float, resample

WAVS = PROJECT_ROOT / "models" / "test_wavs"
OUT = PROJECT_ROOT / "docs" / "v2" / "stt.json"


def to16k(pcm: bytes, rate: int) -> bytes:
    return (np.clip(resample(pcm16_to_float(pcm), rate, 16000), -1, 1) * 32767).astype("<i2").tobytes()


def load(indian: bool) -> dict[str, list[tuple[str, bytes]]]:
    lines = json.loads((WAVS / "lines.json").read_text())["lines"]
    sets = {"american": []}
    for x in lines:
        with wave.open(str(WAVS / x["file"])) as w:
            sets["american"].append((x["text"], to16k(w.readframes(w.getnframes()), w.getframerate())))
    if indian:
        from verity.voice.providers import local_tts
        tts = local_tts("en_US-l2arctic-medium", "TNI")
        sets["indian"] = [(x["text"], to16k(*tts.synthesize(x["text"])[:2])) for x in lines]
    return sets


def canon(text: str) -> str:
    """Compare what was said, not how digits are written: "3 5 9 9" = "3599", "28th 19 79" = "28 1979"."""
    text = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", normalise_dates(normalise_stt(text)).lower())
    words = {w: d for d, w in enumerate("zero one two three four five six seven eight nine".split())}
    text = re.sub(r"\b(" + "|".join(words) + r")\b", lambda m: str(words[m[1]]), text)
    return re.sub(r"\b(\d)[ ,]+(?=\d\b)", r"\1", text)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engines", default="base.en,small.en,deepgram")
    ap.add_argument("--indian", action="store_true")
    a = ap.parse_args(argv)
    load_dotenv()
    from verity.voice.providers import DeepgramSTT
    from verity.voice.stt import WhisperSTT
    sets, report = load(a.indian), json.loads(OUT.read_text()) if OUT.exists() else {}
    report["measured"] = f"{datetime.now():%Y-%m-%d}"
    report["seconds_of_audio"] = {k: round(sum(len(p) for _, p in v) / 32000, 1) for k, v in sets.items()}
    for name in a.engines.split(","):
        stt = DeepgramSTT() if name == "deepgram" else WhisperSTT(name)
        if name != "deepgram":
            stt.transcribe(sets["american"][0][1])           # warm up
        for accent, items in sets.items():
            with ThreadPoolExecutor(4 if name == "deepgram" else 1) as pool:
                got = list(pool.map(lambda it: stt.transcribe(it[1]), items))
            acc = [word_accuracy(canon(ref), canon(h)) for (ref, _), (h, _) in zip(items, got)]
            ms = sorted(m for _, m in got)
            r = report.setdefault(stt.name, {})[accent] = {
                "accuracy": round(statistics.mean(acc), 3), "exact": sum(x == 1 for x in acc), "of": len(acc),
                "ms_median": round(statistics.median(ms)), "ms_max": round(ms[-1])}
            report.setdefault("heard", {}).setdefault(accent, {})[stt.name] = [h for h, _ in got]
            print(f"{stt.name:28} {accent:9} {r}")
            for (ref, _), (h, _), x in zip(items, got, acc):
                if x < 1:
                    print(f"    said {ref!r}\n    got  {h!r}")
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

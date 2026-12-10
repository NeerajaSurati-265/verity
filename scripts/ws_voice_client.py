"""Drive the browser voice WebSocket (/ws/voice) with WAV files, like the
microphone page does (one binary frame of 16 kHz mono PCM16 per utterance).

    uvicorn verity.app:app --host 127.0.0.1 --port 8000   # in another shell
    python -m scripts.ws_voice_client [--url ws://127.0.0.1:8000/ws/voice] [files...]

With no files it plays models/test_wavs/03.wav ("Has my return been filed?")
and 04.wav (last 4 + DOB) as the awaiting_docs demo caller, then hangs up.
It checks that every turn has a transcript, a reply and playable WAV audio.
Local test only; the audio is Piper speech (see scripts/make_test_wavs.py).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import sys
from pathlib import Path
from urllib.parse import quote

import websockets

from verity.db import PROJECT_ROOT
from verity.voice.audio import read_wav, resample, pcm16_to_float, float_to_pcm16

WAVS = PROJECT_ROOT / "models" / "test_wavs"


def pcm16k(path) -> bytes:
    pcm, rate = read_wav(path.read_bytes())
    if rate != 16000:
        pcm = float_to_pcm16(resample(pcm16_to_float(pcm), rate, 16000))
    return pcm


def check_turn(msg: dict) -> list[str]:
    problems = []
    if not msg.get("reply"):
        problems.append("empty reply")
    audio, rate = read_wav(base64.b64decode(msg.get("audio_wav_b64", "")))
    if not audio or rate <= 0:
        problems.append("no reply audio")
    return problems


async def run(url: str, files: list) -> int:
    failures = 0
    async with websockets.connect(url, max_size=2**24) as ws:
        hello = json.loads(await ws.recv())
        print(f"greeting: {hello['reply']!r} call_id={hello.get('call_id')}")
        failures += len(check_turn(hello))
        for f in files:
            await ws.send(pcm16k(f))
            msg = json.loads(await ws.recv())
            problems = check_turn(msg) + ([] if msg.get("transcript") else ["empty transcript"])
            failures += len(problems)
            print(f"{f.name}: heard {msg['transcript']!r}\n  reply {msg['reply']!r}\n"
                  f"  timings_ms {msg['timings_ms']} {'PROBLEMS ' + str(problems) if problems else 'ok'}")
            if msg.get("ended"):
                break
        await ws.send(json.dumps({"type": "hangup"}))
        while True:
            msg = json.loads(await ws.recv())
            if msg.get("type") == "ended":
                print(f"ended; summary: {msg['summary']!r}")
                break
    return failures


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:8000/ws/voice")
    ap.add_argument("--caller", default=None, help="caller number (default: from lines.json)")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()
    caller = a.caller or json.loads((WAVS / "lines.json").read_text())["phone"]
    files = [Path(f) for f in a.files] or [WAVS / "03.wav", WAVS / "04.wav"]
    failures = asyncio.run(run(f"{a.url}?caller={quote(caller)}", files))
    print("PASS" if failures == 0 else f"FAIL ({failures} problems)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()

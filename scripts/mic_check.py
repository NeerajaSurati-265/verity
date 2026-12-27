"""Real-microphone problems, reproduced: recorded clips played as Chromium's microphone through the real page.

    python -m scripts.mic_check --label before [--engines local,deepgram] [--only background,echo]   # needs `npm run build`

The clips are made with the local Piper voices: other people talking in the room, the character's own voice coming back,
the caller interrupting, the caller with others talking, and a date of birth said with a pause. The language model is
a fake, the database is the browser tests' own. Results: docs/v2/mic-check.json (one block per label).

Not covered: a real loudspeaker and microphone, so nothing here shows how well a browser removes echo.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import numpy as np

from verity.db import PROJECT_ROOT, load_dotenv
from verity.voice.audio import pcm16_to_float, resample, wav_bytes

OUT = PROJECT_ROOT / "docs" / "v2" / "mic-check.json"
WORK = PROJECT_ROOT / ".cache" / "mic-check"
RATE = 48000
PORTS = {"local": 8766, "deepgram": 8767}
ASK = "tell me about the kitchen"
REPLY = ("Oh, the kitchen is my favourite part of this place, hon. We stretch every dough by hand in the morning, and the sauce simmers "
         "slowly until the whole street can smell it. The oven came all the way from Brooklyn, and it has never let us down. "
         "Our cooks sing while they work, and somehow the crust always comes out better on the loud days.")
CHATTER = ["Did you see the match last night, I could not believe the way it ended.", "Yes, and then we had to walk home because the last train had gone.",
           "My sister is visiting next week, so we should clean the whole house.", "Put the kettle on, will you, and close that window please.",
           "I told him the meeting had moved, but he never reads his messages.", "We could go to the market in the morning and then see a film."]


def say(text: str, voice: str, speaker: str = "") -> np.ndarray:
    from verity.voice.providers import local_tts
    pcm, rate, _ = local_tts(voice, speaker).synthesize(text)
    x = resample(pcm16_to_float(pcm), rate, RATE)
    return x / (np.sqrt(np.mean(x[np.abs(x) > 0.01] ** 2)) + 1e-9) * 0.1          # the same loudness for every voice


def room(x: np.ndarray, db: float) -> np.ndarray:
    """From across the room: quieter, with an echo of the walls."""
    rng = np.random.default_rng(7)
    n = int(0.35 * RATE)
    tail = rng.normal(size=n) * np.exp(-np.arange(n) / (0.07 * RATE)) * 0.03
    tail[0] = 1.0
    size = len(x) + n
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(tail, size), size)[:len(x)]
    return y * 10 ** (db / 20)


def clip(seconds: float, parts: list[tuple[float, np.ndarray]]) -> np.ndarray:
    x = np.random.default_rng(1).normal(size=int(seconds * RATE)) * 0.0008           # a quiet room
    for at, p in parts:
        i = int(at * RATE)
        p = p[:len(x) - i]
        x[i:i + len(p)] += p
    return x


def chatter(start: float, end: float, db: float) -> list[tuple[float, np.ndarray]]:
    out, t, i = [], start, 0
    while t < end:
        x = room(say(CHATTER[i % len(CHATTER)], *(("en_GB-alan-medium",) if i % 2 else ("en_GB-vctk-medium", "p326"))), db)
        out.append((t, x))
        t += len(x) / RATE + 0.4
        i += 1
    return out


def scenarios() -> dict[str, dict]:
    me = lambda t: say(t, "en_US-l2arctic-medium", "TNI")
    ask, order, birth, date = (me("How much is a large pepperoni?"), me("Sorry, please stop. I want to order garlic knots."),
                               me("My date of birth is"), me("third of August nineteen eighty eight"))
    typed = dict(type_at=11, text=ASK)
    secs = lambda x: len(x) / RATE
    return {
        "background, distant (-24 dB)": dict(seconds=32, parts=chatter(1, 31, -24), **typed),
        "background, same room (-15 dB)": dict(seconds=32, parts=chatter(1, 31, -15), **typed),
        "echo of the character": dict(seconds=32, parts=[(11.6, room(say(REPLY, "en_US-amy-medium"), -10))], **typed),
        "caller interrupts": dict(seconds=28, parts=[(15.5, order)], speech=[(15.5, 15.5 + secs(order))], **typed),
        "caller, others talking (-15 dB)": dict(seconds=26, parts=chatter(1, 25, -15) + [(12, ask)], speech=[(12, 12 + secs(ask))]),
        "caller, then others talking (-15 dB)": dict(seconds=32, parts=[(11, ask)] + chatter(15, 31, -15), type_at=16, text=ASK),
        "date of birth with a pause": dict(seconds=26, parts=[(12, birth), (12 + secs(birth) + 0.9, date)],
                                           speech=[(12, 12 + secs(birth) + 0.9 + secs(date))]),
    }


def serve(engine: str) -> subprocess.Popen:
    (WORK / "llm.json").write_text(json.dumps({"kitchen": [REPLY], "pepperoni": ["Coming right up, hon."]}))
    env = os.environ | {"POSTGRES_DB": "verity_e2e", "DEMO_CALLERS_FILE": ".cache/e2e_callers.json", "VERITY_CLOCK": "seed", "LLM_PROVIDER": "fake",
                        "FAKE_LLM_SCRIPT": str(WORK / "llm.json"), "VOICE_TTS": "local", "VOICE_STT": engine, "VOICE_DEBUG_LOG": "1", "VOICE_DEBUG_LOG_FILE": str(WORK / f"log-{engine}.jsonl"),
                        "DEMO_CALLS_PER_HOUR": "500", "DEMO_TURNS_PER_MINUTE": "500", "PYTHONPATH": ""}
    (WORK / f"log-{engine}.jsonl").unlink(missing_ok=True)
    p = subprocess.Popen([str(PROJECT_ROOT / ".venv/bin/uvicorn"), "verity.app:app", "--host", "127.0.0.1", "--port", str(PORTS[engine])],
                         env=env, cwd=PROJECT_ROOT, stdout=(WORK / f"server-{engine}.log").open("w"), stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORTS[engine]}/api/characters", timeout=1)
            time.sleep(8)                      # voices and Whisper are still loading
            return p
        except OSError:
            time.sleep(0.5)
    p.terminate()
    raise SystemExit(f"the server did not start: {WORK}/server-{engine}.log")


def seconds_of(at: str) -> float:
    h, m, x = at.split(":")
    return int(h) * 3600 + int(m) * 60 + float(x)


def measure(rows: list[dict], sc: dict, mic: float) -> dict:
    typed = sc.get("text")
    stops = [r for r in rows if r["event"] == "interrupted" and r.get("trigger") != "typed"]
    turns = [(round(seconds_of(r["at"]) - mic, 1), r["text"]) for r in rows if r["event"] == "turn" and r["text"] != typed]
    out = {"stops": [{"at": round(seconds_of(r["at"]) - mic, 1), "trigger": r["trigger"], "ms_in": r.get("ms_in"), "text": r.get("text")} for r in stops],
           "turns": [f"{t} s: {x}" for t, x in turns]}
    if sc.get("speech"):
        begin, end = sc["speech"][0]
        after = [t for t, _ in turns if t >= end - 0.5]
        out["caller_stops_to_turn_s"] = round(after[0] - end, 2) if after else None
        cut = [s["at"] for s in out["stops"] if s["at"] >= begin]
        if typed:
            out["caller_starts_to_silence_s"] = round(cut[0] - begin, 2) if cut else None
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--label", required=True)
    ap.add_argument("--engines", default="local,deepgram")
    ap.add_argument("--only", default="", help="comma-separated beginnings of scenario names")
    a = ap.parse_args(argv)
    load_dotenv()
    WORK.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(PROJECT_ROOT / ".venv/bin/python"), "-m", "scripts.e2e_db"], check=True, cwd=PROJECT_ROOT, stdout=subprocess.DEVNULL,
                   env=os.environ | {"POSTGRES_DB": "verity_e2e", "DEMO_CALLERS_FILE": ".cache/e2e_callers.json", "PYTHONPATH": ""})
    todo = {k: v for k, v in scenarios().items() if not a.only or any(k.startswith(x) for x in a.only.split(","))}
    report = json.loads(OUT.read_text()) if OUT.exists() else {}
    block = report.setdefault(a.label, {})
    block["measured"] = f"{datetime.now():%Y-%m-%d %H:%M}"
    engines = a.engines.split(",")
    for i, sc in enumerate(todo.values()):
        x = clip(sc["seconds"], sc["parts"])
        (WORK / f"clip{i}.wav").write_bytes(wav_bytes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes(), RATE))

    def one(job):
        engine, i, name, sc = job
        cmd = ["node", "scripts/mic_check.mjs", f"http://127.0.0.1:{PORTS[engine]}", str(WORK / f"clip{i}.wav"), str(sc["seconds"])]
        said = subprocess.run(cmd + ([str(sc["type_at"]), sc["text"]] if "text" in sc else []), check=True, cwd=PROJECT_ROOT / "web",
                              capture_output=True, text=True).stdout.split()
        call, mic = said[said.index("call") + 1], datetime.fromtimestamp(float(said[said.index("mic") + 1]))
        time.sleep(2.5)
        rows = [r for x in (WORK / f"log-{engine}.jsonl").read_text().splitlines() if (r := json.loads(x))["call"] == call[-6:]]
        (WORK / f"{a.label}-{engine}-{i}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
        return engine, name, measure(rows, sc, mic.hour * 3600 + mic.minute * 60 + mic.second + mic.microsecond / 1e6)
    servers = []
    try:
        with ThreadPoolExecutor(2) as pool:
            servers += pool.map(serve, engines)
        # Three calls at a time per server: they only wait for real time. Whisper's own speed is measured by bench_voice, not here.
        with ThreadPoolExecutor(3 * len(engines) if "local" in engines else 7) as pool:
            for engine, name, r in pool.map(one, [(e, i, n, s) for i, (n, s) in enumerate(todo.items()) for e in engines]):
                block.setdefault(engine, {})[name] = r
                print(f"\n[{a.label}] {engine} | {name}\n  stops: {len(r['stops'])} {r['stops']}\n  turns: {r['turns']}\n  "
                      f"{ {k: v for k, v in r.items() if k not in ('stops', 'turns')} }", flush=True)
    finally:
        for p in servers:
            p.terminate()
        for p in servers:
            p.wait(20)
    OUT.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

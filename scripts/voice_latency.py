"""Measure voice latency: STT, agent (classifier + LLM + tools + guard), TTS, total.

    python -m scripts.make_test_wavs && python -m scripts.voice_latency [--runs 2]

Runs the test utterances as one call per run through the real pipeline
(faster-whisper base.en int8, Ollama, Piper) against the dev database, and
writes evals/results/voice-latency.md.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import time
from datetime import datetime

from verity.agent import Agent
from verity.db import PROJECT_ROOT, connect_agent
from verity.llm import default_provider
from verity.seed import REFERENCE_NOW
from verity.voice.audio import read_wav
from verity.voice.pipeline import VoicePipeline
from verity.voice.stt import WhisperSTT
from verity.voice.tts import PiperTTS

WAVS = PROJECT_ROOT / "models" / "test_wavs"
OUT = PROJECT_ROOT / "evals" / "results" / "voice-latency.md"


def pct(xs, p):
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))] if s else 0.0


def words(s):
    return re.findall(r"[a-z0-9]+", s.lower())


def word_accuracy(ref, hyp):
    """1 - word error rate (Levenshtein over words), floored at 0."""
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return max(0.0, 1 - d[len(h)] / max(1, len(r)))


def machine_spec() -> str:
    """CPU model, logical cores and RAM (Linux /proc), for the report."""
    import os
    cpu = platform.processor() or platform.machine()
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
        kb = next(int(l.split()[1]) for l in open("/proc/meminfo") if l.startswith("MemTotal"))
        return f"{cpu}, {os.cpu_count()} logical cores, {kb / 1024 / 1024:.0f} GB RAM, CPU only (no GPU)"
    except (OSError, StopIteration, ValueError):
        return f"{cpu}, CPU only (no GPU)"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2)
    args = ap.parse_args()
    meta = json.loads((WAVS / "lines.json").read_text())
    t0 = time.perf_counter()
    stt, tts = WhisperSTT(), PiperTTS()
    load_s = time.perf_counter() - t0
    provider = default_provider()
    provider.chat([{"role": "user", "content": "hi"}])       # warm the model
    rows = []
    with connect_agent(autocommit=True) as conn:
        firm = conn.execute("SELECT id FROM firms ORDER BY id LIMIT 1").fetchone()[0]
        for run in range(args.runs):
            agent = Agent(conn, firm, meta["phone"], provider, lambda: REFERENCE_NOW)
            pipe = VoicePipeline(agent, stt, tts)
            pipe.greeting()
            for item in meta["lines"]:
                pcm, rate = read_wav((WAVS / item["file"]).read_bytes())
                turn = pipe.handle_audio(pcm, rate)
                rows.append({"run": run, "said": item["text"], "heard": turn.transcript, "reply": turn.reply,
                             "acc": word_accuracy(item["text"], turn.transcript),
                             "audio_s": len(pcm) / 2 / rate, **turn.timings_ms})
                if turn.ended:
                    break
            agent.close(summarize=False)
    lines = [f"# Voice latency ({datetime.now():%Y-%m-%d %H:%M})", "",
             f"- Machine: {machine_spec()}; "
             f"STT `{stt.name}`, LLM `{provider.name}`, TTS `{tts.name}`",
             f"- {len(rows)} turns ({args.runs} calls of {len(meta['lines'])} utterances); "
             f"model load time {load_s:.1f} s (once, not counted)",
             "- Input audio is synthetic speech from Piper resampled to 16 kHz, so recognition here is "
             "easier than on a real phone line.", "",
             "| stage | p50 (s) | p95 (s) | max (s) |", "|---|---|---|---|"]
    for k in ("stt", "agent", "tts", "total"):
        xs = [r[k] / 1000 for r in rows]
        lines.append(f"| {k} | {pct(xs, 50):.2f} | {pct(xs, 95):.2f} | {max(xs):.2f} |")
    acc = sum(r["acc"] for r in rows) / len(rows)
    lines += ["", f"Mean word accuracy of the transcripts (1 - WER): {acc:.1%}", "",
              "| run | caller said | Whisper heard | agent | total (s) |", "|---|---|---|---|---|"]
    for r in rows:
        esc = lambda s: " ".join(s.split()).replace("|", "\\|")  # noqa: E731
        lines.append(f"| {r['run']} | {esc(r['said'])} | {esc(r['heard'])} | {esc(r['reply'])[:110]} | "
                     f"{r['total'] / 1000:.1f} |")
    lines += ["", "Reading: the agent stage (LLM on CPU) dominates. A phone deployment would need a GPU or a "
              "hosted model under a zero-retention agreement, plus streaming TTS, to get near "
              "conversational latency.", ""]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines))
    print(f"wrote {OUT.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

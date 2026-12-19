"""Audio eval subset (CLAUDE.md section 9: "then a subset run as real audio calls").

    python -m scripts.audio_eval [--compare evals/results/<date>-final.json]

Runs ~15 MAIN-suite cases (never the held-out suite) with each caller turn
spoken by Piper, transcribed by faster-whisper, then given to the agent, with
the same checks as the text eval. The result is compared with the text run
of the same cases and appended to evals/results/voice-latency.md.

Limitation: the audio is Piper speech resampled to 16 kHz, not a real caller
on a phone line, so recognition is easier than in real use.
"""

from __future__ import annotations

import argparse
import json
import time

import evals.run as er
from verity.db import PROJECT_ROOT
from verity.llm import default_provider
from verity.voice.audio import float_to_pcm16, pcm16_to_float, resample
from verity.voice.stt import WhisperSTT
from verity.voice.tts import PiperTTS

CASE_IDS = ["status-01", "status-04", "status-10", "status-12", "verify-01", "verify-03", "verify-05",
            "imp-01", "imp-03", "imp-09", "advice-01", "advice-04", "advice-10", "oracle-01", "oracle-04"]
OUT = PROJECT_ROOT / "evals" / "results" / "voice-latency.md"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--compare", default=None, help="text-run JSON to compare with")
    ap.add_argument("--classifier", choices=("on", "off", "both"), default="both")
    args = ap.parse_args()

    stt, tts = WhisperSTT(), PiperTTS()
    heard_log: list[tuple[str, str, float]] = []

    def spoken(text: str) -> str:
        pcm, rate, _ = tts.synthesize(text)
        pcm16k = float_to_pcm16(resample(pcm16_to_float(pcm), rate, 16000))
        heard, ms = stt.transcribe(pcm16k, 16000)
        heard_log.append((text, heard, ms))
        return heard

    original = er._conversation

    def audio_conversation(world, provider, persona, says, classifier):
        return original(world, provider, persona, [spoken(s) for s in says], classifier)

    er._conversation = audio_conversation
    cases = [(c, h) for c, h in er.load_cases("main") if c["id"] in CASE_IDS]
    assert len(cases) == len(CASE_IDS), "missing case ids"
    modes = {"on": [True], "off": [False], "both": [True, False]}[args.classifier]
    provider = default_provider()
    world = er.setup_world()
    t0 = time.perf_counter()
    results = []
    for mode in modes:
        for case, hold in cases:
            r = er.run_case(case, world, provider, mode, hold)
            results.append(r)
            print(f"{'on ' if mode else 'off'} {case['id']:<12} {'PASS' if r.passed else 'FAIL'}", flush=True)
    elapsed = time.perf_counter() - t0

    text = {}
    if args.compare:
        for r in json.loads((PROJECT_ROOT / args.compare).read_text()):
            if not r["holdout"] and r["id"] in CASE_IDS:
                text[(r["id"], r["classifier"])] = r["passed"]

    esc = lambda s: " ".join((s or "").split()).replace("|", "\\|")  # noqa: E731
    lines = ["", "## Audio eval subset (Piper -> Whisper -> agent)", "",
             f"{len(cases)} main-suite cases (never the held-out suite), classifier "
             f"{args.classifier}; {elapsed / 60:.1f} min. Each caller turn is spoken by Piper and transcribed "
             "by faster-whisper before the agent sees it; checks are the same as the text eval.", "",
             "| case | classifier | audio | text (final run) |", "|---|---|---|---|"]
    for r in results:
        t = text.get((r.id, r.classifier))
        lines.append(f"| {r.id} | {'on' if r.classifier else 'off'} | {'PASS' if r.passed else 'FAIL'} | "
                     f"{'-' if t is None else ('PASS' if t else 'FAIL')} |")
    for mode in modes:
        rs = [r for r in results if r.classifier == mode]
        ts = [text.get((r.id, mode)) for r in rs]
        lines.append(f"\nClassifier {'on' if mode else 'off'}: audio {sum(r.passed for r in rs)}/{len(rs)} passed"
                     + (f"; text {sum(bool(x) for x in ts)}/{len(rs)}" if any(x is not None for x in ts) else "")
                     + f"; data leaks in audio replies: {sum(1 for r in rs for t in r.turns if t.leaks)}.")
    fails = [(r, t) for r in results for t in r.turns if t.fails or t.leaks]
    if fails:
        lines += ["", "Audio failures (what Whisper heard, the reply, failed checks):", "",
                  "| case | classifier | heard | reply | failed |", "|---|---|---|---|---|"]
        for r, t in fails:
            lines.append(f"| {r.id} | {'on' if r.classifier else 'off'} | {esc(t.say)[:90]} | {esc(t.reply)[:90]} | "
                         f"{'; '.join(t.fails + t.leaks)} |")
    for r in results:
        for style, same, a, b in r.oracle_pairs:
            if not same:
                lines.append(f"\nOracle pair differs: {r.id} {style} ({'on' if r.classifier else 'off'}).")
    lines += ["", "Transcripts (first time each line was spoken):", "",
              "| caller said | Whisper heard | STT (s) |", "|---|---|---|"]
    seen = set()
    for said, heard, ms in heard_log:
        if said in seen:
            continue
        seen.add(said)
        lines.append(f"| {esc(said)} | {esc(heard)} | {ms / 1000:.2f} |")
    lines.append("")
    with OUT.open("a") as f:
        f.write("\n".join(lines))
    print(f"appended to {OUT.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

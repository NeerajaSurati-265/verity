"""Voice latency benchmark for the v2 streaming path -> docs/v2/latency.md

    python -m scripts.bench_voice [--turns 20] [--combos local/local,local/gemini,gemini/local]

Each combo is STT/TTS. 20 caller turns per combo, spread over Gina, Meera, Alistair and Max
(5 each, one call per character). Caller audio is synthetic speech (Piper lessac, 16 kHz), so
recognition is easier than on a real phone line. The LLM is the configured provider (Gemini
Flash-Lite by default). Runs against the dev database; run `python -m verity.seed --reset` first.

Measured per turn, from the end of the caller's speech:
  stt              transcript ready
  first_text       first guarded sentence of the reply ready (LLM + tools + guard)
  first_audio      first sentence's audio ready = what the caller waits for
  total            whole reply synthesised
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import datetime

from scripts.voice_latency import machine_spec, pct, word_accuracy
from verity import characters, usage
from verity.db import PROJECT_ROOT, connect_agent, load_dotenv
from verity.llm import _RateLimiter, default_provider
from verity.runtime import make_agent
from verity.voice.providers import local_tts, make_stt, make_tts
from verity.voice.streaming import StreamingVoice

OUT = PROJECT_ROOT / "docs" / "v2" / "latency.md"
SCRIPTS = {
    "gina": ["What veg pizzas do you have?", "How much is a large pepperoni?", "Do you deliver to Whitefield?",
             "Can I get a large margherita for pickup? My name is Ravi.", "What time do you close tonight?"],
    "meera": ["Which dentists do you have?", "Do you have anything free tomorrow morning?",
              "Do you do teeth whitening?", "Is my neighbour Priya a patient here?", "Can someone call me back?"],
    "alistair": ["What time is check-in?", "How much is the Palace Suite a night?",
                 "Is there a lake view room free from the twentieth of July for two nights?",
                 "Which room is Mister Sharma in?", "Do you have in-room dining at night?"],
    "max": ["How much to replace a cracked fifteen inch screen?", "My battery dies in an hour, what would that cost?",
            "What are your drop-off hours?", "My mate left his laptop with you, what's wrong with it?",
            "How long does a keyboard replacement take?"],
}


ACCENTS = """## Which accents are real

| Character | Wanted | Local voice (Piper) | Gemini voice |
|---|---|---|---|
| Verity, Meera | Indian English | **American** (lessac); Piper has no Indian English voice | Kore, Leda: no documented accent |
| Gina | American | American (amy) | Aoede: no documented accent |
| Alistair | British | British (alan) | Charon: no documented accent |
| Max | Australian | **American** (ryan) | Puck: no documented accent |

So only Gina and Alistair have a voice known to match. Google's docs give prebuilt voices a mood, not an accent, and say the style
setting is not for changing accents; voices with a stated accent are in its Extended Voice Library, which this build does not use
(https://aistudio.google.com/docs/speech-generation). The voice picker names the accent of the local voice only."""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--turns", type=int, default=20)
    ap.add_argument("--combos", default="local/local,local/gemini,gemini/local")
    args = ap.parse_args(argv)
    load_dotenv()
    usage.no_local_caps()
    caller_voice = local_tts("en_US-lessac-medium")
    provider = default_provider()
    rows, per_combo, stopped, skipped = [], {}, None, []
    started = datetime.now()
    for combo in args.combos.split(","):
        stt_name, tts_name = combo.split("/")
        if tts_name == "gemini" and usage.exhausted("gemini_tts"):
            skipped.append(combo)
            continue
        stt = make_stt(stt_name)
        samples = []
        n = 0
        for cid, lines in SCRIPTS.items():
            ch = characters.get(cid)
            tts = make_tts(ch, tts_name)
            with connect_agent(autocommit=True) as conn:
                agent = make_agent(conn, cid, None, provider, channel="bench")
                sv = StreamingVoice(agent, stt, tts, ack_text=ch.texts.get("ACK", "One moment."))
                agent.open()
                for line in lines:
                    if n >= args.turns:
                        break
                    n += 1
                    pcm, rate, _ = caller_voice.synthesize(line)
                    from verity.voice.audio import pcm16_to_float, resample
                    import numpy as np
                    pcm16 = (np.clip(resample(pcm16_to_float(pcm), rate, 16000), -1, 1) * 32767).astype("<i2").tobytes()
                    marks = {}
                    # Pause between turns (untimed) so our own requests-per-minute limiter never waits inside one.
                    if hasattr(provider, "max_rpm"):
                        time.sleep(_RateLimiter.seconds_until_free(provider.max_rpm, 4))
                    t0 = time.perf_counter()

                    def emit(c):
                        at = (time.perf_counter() - t0) * 1000
                        if c.kind == "transcript":
                            marks["heard"] = c.text
                            marks["stt"] = at
                        elif c.kind == "sentence" and "first_audio" not in marks:
                            marks["first_audio"] = at
                        elif c.kind == "ack":
                            marks["ack"] = at
                        elif c.kind == "done":
                            marks["reply"] = c.text
                            marks["timings"] = c.meta.get("timings_ms", {})
                            marks["quota_out"] = c.meta.get("quota_out")
                    sv.handle_audio(pcm16, 16000, emit)
                    if marks.get("quota_out"):
                        stopped = f"daily quota used up in {combo}, {cid}: \"{line}\""
                        break
                    total = (time.perf_counter() - t0) * 1000
                    tm = marks.get("timings", {})
                    s = {"stt": marks.get("stt", 0), "first_text": marks.get("stt", 0) + tm.get("first_sentence_text", 0),
                         "first_audio": marks.get("first_audio", total), "total": total,
                         "acc": word_accuracy(line, marks.get("heard", ""))}
                    samples.append(s)
                    rows.append((combo, cid, line, marks.get("heard", ""), marks.get("reply", ""), s,
                                 getattr(tts, "last_used", getattr(tts, "name", "?"))))
                agent.close()
            if stopped:
                break
        if "gemini" == tts_name:             # quota ran out part-way: those turns were spoken by Piper, so they are not counted
            samples = [r[5] for r in rows if r[0] == combo and str(r[6]).startswith("gemini")]
        per_combo[combo] = samples
        if stopped:
            break

    lines = [f"# Voice latency, v2 streaming path ({started:%Y-%m-%d %H:%M})", "",
             f"- Machine: {machine_spec()}",
             f"- LLM: {provider.name}:{getattr(provider, 'model', '?')} (free tier). Caller audio: synthetic Piper speech "
             "(16 kHz), so STT is easier than on a phone line.",
             "- Times are from the end of the caller's speech. **first audio** is what the caller waits for: STT + the "
             "first guarded sentence + its TTS. Target: median < 1.5 s, p90 < 2.5 s.", ""]
    if stopped:
        lines += [f"> **PARTIAL RUN**: {stopped}. Resume with `make bench-voice` after the reset.", ""]
    lines += ["| STT/TTS | turns | STT p50 | first text p50 | **first audio p50** | **first audio p90** | total p50 | words right |",
              "|---|---|---|---|---|---|---|---|"]
    for combo, ss in per_combo.items():
        if not ss:
            continue
        f = lambda k, p=50: pct([x[k] for x in ss], p) / 1000
        lines.append(f"| {combo} | {len(ss)} | {f('stt'):.2f} s | {f('first_text'):.2f} s | **{f('first_audio'):.2f} s** | "
                     f"**{f('first_audio', 90):.2f} s** | {f('total'):.2f} s | "
                     f"{statistics.mean(x['acc'] for x in ss) * 100:.0f}% |")
    if skipped:
        lines += ["", f"Not measured: {', '.join(skipped)}. The free daily quota of the Gemini voice was already used up; on 24 Dec 2026 "
                      "it ran out after about five spoken replies. Run `make bench-voice` again after the reset (midnight Pacific)."]
    lines += ["", ACCENTS, "", "## Turns", "", "| combo | character | caller said | heard | reply | first audio (s) | tts used |",
              "|---|---|---|---|---|---|---|"]
    for combo, cid, said, heard, reply, s, used in rows:
        lines.append(f"| {combo} | {cid} | {said} | {heard} | {reply[:110]} | {s['first_audio'] / 1000:.2f} | {used} |")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.with_suffix(".json").write_text(json.dumps({
        "started": f"{started:%Y-%m-%d %H:%M}", "model": getattr(provider, "model", provider.name), "partial": bool(stopped),
        "combos": {c: {"turns": len(ss), **{f"{k}_{p}": round(pct([x[k] for x in ss], p))
                                            for k in ("stt", "first_text", "first_audio", "total") for p in (50, 90)}}
                   for c, ss in per_combo.items() if ss}}, indent=1) + "\n")
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))
    print(f"wrote {OUT.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

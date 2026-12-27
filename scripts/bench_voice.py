"""Voice latency benchmark for the v2 streaming path -> docs/v2/latency.md

    python -m scripts.bench_voice [--turns 20] [--combos deepgram/local,local/local,deepgram/gemini]

Each combo is STT/TTS. 20 caller turns per combo, spread over Gina, Meera, Alistair and Max
(5 each, one call per character). Caller audio is synthetic speech (Piper lessac, 16 kHz), so
recognition is easier than on a real phone line. The LLM is the configured provider (Gemini
Flash-Lite by default). Runs against the dev database; run `python -m verity.seed --reset` first.

The audio is played in real time through the same listener as a call. Measured per turn, from the moment the
caller stops talking, so the pause that ends a turn counts: 0.7 s of quiet found by the browser, or Deepgram's
own end-of-speech signal when that comes first:
  stt              transcript ready
  first_text       first guarded sentence of the reply ready (LLM + tools + guard)
  first_audio      first sentence's audio ready = what the caller waits for
  total            whole reply synthesised
"""

from __future__ import annotations

import argparse
import json
import queue
import statistics
import time
from datetime import datetime
from pathlib import Path

from scripts.voice_latency import machine_spec, pct, word_accuracy
from verity import characters, usage
from verity.db import PROJECT_ROOT, connect_agent, load_dotenv
from verity.llm import _RateLimiter, default_provider
from verity.runtime import make_agent
from verity.voice.listen import Listener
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

| Character | Wanted | Local voice (Piper) | Gemini voice | Library voice |
|---|---|---|---|---|
| Verity | Indian English | l2arctic, speaker TNI (first language Hindi) | en-in-csagent-5, a library voice | in use; Google states "Indian English" |
| Meera | Indian English | l2arctic, speaker SVBI (first language Hindi) | en-in-assistant-2, a library voice (also her Hindi) | in use; Google states "Indian English", "speaks Hinglish" |
| Meera, in Hindi | Hindi | hi_IN-priyamvada-medium, a Hindi voice | en-in-assistant-2 | the same voice |
| Gina | American | amy | Aoede, "New York American accent" | en-us-concierge-6 (East Coast) |
| Alistair | British | alan | Charon, "formal British English accent" | en-gb-assistant-4 (Winchester) |
| Max | Australian | vctk, speaker p326 (Australian, not confirmed) | Puck, "Australian English accent" | en-au-techagent-4 (Sydney) |

- **Truly Indian English:** Gemini's `en-in-*` library voices, because Google states that accent for them. Verity and Meera use them.
- **Close:** the local l2arctic voices. They are recordings of Hindi speakers speaking English, not made as "Indian English" voices.
  Piper has no Indian English voice (all 190 voices in its list were checked on 2026-12-26). It does have Hindi voices.
- **Not Indian:** Gemini's prebuilt voices (Kore, Leda and the rest) have no stated accent; a style prompt only asks for one.
- **Sarvam:** not added, because there is no `SARVAM_API_KEY` here.
- **Local:** the L2-ARCTIC page lists TNI and SVBI as female Hindi speakers. VCTK's speaker table could not be opened to confirm p326.
- **Gemini style:** Google says to take a lasting accent from a library voice and not from the style, so a style accent may be weak or
  drift. Nobody has judged any of these voices by ear yet: run `make voice-samples` and listen.
- **Library:** Google states these accents. To use one, put its id in `voice` under `gemini` in the character's YAML.
- Docs: https://aistudio.google.com/docs/speech-generation"""


FRAME = 640                       # 20 ms of 16 kHz PCM16
BROWSER_PAUSE_S = 0.7             # DEFAULT_VAD.endMs in web/src/lib/vad.ts


def hear(stt, pcm: bytes) -> tuple[str, object, float, str | None]:
    """Play one utterance in real time. Returns (kind, words or audio, when the caller stopped, fallback reason)."""
    turns: queue.Queue = queue.Queue()
    ln = LISTENERS.get(id(stt))
    if ln is None:
        ln = LISTENERS[id(stt)] = Listener(getattr(stt, "live", None) or stt, None, None, lambda t: None,
                                           lambda r: stt.use_fallback() if hasattr(stt, "use_fallback") else None)
        ln.connect()
    ln.on_text, ln.on_audio = lambda t: turns.put(("text", t)), lambda p: turns.put(("audio", p))
    ln.start()
    begin = time.perf_counter()
    quiet = b"\0" * FRAME
    frames = [pcm[i:i + FRAME] for i in range(0, len(pcm), FRAME)]
    for i, f in enumerate(frames + [quiet] * round(BROWSER_PAUSE_S / 0.02)):
        time.sleep(max(0.0, begin + i * 0.02 - time.perf_counter()))
        ln.feed(f)
        if i >= len(frames) and not turns.empty():
            break
    stopped_talking = begin + len(frames) * 0.02
    ln.end()
    kind, value = turns.get(timeout=15)
    return kind, value, stopped_talking, ln.fallback


LISTENERS: dict[int, Listener] = {}
STTS: list = []                   # kept alive: LISTENERS goes by id


def trim(pcm: bytes) -> bytes:
    """Piper ends with some silence; the caller has stopped talking before it."""
    import numpy as np
    loud = np.nonzero(np.abs(np.frombuffer(pcm, "<i2").astype(int)) > 300)[0]
    return pcm[:(int(loud[-1]) + 1) * 2] if len(loud) else pcm


STAGES = [("stt", "caller stops -> words ready"), ("code", "checks in code before the model"), ("queue", "our own requests-per-minute wait"),
          ("llm_first_token", "model request -> first token (all rounds)"), ("tools", "tools"),
          ("llm_first_sentence", "first token -> first whole sentence"), ("guard", "output guard"), ("tts_first", "speech for the first sentence")]


def stage_medians(samples: list[dict]) -> dict:
    """Median ms per stage over the turns that asked the model; a refusal from code has no model stages."""
    ss = [s for s in samples if s["stages"].get("rounds")]
    if not ss:
        return {}
    out = {k: round(statistics.median(s["stages"].get(k, s.get(k) or 0) for s in ss)) for k, _ in STAGES}
    return out | {"first_audio": round(statistics.median(s["first_audio"] for s in ss)), "turns": len(ss),
                  "rounds": round(statistics.mean(s["stages"]["rounds"] for s in ss), 2)}


def stage_section(after: dict | None) -> list[str]:
    """Where the wait goes, now and before the 26 Dec changes (docs/v2/latency-before.json: the same afternoon, 8 turns)."""
    f = PROJECT_ROOT / "docs" / "v2" / "latency-before.json"
    if not after or not f.exists():
        return []
    b = json.loads(f.read_text())["deepgram/local"]
    return ["", "## Where the wait goes (deepgram/local, median ms, turns that asked the model)", "",
            f"| Stage | before ({b['turns']} turns) | now ({after['turns']} turns) |", "|---|---|---|",
            *[f"| {label} | {b[k]} | {after[k]} |" for k, label in STAGES],
            f"| **first audio** | **{b['first_audio']}** | **{after['first_audio']}** |", "",
            f"Medians of each stage do not add up exactly to the median of the whole. Model rounds per turn: {b['rounds']} before, {after['rounds']} now.",
            "", "What changed (26 Dec 2026):",
            "- Deepgram's end-of-speech pause became 300 ms (undone on 27 Dec, see above), and its EU endpoint is used, "
            "which is nearer to India than the global one. Dictated numbers, half sentences and a bare yes or no still wait for the longer pause.",
            "- The connection to Gemini stays open between turns and is opened during the greeting (about 40 ms a turn, 150 ms on the first).",
            "- The start of a long first sentence is played while the rest is synthesised (local voices), and voices are loaded when the server starts.",
            "- \"One moment\" is said after 1.5 s, not 0.7 s: it played in most turns and pushed the real answer back.",
            "", "What is left is mostly the model: the free Flash-Lite tier needs about a second for its first word, and a turn that looks "
            "something up asks it twice."]


def mic_section(after: dict | None) -> list[str]:
    """27 Dec: the longer pause, compared in one session (docs/v2/latency-300ms.json holds the run with the old settings)."""
    f = PROJECT_ROOT / "docs" / "v2" / "latency-300ms.json"
    if not after or not f.exists():
        return []
    b = json.loads(f.read_text())["deepgram/local"]
    return ["", "## 27 Dec 2026: Deepgram's pause back from 300 ms to 500 ms (deepgram/local, median ms, same session)", "",
            f"| Stage | 300 ms ({b['turns']} turns) | 500 ms and keyterms ({after['turns']} turns) |", "|---|---|---|",
            *[f"| {label} | {b[k]} | {after[k]} |" for k, label in STAGES], f"| **first audio** | **{b['first_audio']}** | **{after['first_audio']}** |", "",
            "A 300 ms pause can cut a caller off in the middle of a thought. The extra wait is accepted: a whole sentence matters more than 0.2 s. "
            "A turn that is clearly half said (\"my date of birth is\") waits up to one more second for the rest; these test lines are whole, so that is not in the table."]


def manners_section() -> list[str]:
    """27 Dec: the version with offers and small sounds against the one before it, alternated (docs/v2/latency-manners.json)."""
    f = PROJECT_ROOT / "docs" / "v2" / "latency-manners.json"
    if not f.exists():
        return []
    d = json.loads(f.read_text())
    p = d["same_prompt_pairs_first_word_ms"]
    med = {k: round(statistics.median(v)) for k, v in p.items()}
    mean = {k: round(statistics.mean(v)) for k, v in p.items()}
    return ["", "## 27 Dec 2026, evening: before and after the more human characters (deepgram/local, median ms)", "",
            "| Order | Version | turns | words ready | Gemini's first word | sentence, guard, voice | **first audio** |", "|---|---|---|---|---|---|---|",
            *[f"| {r['order']} | {r['version']} | {r['turns']} | {r['stt']} | {r['llm_first_token']} | {r['llm_first_sentence'] + r['guard'] + r['tts_first']} | **{r['first_audio']}** |"
              for r in d["runs"]], "",
            "Both runs of the new version were slower, nearly all of it in Gemini's first word, and it got worse from turn to turn within a run. So the exact old and "
            f"new requests were also sent straight after each other, {len(p['before'])} pairs: median {med['before']} ms before and {med['after']} ms after, mean {mean['before']} and {mean['after']}. "
            "The longer prompt (about 25% more text) does not explain one to three seconds, but it may cost up to about 0.2 s: four pairs are too few to say. "
            "The table at the top is from before this change and has to be measured again."]


def stt_section() -> str:
    """The table from `python -m scripts.compare_stt` (docs/v2/stt.json)."""
    f = PROJECT_ROOT / "docs" / "v2" / "stt.json"
    if not f.exists():
        return "## Speech-to-text accuracy\n\nNot measured yet: `python -m scripts.compare_stt --indian`."
    d = json.loads(f.read_text())
    out = ["## Speech-to-text accuracy", "",
           f"The 12 recordings in models/test_wavs, whole file at once, {d['measured']}. \"Indian\" is the same lines said by the local "
           "Indian-accented voice, which says them a little differently each run. All of it is generated speech: a real voice in a "
           "real room scores lower.", "",
           "| Engine | American voice | Indian-accented voice | time per utterance, median (max) |", "|---|---|---|---|"]
    for name, r in d.items():
        if ":" in name:
            a = r["american"]
            i = f"{r['indian']['accuracy']:.1%}" if "indian" in r else "-"
            out.append(f"| {name} | {a['accuracy']:.1%} | {i} | {a['ms_median'] / 1000:.2f} s ({a['ms_max'] / 1000:.2f}) |")
    return "\n".join(out + [
        "", "- `small.en` stays under 2 s per short utterance, so it is the default local model (`WHISPER_MODEL`). `base.en` is faster "
        "and a little less accurate.",
        "- Deepgram's `smart_format` is off on purpose: it writes dates in US order even for Indian English."])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--turns", type=int, default=20)
    ap.add_argument("--combos", default="deepgram/local,local/local,deepgram/gemini")
    ap.add_argument("--keep", action="store_true", help="keep the rows of combos that are not run now")
    ap.add_argument("--stages-out", help="write the median time per stage to this JSON file")
    ap.add_argument("--no-report", action="store_true", help="with --stages-out: leave docs/v2/latency.* alone")
    ap.add_argument("--endpointing", type=int, help="Deepgram's end-of-speech pause in ms, to compare settings")
    ap.add_argument("--no-keyterms", action="store_true")
    args = ap.parse_args(argv)
    if args.endpointing:
        from verity.voice import providers
        providers.END_OF_SPEECH_MS = args.endpointing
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
        samples = []
        n = 0
        for cid, lines in SCRIPTS.items():
            ch = characters.get(cid)
            tts = make_tts(ch, tts_name)
            stt = make_stt(stt_name, languages=ch.languages, keyterms=() if args.no_keyterms else ch.keyterms)
            STTS.append(stt)
            with connect_agent(autocommit=True) as conn:
                agent = make_agent(conn, cid, None, provider, channel="bench")
                sv = StreamingVoice(agent, stt, tts, ack_text=ch.texts.get("ACK", "One moment."))
                agent.open()
                for line in lines[:max(1, -(-args.turns // len(SCRIPTS)))]:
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
                    kind, said, t0, fell_back = hear(stt, trim(pcm16))
                    if fell_back:
                        print(f"  Deepgram fell back: {fell_back}")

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
                            marks["stages"] = c.meta.get("stages_ms", {})
                            marks["quota_out"] = c.meta.get("quota_out")
                    if kind == "audio":
                        sv.handle_audio(said, 16000, emit)
                    else:
                        sv.handle_text(said, emit, t0=time.perf_counter())
                    if marks.get("quota_out"):
                        stopped = f"daily quota used up in {combo}, {cid}: \"{line}\""
                        break
                    total = (time.perf_counter() - t0) * 1000
                    tm = marks.get("timings", {})
                    s = {"stt": marks.get("stt", 0), "first_text": marks.get("stt", 0) + tm.get("first_sentence_text", 0),
                         "first_audio": marks.get("first_audio", total), "total": total,
                         "tts_first": tm.get("tts_first", 0), "ack": marks.get("ack"), "stages": marks.get("stages", {}),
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

    if args.stages_out:
        Path(args.stages_out).write_text(json.dumps({c: stage_medians(ss) for c, ss in per_combo.items() if ss}, indent=1) + "\n")
        for combo, cid, line, *_, s, _used in rows:
            print(f"{combo} {cid:9}{line[:38]:40} stt {s['stt']:.0f} audio {s['first_audio']:.0f} tts {s['tts_first']:.0f} {s['stages']}")
        print(json.dumps({c: stage_medians(ss) for c, ss in per_combo.items() if ss}, indent=1))
        if args.no_report:
            return 0
    data = {"started": f"{started:%Y-%m-%d %H:%M}", "model": getattr(provider, "model", provider.name), "partial": bool(stopped),
            "combos": {c: {"turns": len(ss), "acc": round(statistics.mean(x["acc"] for x in ss), 3), "when": f"{started:%Y-%m-%d %H:%M}",
                           **{f"{k}_{p}": round(pct([x[k] for x in ss], p))
                              for k in ("stt", "first_text", "first_audio", "total") for p in (50, 90)}}
                       for c, ss in per_combo.items() if ss}}
    for c, ss in per_combo.items():
        if ss:
            data["combos"][c]["stages"] = stage_medians(ss)
    kept_turns = []
    if args.keep and OUT.exists():                 # combos measured earlier stay in the report, with their own time
        old = json.loads(OUT.with_suffix(".json").read_text())["combos"]
        data["combos"] = {c: v for c, v in old.items() if c not in data["combos"]} | data["combos"]
        kept_turns = [x for x in OUT.read_text().splitlines()
                      if x.startswith("| ") and x.count("|") > 7 and x[2:].split(" |")[0] in old and x[2:].split(" |")[0] not in per_combo
                      and " s | " not in x]
    lines = [f"# Voice latency, v2 streaming path ({started:%Y-%m-%d %H:%M})", "",
             f"- Machine: {machine_spec()}",
             f"- LLM: {provider.name}:{getattr(provider, 'model', '?')} (free tier). Caller audio: synthetic Piper speech "
             "(16 kHz), so STT is easier than on a phone line.",
             "- Audio is played in real time. Times start when the caller stops talking, so they include the pause that ends a "
             "turn (0.7 s of quiet in the browser, or Deepgram's own signal). Runs before 26 Dec left that pause out. "
             "**first audio** is what the caller waits for. Target: median < 1.5 s, p90 < 2.5 s.", ""]
    if stopped:
        lines += [f"> **PARTIAL RUN**: {stopped}. Resume with `make bench-voice` after the reset.", ""]
    lines += ["| STT/TTS | measured | turns | STT p50 | first text p50 | **first audio p50** | **first audio p90** | total p50 | words right |",
              "|---|---|---|---|---|---|---|---|---|"]
    for combo, v in data["combos"].items():
        s = lambda k: f"{v[k] / 1000:.2f} s"
        lines.append(f"| {combo} | {v['when']} | {v['turns']} | {s('stt_50')} | {s('first_text_50')} | **{s('first_audio_50')}** | "
                     f"**{s('first_audio_90')}** | {s('total_50')} | {v['acc']:.0%} |")
    lines += ["", "\"first text\" is mostly Gemini's own speed, which changes from minute to minute on the free tier. Compare the setups by "
                  "the STT column; do not read the whole difference in first audio as a gain from the speech engine."]
    lines += mic_section(data["combos"].get("deepgram/local", {}).get("stages"))
    lines += manners_section()
    lines += stage_section(data["combos"].get("deepgram/local", {}).get("stages"))
    if skipped:
        lines += ["", f"Not measured: {', '.join(skipped)}. The free daily quota of the Gemini voice was already used up; on 24 Dec 2026 "
                      "it ran out after about five spoken replies. Run `make bench-voice` again after the reset (midnight Pacific)."]
    n = len(per_combo.get("local/gemini", []))
    if 0 < n < args.turns:
        lines += ["", f"The free daily quota of the Gemini voice ran out during local/gemini. Only turns it spoke itself are counted "
                      f"({n} of {args.turns}), so read that row as a hint."]
    lines += ["", stt_section(), "", ACCENTS, "", "## Turns", "", "| combo | character | caller said | heard | reply | first audio (s) | tts used |",
              "|---|---|---|---|---|---|---|"]
    lines += kept_turns
    for combo, cid, said, heard, reply, s, used in rows:
        lines.append(f"| {combo} | {cid} | {said} | {heard} | {reply[:110]} | {s['first_audio'] / 1000:.2f} | {used} |")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.with_suffix(".json").write_text(json.dumps(data, indent=1) + "\n")
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))
    print(f"wrote {OUT.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

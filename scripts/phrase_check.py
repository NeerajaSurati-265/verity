"""How well are my own words heard? Ten phrases, said once, replayed through the old and the new listening settings.

    1. start the server with VOICE_DEBUG_SAVE_AUDIO=1 and say the phrases (python -m scripts.phrase_check --list)
    2. python -m scripts.phrase_check                 # compares, prints every wrong word, saves the numbers
    3. python -m scripts.phrase_check --delete        # removes the recordings
    python -m scripts.phrase_check --synthetic        # the same with a generated Indian-accented voice (English phrases only)

The recordings stay in .cache/debug-audio on this machine; step 2 sends them to Deepgram (mip_opt_out). Only accuracy numbers and
wrong words go to docs/v2/phrases.json. Use made-up details only.
"""

from __future__ import annotations

import argparse
import difflib
import json
import shutil
import statistics
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from scripts.compare_stt import canon, to16k
from scripts.voice_latency import word_accuracy
from verity import characters, hindi
from verity.db import PROJECT_ROOT, load_dotenv
from verity.voice import debug_audio
from verity.voice.turn_gate import words

OUT = PROJECT_ROOT / "docs" / "v2" / "phrases.json"
PHRASES = [
    ("gina", "Can I get one large Paneer Tikka and two garlic knots for pickup?"),
    ("gina", "Please add a Brooklyn Veggie Supreme and a Masala Lemonade."),
    ("gina", "The name for the order is Meenakshi Iyer."),
    ("gina", "Hello, my name is Dev Malhotra."),
    ("gina", "My date of birth is third of August nineteen eighty eight."),
    ("gina", "The last four digits of my account are seven five four three."),
    ("gina", "My phone number ends in nine zero two six."),
    ("meera", "Is Doctor Kavita Nair free tomorrow morning?"),
    ("meera", "I was born on the twenty first of November nineteen seventy six."),
    ("meera", "कल सुबह क्लीनिंग के लिए अपॉइंटमेंट मिल सकता है?"),
]


def plain(text: str) -> str:
    text = hindi.normalise(text) if hasattr(hindi, "normalise") else text
    return canon(text.replace("Dr.", "Doctor"))


def tokens(text: str) -> list[str]:
    import re
    return re.findall(r"[\w\u0900-\u097f']+", plain(text).lower())


def score(said: str, heard: str) -> float:
    if hindi.DEVANAGARI.search(said):                       # word_accuracy knows Latin letters only
        a, b = tokens(said), tokens(heard)
        same = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
        return max(0.0, 1 - max(len(a) - same, len(b) - same) / max(1, len(a)))
    return word_accuracy(plain(said), plain(heard))


def wrong(said: str, heard: str) -> list[str]:
    a, b = tokens(said), tokens(heard)
    return [f"{' '.join(a[i:j]) or '(nothing)'} -> {' '.join(b[k:n]) or '(missing)'}"
            for op, i, j, k, n in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op != "equal"]


def recorded() -> list[tuple[int, bytes]]:
    """The best take of every phrase, found by what it was heard as."""
    rows = [json.loads(x) for x in (debug_audio.DIR / "heard.jsonl").read_text().splitlines()]
    out = []
    for i, (who, said) in enumerate(PHRASES):
        takes = [(difflib.SequenceMatcher(None, tokens(said), tokens(r["text"])).ratio(), r["file"]) for r in rows
                 if r.get("character") == who and (debug_audio.DIR / r["file"]).exists()]
        best = max(takes, default=(0, ""))
        if best[0] < 0.3:
            print(f"not found: {i + 1}. {said}")
            continue
        with wave.open(str(debug_audio.DIR / best[1])) as w:
            out.append((i, w.readframes(w.getnframes())))
    return out


def synthetic() -> list[tuple[int, bytes]]:
    from verity.voice.providers import local_tts
    tts = local_tts("en_US-l2arctic-medium", "TNI")
    return [(i, to16k(*tts.synthesize(t)[:2])) for i, (_, t) in enumerate(PHRASES) if not hindi.DEVANAGARI.search(t)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for f in ("list", "synthetic", "delete"):
        ap.add_argument(f"--{f}", action="store_true")
    a = ap.parse_args(argv)
    if a.list:
        print("\n".join(f"{i:2}. to {who.title():6} {t}" for i, (who, t) in enumerate(PHRASES, 1)))
        return 0
    if a.delete:
        n = len(list(debug_audio.DIR.glob("*.wav"))) if debug_audio.DIR.exists() else 0
        shutil.rmtree(debug_audio.DIR, ignore_errors=True)
        print(f"deleted {n} recordings; folder gone: {not debug_audio.DIR.exists()}")
        return 0
    load_dotenv()
    from verity.voice.providers import DeepgramSTT, local_stt
    clips = synthetic() if a.synthetic else recorded()
    chars = {w: characters.get(w) for w, _ in PHRASES}
    lang = lambda w: "multi" if "hi" in chars[w].languages else None
    engines = {
        "Whisper small.en (your last test)": lambda w, p: local_stt().transcribe(p)[0],
        "Whisper + keyterms (backup now)": lambda w, p: local_stt().transcribe(p, 16000, tuple(chars[w].keyterms))[0],
        "Deepgram, old settings": lambda w, p: DeepgramSTT(language=lang(w)).transcribe(p)[0],
        "Deepgram + keyterms (now)": lambda w, p: DeepgramSTT(language=lang(w), keyterms=chars[w].keyterms).transcribe(p)[0],
    }
    report = {"measured": f"{datetime.now():%Y-%m-%d}", "phrases": len(clips)}
    for name, hear in engines.items():
        with ThreadPoolExecutor(4 if name.startswith("Deepgram") else 1) as pool:
            got = list(pool.map(lambda c: hear(PHRASES[c[0]][0], c[1]), clips))
        rows = [(i, PHRASES[i][1], h) for (i, _), h in zip(clips, got)]
        acc = [score(s, h) for _, s, h in rows]
        report[name] = {"words_right": round(statistics.mean(acc), 3), "exact": sum(x == 1 for x in acc),
                        "wrong": {str(i + 1): w for (i, s, h) in rows if (w := wrong(s, h))}}
        print(f"\n{name}: {statistics.mean(acc):.1%} of words, {report[name]['exact']} of {len(rows)} phrases exact")
        for i, w in report[name]["wrong"].items():
            print(f"  {i}. {'; '.join(w)}")
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    data["synthetic voice" if a.synthetic else "owner's voice"] = report
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

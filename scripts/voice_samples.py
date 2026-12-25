"""One spoken line per character, to compare voices by ear -> voice-samples/index.html (gitignored)

    python -m scripts.voice_samples [--kinds gemini,local,library] [--only max,gina]

  gemini   the character's Gemini voice with its style instruction (one free-tier speech request each)
  local    the character's Piper voice (no quota)
  library  the Gemini Extended Voice Library voice named in the YAML, whose accent Google states (one request each)

Default: gemini, then local. A clip that is not made this time (the daily speech quota is small) keeps its older file;
the page lists what is missing. Nothing falls back to another voice, so a clip is always the voice it is labelled with.
"""

from __future__ import annotations

import argparse
import html
import json
from datetime import datetime

from verity import characters, usage
from verity.db import PROJECT_ROOT, load_dotenv
from verity.voice.providers import GeminiTTS, _wav_bytes, local_tts

OUT = PROJECT_ROOT / "voice-samples"
ORDER = ("verity", "gina", "meera", "alistair", "max")
KINDS = ("gemini", "library", "local")
LINES = {
    "verity": "Hello, this is Verity at Maple and Co. Your return is due on the thirty-first of July. How can I help you today?",
    "gina": "Hi hon, this is Gina at the Corner Slice! A large pepperoni is ready in twenty minutes. What can I get you?",
    "meera": "Hello, this is Meera at Glow Dental. We have an opening tomorrow at ten in the morning. Would that suit you?",
    "alistair": "Good evening, this is Alistair at The Kensington Grand. Check-in commences at two in the afternoon. How may I assist?",
    "max": "G'day, Max here at FixIt. A new battery takes one day, mate, so your laptop can stop living on the charger.",
}


def voice_for(ch, kind: str):
    """(TTS, what the page says about it), or None when the character has no such voice."""
    gv, pv = ch.voice.providers.get("gemini"), ch.voice.providers.get("piper")
    if kind == "gemini" and gv:
        return GeminiTTS(gv.voice, style=gv.style), f"{gv.voice}, style: {gv.style}"
    if kind == "library" and gv and gv.library:
        return GeminiTTS(gv.library), f"{gv.library}, no style"
    if kind == "local" and pv:
        tts = local_tts(pv.voice, pv.speaker)
        return tts, f"{tts.name}, accent: {pv.accent.replace('_', ' ')}"
    return None


def page(made: dict) -> str:
    rows = []
    for cid in ORDER:
        cells = []
        for k in KINDS:
            m = made.get(f"{cid}-{k}")
            cells.append(f"<td><audio controls preload=none src='{cid}-{k}.wav'></audio><br><small>{html.escape(m['voice'])}<br>{m['at']}</small></td>"
                         if m else "<td><small>not made yet</small></td>")
        rows.append(f"<tr><th>{cid}</th>{''.join(cells)}</tr>")
    return ("<!doctype html><meta charset=utf-8><title>Voice samples</title><style>body{font:16px system-ui;margin:2rem}"
            "td,th{padding:.7rem;border-bottom:1px solid #ccc;text-align:left;vertical-align:top}</style><h1>Voice samples</h1>"
            "<table><tr><th></th><th>Gemini, style asks for the accent</th><th>Gemini library voice (accent stated by Google)</th>"
            f"<th>Local (Piper)</th></tr>{''.join(rows)}</table>")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kinds", default="gemini,local")
    ap.add_argument("--only", default=",".join(ORDER))
    a = ap.parse_args(argv)
    load_dotenv()
    usage.no_local_caps()
    OUT.mkdir(exist_ok=True)
    index = OUT / "samples.json"
    made = json.loads(index.read_text()) if index.exists() else {}
    failed = 0
    for kind in a.kinds.split(","):
        for cid in a.only.split(","):
            v = voice_for(characters.get(cid), kind)
            if v is None:
                continue
            tts, about = v
            try:
                pcm, rate, ms = tts.synthesize(LINES[cid])
            except Exception as e:             # quota or provider error: say so, keep the rest
                failed += 1
                print(f"{cid}-{kind}: NOT MADE ({type(e).__name__}: {str(e)[:300]})")
                continue
            (OUT / f"{cid}-{kind}.wav").write_bytes(_wav_bytes(pcm, rate))
            made[f"{cid}-{kind}"] = {"voice": about, "at": f"{datetime.now():%Y-%m-%d %H:%M}"}
            print(f"{cid}-{kind}: {len(pcm) / 2 / rate:.1f} s of audio in {ms / 1000:.1f} s ({about})")
    index.write_text(json.dumps(made, indent=1))
    (OUT / "index.html").write_text(page(made))
    print(f"open {OUT / 'index.html'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

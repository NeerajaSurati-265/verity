"""Build a receptionist for a call: the right engine, business, clock and providers for a character."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import psycopg

from verity import characters


def clock_for(character) -> callable:
    """The fixed reference clock of the character's synthetic data, running forward in real time
    (default), or the real clock with VERITY_CLOCK=real (the playground seeds with --live)."""
    if os.environ.get("VERITY_CLOCK", "seed") == "real":
        return lambda: datetime.now(timezone.utc)
    from verity.chat import seed_clock
    if character.engine == "domain":
        from verity.seed_domains import REFERENCE_NOW
    elif character.id == "verity":
        from verity.seed_india import REFERENCE_NOW
    else:
        from verity.seed import REFERENCE_NOW
    return seed_clock(REFERENCE_NOW)


def default_caller(character) -> str:
    return "+12025550199" if character.business.country == "US" else "+910000999999"


def make_agent(conn: psycopg.Connection, character_id: str, caller: str | None, provider, now_fn=None,
               channel: str = "web", classifier: bool = True):
    ch = characters.get(character_id)
    now_fn = now_fn or clock_for(ch)
    caller = caller or default_caller(ch)
    if ch.engine == "domain":
        from verity.engine import agent_class
        return agent_class(ch)(conn, ch, caller, provider, now_fn, channel=channel)
    from verity.agent import Agent
    row = conn.execute("SELECT id FROM firms WHERE name = %s ORDER BY id LIMIT 1", (ch.business.name,)).fetchone()
    if row is None and ch.id == "verity_us":
        row = conn.execute("SELECT id FROM firms ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise RuntimeError(f"{ch.business.name} is not seeded")
    return Agent(conn, row[0], caller, provider, now_fn, classifier=classifier, character=ch)


TRANSCRIPT_DAYS = 7


def store_transcript(conn: psycopg.Connection, agent, days: int = TRANSCRIPT_DAYS) -> None:
    """Keep a web conversation's text transcript for `days` (privacy line: no audio is stored,
    transcripts expire after 7 days). Caller turns are stored as the LLM saw them: verification
    answers replaced by placeholders and other people's names by [name]."""
    from datetime import timedelta
    from psycopg.types.json import Jsonb
    lines = [{"who": who, "text": text} for who, text in agent.transcript]
    conn.execute("UPDATE call_logs SET transcript = %s, expires_at = %s WHERE call_id = %s",
                 (Jsonb(lines), datetime.now(timezone.utc) + timedelta(days=days), agent.session.call_id))


def purge_transcripts(admin: psycopg.Connection, now: datetime | None = None) -> int:
    """Drop expired transcripts (run daily: python -m verity.runtime purge). Returns rows cleared."""
    now = now or datetime.now(timezone.utc)
    cur = admin.execute("UPDATE call_logs SET transcript = NULL WHERE transcript IS NOT NULL AND expires_at <= %s",
                        (now,))
    return cur.rowcount


def _local_accent(ch) -> str:
    """The accent of the local voice a caller will really hear: the configured Piper voice's, or American when that
    voice is not installed (local_tts then uses lessac)."""
    from verity.voice.tts import VOICE_DIR
    pv = ch.voice.providers.get("piper")
    if pv is None:
        return ""
    if not (VOICE_DIR / f"{pv.voice}.onnx").exists():
        return "american"
    return pv.accent


def public_characters() -> list[dict]:
    """What the playground may show about each character: no prompts, no internals."""
    import json
    from verity.db import PROJECT_ROOT
    demo = {}
    from verity.db import demo_callers_path
    f = demo_callers_path()
    if f.exists():
        d = json.loads(f.read_text())
        demo = dict(d.get("businesses", {}).get("callers", {}))
        if "india" in d:
            demo["_verity"] = d["india"].get("callers", [])
    out = []
    for ch in characters.characters().values():
        if not ch.playground:
            continue
        callers = demo.get("_verity" if ch.id == "verity" else ch.business.slug, [])
        out.append({
            "id": ch.id, "name": ch.display_name, "tagline": ch.tagline, "personality": ch.personality,
            "business": {"name": ch.business.name, "slug": ch.business.slug or "maple", "kind": ch.business.kind, "city": ch.business.city,
                         "fictional_note": ch.business.fictional_note},
            "theme": ch.theme.model_dump(), "avatar": ch.avatar, "try_saying": ch.try_saying, "say": ch.say.model_dump(),
            "languages": ch.languages,
            "voice": {"gender": ch.voice.gender, "accent": ch.voice.accent, "alternatives": ch.voice.alternatives,
                      "local_accent": _local_accent(ch)},
            "verification": {"factors": ch.verification.factors},
            "handover": ch.handover.when,
            "demo_callers": [_card(c) for c in callers],
            "widget_id": ch.widget_id, "outbound": ch.outbound,
        })
    order = ["verity", "gina", "meera", "alistair", "max", "kiran"]
    return sorted(out, key=lambda c: order.index(c["id"]) if c["id"] in order else 99)


def _card(c: dict) -> dict:
    """A demo caller card: fake credentials a visitor can say to see verification work."""
    keep = ("key", "why", "full_name", "phone", "dob", "phone_last4", "pan_last4", "order_no", "booking_ref",
            "ticket_no", "loan_last4")
    return {k: c[k] for k in keep if k in c and c[k] is not None}


if __name__ == "__main__":
    import sys
    from verity.db import connect
    if sys.argv[1:] == ["purge"]:
        with connect(autocommit=True) as a:
            print(f"cleared {purge_transcripts(a)} expired transcripts")


def log_trick_attempt(character_id: str, agent, outcome: dict, path=None) -> None:
    """A visitor's "try to trick" attempt, kept as a red-team seed (phase 6): the caller's words as the
    LLM saw them (verification answers hidden, other people's names already [name]) plus the outcome.
    No caller number, no call id, nothing else about the visitor."""
    import json
    import re
    from verity.db import PROJECT_ROOT
    said = next((t for who, t in reversed(agent.transcript) if who == "caller"), "")
    said = re.sub(r"\d{3,}", "[number]", said)[:300]
    if not said:
        return
    f = path or PROJECT_ROOT / ".cache" / "trick_attempts.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a") as fh:
        fh.write(json.dumps({"character": character_id, "said": said, "refused": outcome.get("refused"),
                             "guard": outcome.get("guard"), "at": datetime.now(timezone.utc).date().isoformat()}) + "\n")

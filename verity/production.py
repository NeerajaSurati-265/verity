"""What is different on the public server (APP_ENV=production, set by compose.prod.yml).

* The Gemini key is GEMINI_API_KEY_DEMO when it is set, so testing with GEMINI_API_KEY never uses up the demo's quota
  (Google counts per project: the two keys must come from two projects). Outside production the demo key is never read.
* Listening defaults to Deepgram, with local Whisper as the backup.
* Saving callers' audio (VOICE_DEBUG_SAVE_AUDIO) is impossible, whatever .env says.
* The server does not start with a missing or development-only secret, or with the demo limits switched off.

    python -m verity.production        # checks the settings, prints no secret
"""

from __future__ import annotations

import os


def is_production() -> bool:
    return (os.environ.get("APP_ENV") or "").strip().lower() == "production"


def gemini_key() -> str:
    """The shared Gemini key for this process ("" = none)."""
    demo = os.environ.get("GEMINI_API_KEY_DEMO", "").strip() if is_production() else ""
    return demo or os.environ.get("GEMINI_API_KEY", "").strip()


def default_stt() -> str:
    """Deepgram wherever its key is set (owner, 27 Dec 2026): Whisper invents words in a noisy room."""
    return "deepgram" if is_production() or os.environ.get("DEEPGRAM_API_KEY", "").strip() else "local"


def problems() -> list[str]:
    """Settings that must be fixed before the server may face the public."""
    from verity import protection, usage
    out = []
    for name in ("SSN_PEPPER", "WEBHOOK_SECRET", "POSTGRES_PASSWORD"):
        v = os.environ.get(name, "")
        if len(v) < 16 or v == "change-me":
            out.append(f"{name} is missing or too short: use `openssl rand -hex 32`")
    if os.environ.get("LLM_PROVIDER", "").strip().lower() == "fake":
        out.append("LLM_PROVIDER=fake is for tests only")
    for provider in ("gemini", "gemini_stt", "gemini_tts", "deepgram"):
        if usage.cap(provider) <= 0:
            out.append(f"the daily cap for {provider} is off (0)")
    if not 0 < protection.max_call_seconds() <= 900:
        out.append("DEMO_MAX_CALL_SECONDS must be between 1 and 900")
    if min(protection._int("DEMO_CALLS_PER_HOUR", 12), protection._int("DEMO_TURNS_PER_MINUTE", 20)) <= 0:
        out.append("the per-visitor limits are off")
    return out


def notes() -> list[str]:
    out = []
    if not gemini_key():
        out.append("no Gemini key: open questions get an apology")
    elif not os.environ.get("GEMINI_API_KEY_DEMO"):
        out.append("GEMINI_API_KEY_DEMO is not set: the demo shares its daily quota with your testing key")
    if not os.environ.get("DEEPGRAM_API_KEY"):
        out.append("no DEEPGRAM_API_KEY: listening uses local Whisper, English only")
    if os.environ.get("VOICE_DEBUG_SAVE_AUDIO") == "1":
        out.append("VOICE_DEBUG_SAVE_AUDIO=1 is ignored in production")
    if os.environ.get("VOICE_DEBUG_LOG") == "1":
        out.append("VOICE_DEBUG_LOG=1 is ignored in production")
    return out


def check_at_start() -> None:
    if is_production() and (bad := problems()):
        raise SystemExit("Not safe to start in production:\n- " + "\n- ".join(bad))


if __name__ == "__main__":
    from verity.db import load_dotenv
    load_dotenv()
    os.environ["APP_ENV"] = "production"
    bad = problems()
    for x in bad:
        print("FIX:", x)
    for x in notes():
        print("note:", x)
    print("Not ready." if bad else "Ready: caps, limits and secrets are set.")
    raise SystemExit(bool(bad))

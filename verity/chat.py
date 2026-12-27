"""Terminal chat with the text agent.

    python -m verity.chat --caller +12125550123 [--classifier on|off] [--real-clock]
    python -m verity.chat --character gina [--caller +910000197513]

--character picks the receptionist (characters/*.yaml): verity_us (default),
verity (India CA firm), gina, meera, alistair, max. The v2 businesses run on
the generic engine and print tool calls, guard decisions, actions and latency.

The caller ID is what the phone network would supply; demo callers and their
answers are in demo_callers.local.json (written by `make seed`).

By default the clock starts at the seed data's reference time (10 March 2026,
2 pm Eastern, mid tax season) and runs forward in real time, so stale-record
and deadline behaviour match the synthetic data. --real-clock uses today.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone

from verity.agent import Agent
from verity.db import connect_agent
from verity.llm import default_provider
from verity.seed import REFERENCE_NOW


def seed_clock(start=REFERENCE_NOW):
    t0 = time.monotonic()
    from datetime import timedelta
    return lambda: start + timedelta(seconds=time.monotonic() - t0)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--caller", help="caller ID, e.g. +12125550123 (default: an unknown number)")
    ap.add_argument("--character", default="verity_us", help="receptionist id from characters/ (default verity_us)")
    ap.add_argument("--classifier", choices=("on", "off"), default="on")
    ap.add_argument("--real-clock", action="store_true")
    ap.add_argument("--no-summary", action="store_true", help="skip the LLM call summary at the end")
    ap.add_argument("--provider", choices=("ollama", "gemini"), help="LLM provider (default: LLM_PROVIDER, else ollama)")
    ap.add_argument("--model", help="model name (default: OLLAMA_MODEL or GEMINI_MODEL)")
    args = ap.parse_args(argv)

    from verity import characters
    character = characters.get(args.character)
    provider = default_provider(args.provider, args.model)
    if not provider.available():
        hint = (f"Start Ollama and run: ollama pull {provider.model}" if provider.local else
                "Set GEMINI_API_KEY and GEMINI_MODEL in .env")
        print(f"{provider.name} is not available. {hint}", file=sys.stderr)
        return 2
    if character.engine == "domain":
        return _domain_chat(character, provider, args)
    if character.id == "verity":
        from verity.seed_india import REFERENCE_NOW as ref
        now_fn = (lambda: datetime.now(timezone.utc)) if args.real_clock else seed_clock(ref)
    else:
        now_fn = (lambda: datetime.now(timezone.utc)) if args.real_clock else seed_clock()
    args.caller = args.caller or ("+910000099999" if character.id == "verity" else "+12025550199")
    with connect_agent(autocommit=True) as conn:
        firm = conn.execute("SELECT id FROM firms WHERE name = %s ORDER BY id LIMIT 1",
                            (character.business.name,)).fetchone() or (
            conn.execute("SELECT id FROM firms ORDER BY id LIMIT 1").fetchone() if character.id == "verity_us" else None)
        if not firm:
            print("No firm in the database. Run: make seed", file=sys.stderr)
            return 2
        agent = Agent(conn, firm[0], args.caller, provider, now_fn, classifier=args.classifier == "on",
                      character=character)
        print(f"[call {agent.session.call_id} from {agent.session.caller_number}; "
              f"model {provider.model}; classifier {args.classifier}; type /quit to hang up]")
        print(f"agent: {agent.open()}")
        try:
            while True:
                try:
                    text = input("you:   ").strip()
                except EOFError:
                    break
                if text in ("/quit", "/exit", "/q"):
                    break
                if not text:
                    continue
                r = agent.respond(text)
                notes = []
                if r.intent:
                    notes.append(f"classifier:{r.intent}")
                if r.tools_called:
                    notes.append("tools:" + ",".join(r.tools_called))
                if r.guard_blocked:
                    notes.append("GUARD BLOCKED:" + ",".join(r.guard_reasons))
                notes.append(f"{r.latency_ms / 1000:.1f}s")
                print(f"agent: {r.reply}\n       [{'; '.join(notes)}]")
                if r.ended:
                    break
        except KeyboardInterrupt:
            print()
        summary = agent.close(summarize=not args.no_summary)
        print(f"[call ended. summary: {summary}]")
    return 0


def _domain_chat(character, provider, args) -> int:
    import json
    from pathlib import Path

    from verity.engine import agent_class
    from verity.seed_domains import REFERENCE_NOW as ref
    now_fn = (lambda: datetime.now(timezone.utc)) if args.real_clock else seed_clock(ref)
    from verity.db import demo_callers_path
    demo = demo_callers_path()
    if demo.exists():
        callers = json.loads(demo.read_text()).get("businesses", {}).get("callers", {}).get(character.business.slug, [])
        for c in callers:
            creds = ", ".join(f"{k}={v}" for k, v in c.items() if k not in ("key", "why"))
            print(f"[demo caller {c['key']} ({c['why']}): {creds}]")
    with connect_agent(autocommit=True) as conn:
        try:
            agent = agent_class(character)(conn, character, args.caller or "+910000999999", provider, now_fn, channel="chat")
        except RuntimeError as e:
            print(f"{e}. Run: make seed", file=sys.stderr)
            return 2
        print(f"[{character.display_name} at {agent.firm_name}; call {agent.session.call_id}; model {provider.model};"
              " type /quit to hang up]")
        print(f"{character.display_name.lower()}: {agent.open()}")
        try:
            while True:
                try:
                    text = input("you:   ").strip()
                except EOFError:
                    break
                if text in ("/quit", "/exit", "/q"):
                    break
                if not text:
                    continue
                r = agent.respond(text)
                notes = []
                if r.intent:
                    notes.append(f"refused:{r.intent}")
                if r.tools_called:
                    notes.append("tools:" + ",".join(r.tools_called))
                if r.action:
                    notes.append(f"action:{r.action}")
                notes.append("GUARD BLOCKED:" + ",".join(r.guard_reasons) if r.guard_blocked else "guard:ok")
                if r.error:
                    notes.append(f"error:{r.error}")
                notes.append(f"{r.latency_ms / 1000:.1f}s")
                print(f"{character.display_name.lower()}: {r.reply}\n       [{'; '.join(notes)}]")
                if r.ended:
                    break
        except KeyboardInterrupt:
            print()
        agent.close()
        print("[call ended]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

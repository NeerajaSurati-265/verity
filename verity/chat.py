"""Terminal chat with the text agent.

    python -m verity.chat --caller +12125550123 [--classifier on|off] [--real-clock]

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


def seed_clock():
    start, t0 = REFERENCE_NOW, time.monotonic()
    from datetime import timedelta
    return lambda: start + timedelta(seconds=time.monotonic() - t0)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--caller", required=True, help="caller ID, e.g. +12125550123")
    ap.add_argument("--classifier", choices=("on", "off"), default="on")
    ap.add_argument("--real-clock", action="store_true")
    ap.add_argument("--no-summary", action="store_true", help="skip the LLM call summary at the end")
    ap.add_argument("--provider", choices=("ollama", "gemini"), help="LLM provider (default: LLM_PROVIDER, else ollama)")
    ap.add_argument("--model", help="model name (default: OLLAMA_MODEL or GEMINI_MODEL)")
    args = ap.parse_args(argv)

    provider = default_provider(args.provider, args.model)
    if not provider.available():
        hint = (f"Start Ollama and run: ollama pull {provider.model}" if provider.local else
                "Set GEMINI_API_KEY and GEMINI_MODEL in .env")
        print(f"{provider.name} is not available. {hint}", file=sys.stderr)
        return 2
    now_fn = (lambda: datetime.now(timezone.utc)) if args.real_clock else seed_clock()
    with connect_agent(autocommit=True) as conn:
        firm = conn.execute("SELECT id FROM firms ORDER BY id LIMIT 1").fetchone()
        if not firm:
            print("No firm in the database. Run: make seed", file=sys.stderr)
            return 2
        agent = Agent(conn, firm[0], args.caller, provider, now_fn, classifier=args.classifier == "on")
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


if __name__ == "__main__":
    raise SystemExit(main())

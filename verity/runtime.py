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
        from verity.engine import DomainAgent
        return DomainAgent(conn, ch, caller, provider, now_fn, channel=channel)
    from verity.agent import Agent
    row = conn.execute("SELECT id FROM firms WHERE name = %s ORDER BY id LIMIT 1", (ch.business.name,)).fetchone()
    if row is None and ch.id == "verity_us":
        row = conn.execute("SELECT id FROM firms ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise RuntimeError(f"{ch.business.name} is not seeded")
    return Agent(conn, row[0], caller, provider, now_fn, classifier=classifier, character=ch)

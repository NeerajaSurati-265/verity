"""Database connection helpers. Plain psycopg 3, no ORM."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path = PROJECT_ROOT / ".env") -> None:
    """Minimal .env loader: KEY=VALUE lines; real environment variables win."""
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def conninfo(dbname: str | None = None) -> str:
    load_dotenv()
    return psycopg.conninfo.make_conninfo(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=dbname or os.environ["POSTGRES_DB"],
    )


def connect(dbname: str | None = None, **kwargs) -> psycopg.Connection:
    return psycopg.connect(conninfo(dbname), **kwargs)


AGENT_ROLE = "verity_agent"


def connect_agent(dbname: str | None = None, **kwargs) -> psycopg.Connection:
    """Connection for the agent runtime, restricted to the verity_agent role
    (db/roles.sql): read-only on client data, append-only on audit_events.

    Note: this uses SET ROLE on the configured login, which guards against
    code bugs, not against someone who can run arbitrary SQL. A dedicated
    LOGIN role with its own password is the production version.
    """
    conn = connect(dbname, **kwargs)
    conn.execute(f"SET ROLE {AGENT_ROLE}")
    if not conn.autocommit:
        conn.commit()
    return conn


ACTIONS_ROLE = "verity_actions"


def connect_actions(dbname: str | None = None, **kwargs) -> psycopg.Connection:
    """Connection for the action pipeline only (verity/actions.py): it may insert
    orders, bookings, tickets and outbox events after a code-checked "yes", and
    nothing else (db/roles.sql). Same SET ROLE caveat as connect_agent."""
    conn = connect(dbname, **kwargs)
    conn.execute(f"SET ROLE {ACTIONS_ROLE}")
    if not conn.autocommit:
        conn.commit()
    return conn


def connect_payments(dbname: str | None = None, **kwargs) -> psycopg.Connection:
    """Connection for the simulated payment system (verity/payments.py): the only role that may mark a loan as paid."""
    conn = connect(dbname, **kwargs)
    conn.execute("SET ROLE verity_payments")
    if not conn.autocommit:
        conn.commit()
    return conn


STAFF_ROLE = "verity_staff"


def connect_staff(dbname: str | None = None, **kwargs) -> psycopg.Connection:
    """Connection for the staff screens (verity/backoffice.py): may only move record status."""
    conn = connect(dbname, **kwargs)
    conn.execute(f"SET ROLE {STAFF_ROLE}")
    if not conn.autocommit:
        conn.commit()
    return conn


def demo_callers_path() -> Path:
    """Where `make seed` writes the demo callers (plaintext synthetic answers). DEMO_CALLERS_FILE moves it,
    e.g. onto a volume in the container."""
    import os
    return Path(os.environ.get("DEMO_CALLERS_FILE") or PROJECT_ROOT / "demo_callers.local.json")

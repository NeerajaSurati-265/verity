"""Drop and recreate the schema.

Usage: python -m scripts.db_reset   (or: make db-reset)
"""

from verity.db import PROJECT_ROOT, connect

SCHEMA_SQL = PROJECT_ROOT / "db" / "schema.sql"


def reset() -> None:
    with connect() as conn:  # one transaction: all or nothing
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE")
        conn.execute("CREATE SCHEMA public")
        conn.execute(SCHEMA_SQL.read_text())
    print(f"Schema reset from {SCHEMA_SQL.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    reset()

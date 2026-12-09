"""Drop and recreate the schema.

Usage: python -m scripts.db_reset   (or: make db-reset)
"""

from verity.db import PROJECT_ROOT, connect

SCHEMA_SQL = PROJECT_ROOT / "db" / "schema.sql"
ROLES_SQL = PROJECT_ROOT / "db" / "roles.sql"


def apply_schema(conn) -> None:
    conn.execute("DROP SCHEMA IF EXISTS public CASCADE")
    conn.execute("CREATE SCHEMA public")
    conn.execute(SCHEMA_SQL.read_text())
    conn.execute(ROLES_SQL.read_text())


def reset(dbname: str | None = None) -> None:
    with connect(dbname) as conn:  # one transaction: all or nothing
        apply_schema(conn)
    print(f"Schema reset from {SCHEMA_SQL.relative_to(PROJECT_ROOT)} + {ROLES_SQL.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    reset()

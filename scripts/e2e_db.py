"""A fresh, seeded database for the browser tests, so they never write to the dev data.

    POSTGRES_DB=verity_e2e DEMO_CALLERS_FILE=... python -m scripts.e2e_db
"""

import os

from psycopg import sql

from verity import seed
from verity.db import connect, load_dotenv

if __name__ == "__main__":
    name = os.environ["POSTGRES_DB"]
    if not name.endswith("_e2e"):
        raise SystemExit("POSTGRES_DB must name a database that ends in _e2e")
    load_dotenv()
    with connect("postgres", autocommit=True) as c:
        c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    seed.seed(reset=True)

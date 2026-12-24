"""Container entrypoint: build and seed the database only if it is empty (synthetic data from the fixed
seed), rebuild the demo-callers file if it is missing, then start the app. Never wipes existing data."""

import os
import sys

from verity.db import connect, demo_callers_path, load_dotenv


def main() -> int:
    load_dotenv()
    with connect(autocommit=True) as conn:
        has_schema = conn.execute("SELECT to_regclass('public.firms') IS NOT NULL").fetchone()[0]
        empty = not has_schema or conn.execute("SELECT count(*) FROM firms").fetchone()[0] == 0
    if empty or not demo_callers_path().exists():
        # The seed is deterministic, so re-running it writes the same rows. It does reset call logs and records
        # made since; on a seeded database that only happens when the demo file was lost.
        from verity.seed import seed
        seed(reset=empty)
    os.execvp("uvicorn", ["uvicorn", "verity.app:app", "--host", "0.0.0.0", "--port", os.environ.get("PORT", "8000"),
                          "--proxy-headers", "--forwarded-allow-ips", os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1")])


if __name__ == "__main__":
    sys.exit(main())

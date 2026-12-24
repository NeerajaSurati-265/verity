"""Write .env from .env.example with fresh random secrets (make env). Never overwrites an existing .env."""

import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRETS = ("POSTGRES_PASSWORD", "SSN_PEPPER", "WEBHOOK_SECRET")


def render(example: str) -> str:
    for k in SECRETS:
        example, n = re.subn(rf"^{k}=.*$", f"{k}={secrets.token_hex(32)}", example, flags=re.M)
        if n != 1:
            raise SystemExit(f"{k} not found once in .env.example")
    return example


def main(root: Path = ROOT) -> int:
    env = root / ".env"
    if env.exists():
        print(".env already exists; left as it is.")
        return 0
    env.touch(mode=0o600)
    env.write_text(render((root / ".env.example").read_text()))
    print("Wrote .env with random secrets. Add your own GEMINI_API_KEY (free from Google AI Studio) for real answers.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

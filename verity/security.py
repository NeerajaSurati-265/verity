"""Hashing helpers for SSN last 4.

A plain hash of 4 digits is useless: there are only 10,000 possible values, so
anyone with the database can brute-force them instantly. We store
HMAC-SHA256(pepper, last4) instead. The pepper lives in the SSN_PEPPER env var,
never in the database, so a database dump alone cannot be reversed.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re

from verity.db import load_dotenv

_LAST4_RE = re.compile(r"^[0-9]{4}$")


class PepperMissingError(RuntimeError):
    pass


def _pepper() -> bytes:
    load_dotenv()
    pepper = os.environ.get("SSN_PEPPER", "")
    if len(pepper) < 32:
        raise PepperMissingError(
            "SSN_PEPPER is missing or shorter than 32 characters. Generate one with: "
            'python -c "import secrets; print(secrets.token_hex(32))"'
        )
    return pepper.encode()


def normalize_last4(value: str) -> str | None:
    """Return exactly 4 digits, or None. Tolerates spaces/dashes ("12 34")."""
    if value is None:
        return None
    digits = re.sub(r"[\s\-]", "", str(value))
    return digits if _LAST4_RE.match(digits) else None


def hash_last4(last4: str) -> str:
    """HMAC-SHA256 hex digest (64 chars) of a 4-digit string."""
    norm = normalize_last4(last4)
    if norm is None:
        raise ValueError("last4 must be exactly 4 digits")
    return hmac.new(_pepper(), norm.encode(), hashlib.sha256).hexdigest()


def verify_last4(candidate: str, stored_hash: str) -> bool:
    """Constant-time comparison of a candidate last 4 against a stored digest.

    Malformed input returns False (never raises), so callers can't tell a
    malformed answer from a wrong one.
    """
    norm = normalize_last4(candidate)
    if norm is None or not stored_hash:
        # Still do a comparison so timing does not reveal the malformed path.
        hmac.compare_digest("0" * 64, "1" * 64)
        return False
    computed = hmac.new(_pepper(), norm.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, stored_hash)

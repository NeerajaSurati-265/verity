"""Server-side state for one phone call.

The verified client id is the key that unlocks client data. It lives in a
private slot with no public setter. Only `Tools.verify_caller` can set it,
because only `verity.tools` imports the capability object `_VERIFY_CAPABILITY`.
The LLM never sees or chooses a client id.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Callable

import psycopg

NowFn = Callable[[], datetime]

# Capability object. `verity.tools` imports it; nothing else should.
_VERIFY_CAPABILITY = object()

MAX_VERIFY_ATTEMPTS = 2


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_phone(raw: str) -> str:
    """Best-effort E.164 for US numbers. Unknown formats are returned stripped.

    Used only for the caller ID supplied by the telephony layer (or the chat
    CLI), never for a number spoken by the caller.
    """
    s = (raw or "").strip()
    digits = re.sub(r"\D", "", s)
    if s.startswith("+") and 8 <= len(digits) <= 15:
        return "+" + digits
    if len(digits) == 10:
        return "+1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return "+" + digits
    return s


class CallSession:
    """One call. Create with `CallSession.open(...)`, which writes call_logs."""

    def __init__(self, call_id: str, firm_id: int, caller_number: str):
        self.call_id = call_id
        self.firm_id = firm_id
        self.caller_number = caller_number
        self.failed_attempts = 0
        self.general_only = False
        self.refusal_count = 0
        self.flagged = False
        self.ended = False
        self.callbacks_booked = 0
        # Names the caller mentioned during the call (filled in phase 2, R1).
        self.mentioned_names: set[str] = set()
        # Raw caller turns, for the guard's echo rule (R1). Kept in memory only.
        self.caller_turns: list[str] = []
        self.__client_id: int | None = None  # name-mangled: no outside writes

    # --- verified identity (read-only from outside) -------------------------
    @property
    def verified_client_id(self) -> int | None:
        return self.__client_id

    @property
    def is_verified(self) -> bool:
        return self.__client_id is not None

    def _set_verified(self, client_id: int, capability: object) -> None:
        if capability is not _VERIFY_CAPABILITY:
            raise PermissionError("only Tools.verify_caller may set the verified client")
        if self.__client_id is not None:
            raise RuntimeError("session already verified")
        self.__client_id = client_id

    _WRITE_ONCE = ("call_id", "firm_id", "caller_number")

    def __setattr__(self, name: str, value) -> None:
        # Block the obvious bypasses: session.verified_client_id = 5, etc.
        if name in ("verified_client_id", "is_verified", "client_id"):
            raise AttributeError(f"{name} cannot be set directly")
        # The caller ID is the anchor for verification and callbacks: it is
        # fixed when the call opens and can never be changed afterwards.
        if name in self._WRITE_ONCE and name in self.__dict__:
            raise AttributeError(f"{name} is fixed for the life of the call")
        super().__setattr__(name, value)

    def record_caller_turn(self, text: str, names: set[str]) -> None:
        """Remember what the caller said and the names it mentioned (R1)."""
        self.caller_turns.append((text or "")[:2000])
        self.mentioned_names.update(names)

    # --- lifecycle -----------------------------------------------------------
    @classmethod
    def open(cls, conn: psycopg.Connection, firm_id: int, caller_number: str,
             now_fn: NowFn = utc_now, call_id: str | None = None) -> "CallSession":
        session = cls(call_id or f"call_{uuid.uuid4().hex}", firm_id, normalize_phone(caller_number))
        with conn.transaction():
            conn.execute(
                "INSERT INTO call_logs (firm_id, call_id, caller_number, started_at) VALUES (%s, %s, %s, %s)",
                (firm_id, session.call_id, session.caller_number, now_fn()),
            )
        return session

    def close(self, conn: psycopg.Connection, now_fn: NowFn = utc_now,
              summary: str | None = None) -> None:
        if self.ended:
            return
        with conn.transaction():
            conn.execute(
                "UPDATE call_logs SET ended_at = %s, summary = COALESCE(%s, summary),"
                " flagged = flagged OR %s WHERE call_id = %s",
                (now_fn(), summary, self.flagged, self.call_id),
            )
        self.ended = True

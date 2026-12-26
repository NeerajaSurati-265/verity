"""The live card beside the conversation: what this caller is putting together, for all six.

    draft    -> built up from checked tool data while the caller talks ("Not placed yet")
    waiting  -> the code-written read-back was spoken ("Waiting for your yes")
    placed   -> written to the database after a clear yes, with its reference
    a no, or a change -> back to draft; nothing was written

A card is made only from this call's own cart, draft and pending action, so it cannot hold anyone else's record.
Every text on it passes the output guard; a line the guard would block is left out.
"""

from __future__ import annotations

from dataclasses import dataclass, field

Rows = dict[str, str]          # label -> value, in order

NOUN = {"pizza": "Your order", "dental": "Your appointment", "hotel": "Your stay", "repair": "Your repair", "lender": "Your account", "cpa": "Your request"}
TITLES = {"place_order": "Your order", "book": "New appointment", "reschedule": "Move appointment", "cancel": "Cancel appointment",
          "book_room": "Room booking", "order_room_service": "Room service", "request_late_checkout": "Late checkout",
          "request_housekeeping": "Housekeeping", "book_repair_dropoff": "Repair drop-off", "add_note_to_ticket": "Note for the technician",
          "request_callback": "Call back", "send_payment_link": "Payment link", "promise_to_pay": "Promise to pay",
          "schedule_callback": "Call back"}
DONE = {"place_order": "Placed", "book": "Booked", "reschedule": "Moved", "cancel": "Cancelled", "book_room": "Booked",
        "book_repair_dropoff": "Booked", "add_note_to_ticket": "Added", "send_payment_link": "Link sent",
        "promise_to_pay": "Noted, not paid yet", "schedule_callback": "Scheduled"}          # everything else: "Requested"


@dataclass
class CardState:
    """What an engine keeps between turns."""
    draft: Rows = field(default_factory=dict)
    kind: str | None = None                 # the action the draft is heading for, once known
    done: dict | None = None                # {"kind", "rows", "ref"} of the last committed action

    def proposed(self, kind: str, rows: Rows) -> None:
        self.kind, self.draft, self.done = kind, dict(rows), None

    def add(self, **rows) -> None:
        """New draft lines (None = leave out). Starting something new clears the finished card."""
        new = {k.replace("_", " "): str(v) for k, v in rows.items() if v}
        if new:
            self.done = None
            self.draft |= new

    def committed(self, kind: str, ref: str | None) -> None:
        self.done = {"kind": kind, "rows": self.draft, "ref": ref}
        self.draft, self.kind = {}, None


def snapshot(state: CardState, business: str, pending_kind: str | None, live_rows: Rows, passes_guard) -> dict | None:
    """The card to show now, or None when there is nothing yet. `passes_guard(text) -> bool`."""
    if pending_kind:
        phase, kind, rows, ref = "waiting", pending_kind, state.draft, None
    elif state.done and not live_rows:
        phase, kind, rows, ref = "placed", state.done["kind"], state.done["rows"], state.done["ref"]
    else:
        phase, kind, rows, ref = "draft", state.kind, live_rows or state.draft, None
        if not rows:
            return None
    shown = [{"label": k, "value": v} for k, v in rows.items() if passes_guard(f"{k}: {v}")]
    return {"state": phase, "title": TITLES.get(kind or "", NOUN[business]), "rows": shown, "ref": ref,
            "status": {"draft": "Not placed yet", "waiting": "Waiting for your yes"}.get(phase) or DONE.get(kind, "Requested")}

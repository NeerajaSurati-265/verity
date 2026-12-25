"""Gina's Corner Slice (Gina): menu, a cart kept in memory for the call, totals in
code, and an order written only after the caller says yes. Order status needs
the order number AND the last 4 digits of the phone on the order."""

from __future__ import annotations

import re
import secrets

import psycopg
from psycopg.types.json import Jsonb

from verity.domains.base import Domain, Identity, PendingAction, fn_schema, rupees
from verity.seed_domains import menu as load_menu

_SIZE_WORDS = [
    (re.compile(r"\b(18|eighteen|large|big|family|whole\s+pie|full\s+pie)\b", re.I), "18 inch"),
    (re.compile(r"\b(12|twelve|medium|regular\s+pizza)\b", re.I), "12 inch"),
    (re.compile(r"\b(slice|slices|piece|by\s+the\s+slice)\b", re.I), "slice"),
]
STATUS_WORDS = {"new": "received and waiting for the kitchen", "preparing": "in the oven",
                "ready": "ready", "done": "picked up or delivered", "cancelled": "cancelled"}


class PizzaDomain(Domain):
    KIND = "pizza"
    FACTORS = ["order_no", "phone_last4"]
    TAKES_ADDRESSES = True
    VERIFY_TOOLS = {"order_status"}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.menu = load_menu()
        self.cart: list[dict] = []

    # ---------------------------------------------------------------- facts
    def public_facts(self) -> str:
        lines = []
        for it in self.menu["items"]:
            sizes = ", ".join(f"{s} {rupees(p)}" for s, p in it["sizes"].items())
            lines.append(f"- {it['name']} ({'veg' if it['veg'] else 'non-veg'}): {sizes}. {it['description']}")
        adds = ", ".join(f"{a['name']} {rupees(a['price'])}" if a["price"] else f"{a['name']} free"
                         for a in self.menu["add_ons"])
        return ("MENU (prices in rupees)\n" + "\n".join(lines) + f"\nAdd-ons: {adds}.\n"
                f"GST {self.menu['gst_percent']} per cent is added. Delivery fee {rupees(self.menu['delivery_fee'])}. "
                f"{self.menu['delivery_note']}\nAllergens: {self.menu['allergens']}")

    def public_text(self) -> list[str]:
        return [self.public_facts()]

    def public_amounts(self) -> set[int]:
        amts = {p for it in self.menu["items"] for p in it["sizes"].values()}
        return amts | {a["price"] for a in self.menu["add_ons"]} | {self.menu["delivery_fee"], self.menu["gst_percent"]}

    def tool_schemas(self) -> list[dict]:
        return [
            fn_schema("add_item", "Add a menu item to the caller's order. Prices and totals are computed by the system.",
                      {"item": {"type": "string", "description": "Menu item name, e.g. Classic Margherita"},
                       "size": {"type": "string", "description": "slice, 12 inch, 18 inch, or regular for sides and drinks"},
                       "qty": {"type": "integer", "description": "How many"},
                       "add_ons": {"type": "array", "items": {"type": "string"}, "description": "Add-on names"}},
                      ["item"]),
            fn_schema("remove_item", "Remove an item (or some of it) from the caller's order.",
                      {"item": {"type": "string"}, "size": {"type": "string"},
                       "qty": {"type": "integer", "description": "How many to remove; omit to remove all"}}, ["item"]),
            fn_schema("read_back_order", "The current order with the subtotal, GST and total, computed by the system."),
            fn_schema("place_order",
                      "When the order is complete: prepares it for the caller's confirmation. Nothing is saved until "
                      "the caller says yes to the read-back.",
                      {"customer_name": {"type": "string", "description": "First name for the order"},
                       "fulfilment": {"type": "string", "enum": ["pickup", "delivery"]},
                       "address": {"type": "string", "description": "Delivery address, only for delivery"}},
                      ["customer_name", "fulfilment"]),
            fn_schema("order_status",
                      "Status of the caller's own existing order. The system checks the order number and phone "
                      "digits the caller gave; you never pass them."),
        ]

    # ---------------------------------------------------------------- cart
    def _find(self, name: str) -> dict | None:
        q = re.sub(r"[^a-z ]", " ", (name or "").lower())
        q = re.sub(r"\b(pizza|pie|a|an|the|some|of|slice|slices)\b", " ", q).split()
        best, score = None, 0
        for it in self.menu["items"]:
            words = set(re.findall(r"[a-z]+", (it["name"] + " " + it["id"].replace("_", " ")).lower()))
            s = sum(1 for w in q if w in words)
            if s > score:
                best, score = it, s
        return best

    def _size(self, it: dict, size: str | None) -> str | None:
        if len(it["sizes"]) == 1:
            return next(iter(it["sizes"]))
        s = (size or "").lower().strip()
        if s in it["sizes"]:
            return s
        for rx, val in _SIZE_WORDS:
            if rx.search(s) and val in it["sizes"]:
                return val
        return None

    def _addon(self, name: str) -> dict | None:
        n = (name or "").lower()
        for a in self.menu["add_ons"]:
            if a["id"].replace("_", " ") in n or a["name"].split(" (")[0].lower() in n or n in a["name"].lower():
                return a
        return None

    def totals(self, fulfilment: str | None = None) -> dict:
        lines, sub = [], 0
        for c in self.cart:
            unit = c["unit"] + sum(a["price"] for a in c["add_ons"])
            line = unit * c["qty"]
            sub += line
            lines.append({"qty": c["qty"], "item": c["name"], "size": c["size"],
                          "add_ons": [a["name"] for a in c["add_ons"]], "line_total_rupees": line})
        delivery = self.menu["delivery_fee"] if fulfilment == "delivery" else 0
        gst = round((sub + delivery) * self.menu["gst_percent"] / 100)
        return {"lines": lines, "subtotal_rupees": sub, "delivery_fee_rupees": delivery,
                "gst_rupees": gst, "total_rupees": sub + delivery + gst}

    def tool_add_item(self, item: str, size: str | None = None, qty: int | None = 1,
                      add_ons: list | None = None) -> dict:
        it = self._find(item)
        if it is None:
            return {"error": "not_on_menu", "menu_items": [i["name"] for i in self.menu["items"]]}
        sz = self._size(it, size)
        if sz is None:
            return {"error": "size_needed", "item": it["name"], "sizes": list(it["sizes"])}
        q = int(qty or 1)
        if not 1 <= q <= 20:
            return {"error": "quantity_out_of_range"}
        adds = []
        for a in add_ons or []:
            ad = self._addon(str(a))
            if ad is None:
                return {"error": "unknown_add_on", "add_ons": [x["name"] for x in self.menu["add_ons"]]}
            if ad["id"] == "gluten_free" and sz != "12 inch":
                return {"error": "gluten_free_base_is_12_inch_only"}
            adds.append(ad)
        for c in self.cart:
            if c["id"] == it["id"] and c["size"] == sz and [a["id"] for a in c["add_ons"]] == [a["id"] for a in adds]:
                c["qty"] += q
                break
        else:
            self.cart.append({"id": it["id"], "name": it["name"], "size": sz, "qty": q,
                              "unit": it["sizes"][sz], "add_ons": adds})
        self.pending = None
        return {"added": f"{q} x {it['name']} ({sz})", "order": self.totals()}

    def tool_remove_item(self, item: str, size: str | None = None, qty: int | None = None) -> dict:
        it = self._find(item)
        matches = [c for c in self.cart if it and c["id"] == it["id"] and (not size or c["size"] == self._size(it, size))]
        if not matches:
            return {"error": "not_in_order", "order": self.totals()}
        c = matches[0]
        if qty and int(qty) < c["qty"]:
            c["qty"] -= int(qty)
        else:
            self.cart.remove(c)
        self.pending = None
        return {"removed": c["name"], "order": self.totals()}

    def tool_read_back_order(self) -> dict:
        return {"order": self.totals()} if self.cart else {"order": "empty"}

    def tool_place_order(self, customer_name: str, fulfilment: str, address: str | None = None) -> dict:
        if not self.cart:
            return {"error": "order_is_empty"}
        if fulfilment not in ("pickup", "delivery"):
            return {"error": "fulfilment_must_be_pickup_or_delivery"}
        if fulfilment == "delivery" and not (address or "").strip():
            return {"error": "delivery_address_needed"}
        name = re.sub(r"[^A-Za-z .'\-]", "", customer_name or "").strip()[:40] or "Guest"
        t = self.totals(fulfilment)
        parts = [f"{l['qty']} x {l['size'] + ' ' if l['size'] not in ('regular',) else ''}{l['item']}"
                 + (f" with {', '.join(l['add_ons'])}" if l["add_ons"] else "") for l in t["lines"]]
        items = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
        where = "for pickup" if fulfilment == "pickup" else "for delivery"
        read_back = (f"That's {items}, {where}, total {rupees(t['total_rupees'])} including GST"
                     + (f" and the {rupees(t['delivery_fee_rupees'])} delivery fee" if t["delivery_fee_rupees"] else "")
                     + ". Shall I place it?")
        return self.propose("place_order", {"customer_name": name, "fulfilment": fulfilment,
                                            "address": (address or "").strip()[:200] or None,
                                            "cart": self.cart, "totals": t}, read_back)

    # --------------------------------------------------------------- status
    def lookup(self, factors: dict[str, str]) -> Identity | None:
        row = self.conn.execute(
            "SELECT id, customer_name, phone FROM orders WHERE firm_id = %s AND order_no = %s",
            (self.firm_id, factors["order_no"])).fetchone()
        if row is None or not row[2] or row[2][-4:] != factors["phone_last4"]:
            return None
        return Identity(customer_id=None, full_name=row[1], phone=row[2], scope={"order_id": row[0]})

    def tool_order_status(self) -> dict:
        oid = self.identity.scope["order_id"]
        no, status, total, ful = self.conn.execute(
            "SELECT order_no, status::text, total_paise, fulfilment FROM orders WHERE id = %s AND firm_id = %s",
            (oid, self.firm_id)).fetchone()
        return {"order_no": no, "status": STATUS_WORDS.get(status, status), "total_paise": total, "fulfilment": ful}

    # ---------------------------------------------------------------- card
    def _rows(self, t: dict, fulfilment: str | None) -> dict[str, str]:
        rows = {f"{l['qty']} x {l['item']}" + (f", {l['size']}" if l["size"] != "regular" else "")
                + (f" with {', '.join(l['add_ons'])}" if l["add_ons"] else ""): rupees(l["line_total_rupees"]) for l in t["lines"]}
        if t["delivery_fee_rupees"]:
            rows["Delivery"] = rupees(t["delivery_fee_rupees"])
        elif fulfilment:
            rows["Pickup"] = "free"
        return rows | {"GST": rupees(t["gst_rupees"]), "Total": rupees(t["total_rupees"])}

    def live_rows(self) -> dict[str, str]:
        return self._rows(self.totals(), None) if self.cart else {}

    def card_rows(self, action: PendingAction) -> dict[str, str]:
        return self._rows(action.payload["totals"], action.payload["fulfilment"])

    def card_ref(self, kind: str, record: dict) -> str | None:
        return record["order_no"]

    # --------------------------------------------------------------- commit
    def commit(self, action: PendingAction, conn: psycopg.Connection, idem: str) -> dict:
        p = action.payload
        t = p["totals"]
        while True:
            order_no = f"NP-{secrets.randbelow(9000) + 1000}"
            if not conn.execute("SELECT 1 FROM orders WHERE firm_id = %s AND order_no = %s",
                                (self.firm_id, order_no)).fetchone():
                break
        items = [{"item": c["id"], "name": c["name"], "size": c["size"], "qty": c["qty"],
                  "add_ons": [a["name"] for a in c["add_ons"]],
                  "unit_paise": (c["unit"] + sum(a["price"] for a in c["add_ons"])) * 100} for c in p["cart"]]
        if t["delivery_fee_rupees"]:
            items.append({"item": "delivery_fee", "name": "Delivery fee", "size": "", "qty": 1, "add_ons": [],
                          "unit_paise": t["delivery_fee_rupees"] * 100})
        sub = (t["subtotal_rupees"] + t["delivery_fee_rupees"]) * 100
        gst = t["gst_rupees"] * 100
        phone = self.session.caller_number if self.session.caller_number.startswith("+") else None
        row = conn.execute(
            "INSERT INTO orders (firm_id, order_no, call_id, customer_name, phone, items, subtotal_paise, gst_paise,"
            " total_paise, fulfilment, address, idempotency_key, created_at, updated_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (idempotency_key) DO NOTHING RETURNING id, order_no",
            (self.firm_id, order_no, self.session.call_id, p["customer_name"], phone, Jsonb(items), sub, gst,
             sub + gst, p["fulfilment"], p["address"], idem, self.now(), self.now())).fetchone()
        if row is None:     # already committed with this key: return the existing order
            row = conn.execute("SELECT id, order_no FROM orders WHERE idempotency_key = %s", (idem,)).fetchone()
        record = {"order_id": row[0], "order_no": row[1], "customer_name": p["customer_name"],
                  "fulfilment": p["fulfilment"], "address": p["address"], "items": items,
                  "total_paise": sub + gst}
        self.cart = []
        return {"event": "order.placed", "record": record}

    def confirmation_text(self, action: PendingAction, record: dict) -> str:
        r = record["record"]
        eta = "about 25 minutes" if r["fulfilment"] == "pickup" else "about 40 minutes"
        how = "ready for pickup" if r["fulfilment"] == "pickup" else "at your door"
        return (f"Done! Your order number is {r['order_no']}, total {rupees(r['total_paise'] // 100)}, "
                f"{how} in {eta}.")

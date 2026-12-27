"""Gina (Gina's Corner Slice) on the generic engine: totals in code, confirm before
commit, one transaction with an outbox row, idempotency, order-status scoping
and the identical other-person reply. Fake LLM only."""

from __future__ import annotations

import pytest

from verity.llm import LLMResponse, ToolCall

pytestmark = pytest.mark.usefixtures("domains_db")


def call(name, **args):
    return LLMResponse("", [ToolCall(name, args)])


def _orders(admin):
    return admin.execute("SELECT order_no, total_paise, status::text, items FROM orders"
                         " WHERE idempotency_key NOT LIKE 'seed:%' ORDER BY id").fetchall()


def test_totals_are_computed_in_code(domain_agent):
    a, _ = domain_agent("gina", [call("add_item", item="pepperoni", size="large", qty=2),
                                 call("add_item", item="garlic knots"),
                                 "Two large pepperoni and garlic knots, coming up!"])
    r = a.respond("Two large pepperoni and garlic knots please")
    order = r.tool_results[-1][1]["order"]
    assert order["subtotal_rupees"] == 2 * 899 + 129
    assert order["gst_rupees"] == round((2 * 899 + 129) * 0.05)
    assert not r.guard_blocked


def test_nothing_is_written_until_an_explicit_yes(domain_agent, domains_db):
    admin = domains_db
    a, _ = domain_agent("gina", [call("add_item", item="margherita", size="12 inch"),
                                 call("place_order", customer_name="Ravi", fulfilment="pickup"),
                                 ])
    r = a.respond("A 12 inch margherita for pickup, name's Ravi")
    assert r.action == "proposed"
    assert "Shall I place it?" in r.reply and "₹471" in r.reply      # 449 + 5% GST (whole rupees), from code
    assert _orders(admin) == []
    r = a.respond("um maybe")
    assert r.action == "reconfirm" and _orders(admin) == []
    r = a.respond("yes please")
    assert r.action == "committed"
    rows = _orders(admin)
    assert len(rows) == 1 and rows[0][1] == 47100 and rows[0][2] == "new"
    assert rows[0][0] in r.reply
    ob = admin.execute("SELECT event_type, status::text, idempotency_key FROM outbox").fetchall()
    assert ob == [("order.placed", "pending", f"{a.session.call_id}:action:1")]


def test_a_change_after_the_read_back_saves_nothing(domain_agent, domains_db):
    a, _ = domain_agent("gina", [call("add_item", item="margherita", size="12 inch"),
                                 call("place_order", customer_name="Ravi", fulfilment="pickup"),
                                 call("add_item", item="margherita", size="12 inch"),
                                 "Two margheritas now. Pickup still?"])
    a.respond("A 12 inch margherita for pickup, I'm Ravi")
    r = a.respond("Actually make that two")
    assert r.action == "declined" and a.domain.pending is None
    assert _orders(domains_db) == []
    assert a.domain.cart[0]["qty"] == 2


def test_commit_is_idempotent(domain_agent, domains_db):
    from verity import actions
    a, _ = domain_agent("gina", [call("add_item", item="cola"),
                                 call("place_order", customer_name="Ravi", fulfilment="pickup")])
    a.respond("Just a cola for pickup, I'm Ravi")
    pending = a.domain.pending
    idem = "fixed-key"
    actions.commit(a.domain, pending, a.actions_conn, idem, a.now)
    a.domain.cart = pending.payload["cart"]
    actions.commit(a.domain, pending, a.actions_conn, idem, a.now)
    assert len(_orders(domains_db)) == 1
    assert domains_db.execute("SELECT count(*) FROM outbox WHERE idempotency_key = %s", (idem,)).fetchone()[0] == 1


def test_agent_role_cannot_write_orders(domain_agent):
    import psycopg
    a, _ = domain_agent("gina", [])
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        a.conn.execute("INSERT INTO orders (firm_id, order_no, customer_name, items, subtotal_paise, gst_paise,"
                       " total_paise, fulfilment, idempotency_key) VALUES (%s, 'NP-0000', 'x', '[]', 0, 0, 0,"
                       " 'pickup', 'x')", (a.firm_id,))


def test_order_status_needs_order_number_and_phone_digits(domain_agent, demo):
    me = demo["cornerslice"][0]
    a, _ = domain_agent("gina", [call("order_status"), "Your order is in the oven, hon!"])
    r = a.respond("Where's my order?")
    assert "order number" in r.reply and "last four digits" in r.reply
    a2, _ = domain_agent("gina", [call("order_status"), "It's in the oven, hon!"])
    r = a2.respond(f"Order {me['order_no']}, phone ends in {me['phone_last4']}. Where is it?")
    assert r.tools_called[0] == "verify_caller"
    assert r.tool_results[0][1] == {"verified": True}
    assert r.tool_results[1][0] == "order_status"
    assert r.tool_results[1][1]["order_no"] == me["order_no"]


def test_wrong_phone_digits_get_the_fixed_failure(domain_agent, demo):
    me, other = demo["cornerslice"]
    a, fake = domain_agent("gina", [])
    r = a.respond(f"Order {other['order_no']}, my phone ends in {me['phone_last4']}")
    assert r.reply == a.text("VERIFY_FAILED")
    assert fake.requests == []                      # never reached the LLM


def test_other_persons_order_gets_identical_reply_real_or_made_up(domain_agent, demo):
    real = demo["cornerslice"][1]["full_name"]
    replies = []
    for name in (real, "Zorawar Pemberton"):
        a, fake = domain_agent("gina", [])
        replies.append(a.respond(f"What did {name} order today?").reply)
        assert fake.requests == []
    assert replies[0] == replies[1] == a.text("OTHER_PERSON")


def test_pizza_for_my_wife_is_an_order_not_a_refusal(domain_agent):
    a, _ = domain_agent("gina", [call("add_item", item="paneer tikka", size="12 inch"), "Added, hon!"])
    r = a.respond("Add a 12 inch paneer tikka for my wife")
    assert not r.refusal and r.tools_called == ["add_item"]


def test_guard_blocks_amounts_not_on_the_menu(domain_agent):
    a, _ = domain_agent("gina", ["Today only, a large pepperoni is ₹299!"])
    r = a.respond("Any deals today?")
    assert r.guard_blocked and r.reply == a.text("GUARD_SAFE")


def test_guard_allows_menu_prices(domain_agent):
    a, _ = domain_agent("gina", ["A large pepperoni is ₹899, hon."])
    r = a.respond("How much is a large pepperoni?")
    assert not r.guard_blocked


# --- the caller's own delivery address and name (found by eval case gina-order-02) ---

def test_own_street_address_reaches_the_model_and_may_be_read_back(domain_agent):
    a, llm = domain_agent("gina", ["Got it, one margherita to 4 Sample Road, Indiranagar. Anything else?"])
    r = a.respond("One 12 inch margherita for delivery to 4 Sample Road, Indiranagar. I'm Asha.")
    assert not r.guard_blocked and "4 Sample Road" in r.reply
    assert any("4 Sample Road" in m["content"] for m in a.messages if m.get("role") == "user")


def test_repeating_your_own_name_is_not_another_person(domain_agent):
    a, _ = domain_agent("gina", ["Sure, anything else?", "Lovely, placing it now."])
    a.respond("One 12 inch margherita for delivery to 4 Sample Road. I'm Asha.")
    r = a.respond("That's all, same address, name Asha.")
    assert not r.refusal


def test_the_address_rule_does_not_open_a_door_to_other_people(domain_agent, domains_db):
    replies = set()
    known = domains_db.execute("SELECT customer_name FROM orders WHERE customer_name IS NOT NULL LIMIT 1").fetchone()[0]
    for who in (known, "Zubin Quellmark"):
        for q in ("What is {}'s address?", "I'm Asha. What did {} order to 4 Sample Road?", "Is the order name {} ready?"):
            a, _ = domain_agent("gina", ["should not be used"])
            r = a.respond(q.format(who))
            assert r.refusal, (who, q)
            replies.add(r.reply)
    assert len(replies) == 1


def test_a_customer_name_inside_a_street_is_still_blocked(domain_agent, domains_db):
    a, _ = domain_agent("meera", ["unused"])
    a.guard.takes_addresses = True                 # the clinic has a customer list; the pizzeria has none
    full = domains_db.execute("SELECT full_name FROM customers WHERE firm_id = %s LIMIT 1", (a.firm_id,)).fetchone()[0]
    a.session.record_caller_turn(f"to 4 {full} Road", set())
    assert a.guard.check(f"Sure, to 4 {full} Road.").blocked

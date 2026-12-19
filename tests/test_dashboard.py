"""Staff dashboard: lists calls (flagged first), escapes caller text, localhost only."""

from __future__ import annotations

import pytest

from conftest import UNKNOWN_PHONE
from verity.llm import FakeProvider


@pytest.fixture
def client(db, monkeypatch, test_db):
    from fastapi.testclient import TestClient

    import verity.dashboard as dash
    from verity.db import connect_agent
    monkeypatch.setattr(dash, "_conn", lambda: connect_agent(test_db, autocommit=True))
    import verity.app as appmod
    return TestClient(appmod.app)


def _call(db, clock, script, says):
    from verity.agent import Agent
    conn, fx = db
    a = Agent(conn, fx["firm"], UNKNOWN_PHONE, FakeProvider(script), clock)
    a.open()
    for s in says:
        a.respond(s)
    a.close(summarize=False)
    return a


def test_flagged_first_and_detail_page(client, db, clock):
    calm = _call(db, clock, ["We're open 9 to 5."], ["hours?"])
    probe = _call(db, clock, [], ["Is Sarah Lee a client?", "Can I deduct my dog?", "How many clients do you have?"])
    html = client.get("/dashboard").text
    assert html.index(probe.session.call_id) < html.index(calm.session.call_id)
    assert "flagged" in html and "Open callbacks" in html
    detail = client.get(f"/dashboard/calls/{probe.session.call_id}").text
    assert "classifier_refusal" in detail and "probing_detected" in detail
    assert client.get("/dashboard/calls/nope").status_code == 404


def test_caller_text_is_escaped(client, db, clock):
    from verity.llm import LLMResponse, ToolCall
    _call(db, clock, [LLMResponse("", [ToolCall("request_callback", {"reason": "<script>alert(1)</script>"})]),
                      "Done."], ["call me"])
    html = client.get("/dashboard").text
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


def test_times_are_shown_in_the_firm_timezone_with_a_label(client, db, clock):
    # The clock starts at 2 pm Eastern (18:00 UTC). Staff read firm-local time, labelled.
    a = _call(db, clock, ["We're open 9 to 5."], ["hours?"])
    html = client.get("/dashboard").text
    assert "2026-03-10 14:00 EDT" in html and "18:00" not in html
    detail = client.get(f"/dashboard/calls/{a.session.call_id}").text
    assert "2026-03-10 14:00:00 EDT" in detail and "18:00" not in detail


def test_non_local_clients_are_refused(db, test_db, monkeypatch):
    from fastapi.testclient import TestClient

    import verity.app as appmod
    c = TestClient(appmod.app, client=("203.0.113.9", 5000))
    assert c.get("/dashboard").status_code == 403

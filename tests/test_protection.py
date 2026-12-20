"""Demo protection: rate limits, the 5-minute cap, the daily cap and the off switch (no API calls)."""

import pytest

from verity import protection, usage


def test_sliding_window_limiter():
    t = [0.0]
    rl = protection.RateLimiter(clock=lambda: t[0])
    assert all(rl.allow("b", "ip", 3, 60) for _ in range(3))
    assert not rl.allow("b", "ip", 3, 60)
    assert rl.allow("b", "other-ip", 3, 60)
    t[0] = 61
    assert rl.allow("b", "ip", 3, 60)


def test_break_reasons(monkeypatch, tmp_path):
    monkeypatch.setenv("USAGE_FILE", str(tmp_path / "u.json"))
    monkeypatch.delenv("USAGE_DISABLED", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_DAILY_CAP", raising=False)
    monkeypatch.setenv("DEMO_ENABLED", "1")
    assert protection.break_reason(False) is None
    monkeypatch.setenv("GEMINI_DAILY_CAP", "2")
    usage.count("gemini", 2)
    assert protection.break_reason(False) == "daily_cap"
    assert protection.break_reason(True) is None              # own key skips the shared cap
    monkeypatch.setenv("DEMO_ENABLED", "0")
    assert protection.break_reason(True) == "disabled"


def test_visitor_uses_forwarded_for_only_behind_a_trusted_proxy(monkeypatch):
    h = {"x-forwarded-for": "203.0.113.9, 10.0.0.1"}
    monkeypatch.delenv("TRUST_PROXY", raising=False)
    assert protection.visitor(h, "10.0.0.1") == "10.0.0.1"
    monkeypatch.setenv("TRUST_PROXY", "1")
    assert protection.visitor(h, "10.0.0.1") == "203.0.113.9"


@pytest.fixture
def client(monkeypatch, test_db):
    from fastapi.testclient import TestClient

    import verity.app as app_mod
    from tests.test_voice_stream import FakeSTT, FakeTTS
    from verity.llm import FakeProvider, LLMResponse
    from verity.voice import providers
    monkeypatch.setenv("POSTGRES_DB", test_db)
    monkeypatch.setattr(protection, "LIMITER", protection.RateLimiter())
    monkeypatch.setattr(app_mod, "default_provider", lambda *a, **k: FakeProvider([LLMResponse("Okay.")] * 50))
    monkeypatch.setattr(providers, "make_stt", lambda *a, **k: FakeSTT(""))
    monkeypatch.setattr(providers, "make_tts", lambda *a, **k: FakeTTS())
    return TestClient(app_mod.app)


def test_switched_off_demo_shows_the_break(client, monkeypatch, domains_db):
    monkeypatch.setenv("DEMO_ENABLED", "0")
    with client.websocket_connect("/ws/talk/max") as ws:
        assert ws.receive_json() == {"type": "break", "reason": "disabled"}


def test_too_many_calls_from_one_visitor(client, monkeypatch, domains_db):
    monkeypatch.setenv("DEMO_ENABLED", "1")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("DEMO_CALLS_PER_HOUR", "1")
    with client.websocket_connect("/ws/talk/max") as ws:
        assert ws.receive_json()["type"] == "sentence"
        ws.send_json({"type": "hangup"})
    with client.websocket_connect("/ws/talk/max") as ws:
        assert ws.receive_json() == {"type": "break", "reason": "rate_limit"}


def test_call_time_cap(client, monkeypatch, domains_db):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("DEMO_MAX_CALL_SECONDS", "1")
    with client.websocket_connect("/ws/talk/max") as ws:
        seen = []
        while not seen or seen[-1].get("type") != "break":
            seen.append(ws.receive_json())
        assert seen[-1] == {"type": "break", "reason": "time_limit"}


def test_turn_limit_says_slow_down(client, monkeypatch, domains_db):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("DEMO_TURNS_PER_MINUTE", "1")
    with client.websocket_connect("/ws/talk/max") as ws:
        ws.send_json({"type": "text", "text": "hi"})
        ws.send_json({"type": "text", "text": "hi again"})
        while True:
            m = ws.receive_json()
            if m["type"] == "slow_down":
                break
        ws.send_json({"type": "hangup"})


def test_byok_first_message_before_the_greeting(client, monkeypatch, domains_db):
    from verity import byok
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    key = "AIza" + "C" * 35
    monkeypatch.setattr(byok, "validate", lambda k, model=None: k == key)
    with client.websocket_connect("/ws/talk/max?byok=1") as ws:
        ws.send_json({"type": "byok", "key": key})
        assert ws.receive_json() == {"type": "byok", "ok": True}
        assert ws.receive_json()["type"] == "sentence"
        ws.send_json({"type": "hangup"})


def test_api_rate_limit_and_health(client, monkeypatch):
    monkeypatch.setenv("API_REQUESTS_PER_MINUTE", "2")
    assert client.get("/healthz").json() == {"ok": True, "db": True, "demo_enabled": True}
    codes = [client.get("/api/characters").status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert [client.post("/api/byok/check", json={"key": "x"}).status_code for _ in range(6)][-1] == 429

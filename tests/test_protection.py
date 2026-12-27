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


@pytest.fixture
def counters(monkeypatch, tmp_path):
    monkeypatch.setenv("USAGE_FILE", str(tmp_path / "u.json"))
    monkeypatch.delenv("USAGE_DISABLED", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("DEMO_ENABLED", "1")
    for p in usage.DEFAULT_CAPS:
        monkeypatch.delenv(f"{p.upper()}_DAILY_CAP", raising=False)


def test_each_counter_has_its_own_cap_and_a_safe_default(counters, monkeypatch):
    from verity.llm import LLMQuotaError
    assert all(usage.cap(p) > 0 for p in ("gemini", "gemini_stt", "gemini_tts"))
    assert usage.cap("gemini") + usage.cap("gemini_stt") < 500
    monkeypatch.setenv("GEMINI_TTS_DAILY_CAP", "1")
    usage.count("gemini_tts")
    with pytest.raises(LLMQuotaError) as e:
        usage.count("gemini_tts")
    assert e.value.daily
    usage.count("gemini")                                      # the other counters go on
    assert protection.break_reason(False) is None
    monkeypatch.setenv("GEMINI_DAILY_CAP", "oops")
    assert usage.cap("gemini") == usage.DEFAULT_CAPS["gemini"]
    monkeypatch.setenv("GEMINI_DAILY_CAP", "0")
    assert usage.remaining("gemini") is None


class _Per(Exception):
    code = 429

    def __init__(self, quota_id):
        self.details = {"error": {"details": [{"violations": [{"quotaId": quota_id}]}]}}


def _gemini(errors, **kw):
    from types import SimpleNamespace
    from verity.llm import GeminiProvider
    calls = []

    def gen(**_):
        calls.append(1)
        raise errors[min(len(calls), len(errors)) - 1]
    c = SimpleNamespace(models=SimpleNamespace(generate_content=gen))
    return GeminiProvider(model="m", client=c, sleep=lambda s: None, max_rpm=0, retries=1, **kw), calls


def test_googles_daily_429_starts_the_break_and_is_not_retried(counters):
    from verity.llm import LLMQuotaError
    day = _Per("GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    p, calls = _gemini([_Per("GenerateRequestsPerMinutePerProjectPerModel-FreeTier")])
    with pytest.raises(LLMQuotaError) as e:
        p.chat([{"role": "user", "content": "hi"}])
    assert not e.value.daily and len(calls) == 2 and protection.break_reason(False) is None
    p, calls = _gemini([day], api_key="own")
    with pytest.raises(LLMQuotaError):
        p.chat([{"role": "user", "content": "hi"}])
    assert protection.break_reason(False) is None              # a visitor's own quota is not ours
    p, calls = _gemini([day])
    with pytest.raises(LLMQuotaError) as e:
        p.chat([{"role": "user", "content": "hi"}])
    assert e.value.daily and len(calls) == 1
    assert protection.break_reason(False) == "daily_cap" and protection.break_reason(True) is None


def test_speech_daily_429_is_remembered_and_falls_back(counters):
    from types import SimpleNamespace
    from tests.test_voice_stream import FakeTTS
    from verity.voice.providers import FallbackTTS, GeminiTTS
    calls = []

    def gen(**_):
        calls.append(1)
        raise _Per("GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    t = FallbackTTS(GeminiTTS("Kore", client=SimpleNamespace(models=SimpleNamespace(generate_content=gen))), FakeTTS)
    t.synthesize("One.")
    t.synthesize("Two.")
    assert len(calls) == 1 and t.last_used == "fake-tts"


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


class _OutOfQuota:
    name, model = "gemini:test", "test"

    def __init__(self, shared):
        self.shared = shared

    def chat(self, *a, **k):
        from verity.llm import LLMQuotaError
        raise LLMQuotaError("used up", daily=True)

    def stream(self, *a, **k):
        self.chat()
        yield


def test_quota_running_out_mid_call_shows_the_break(client, monkeypatch, domains_db):
    import verity.app as app_mod
    from verity import prompts
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    for shared, reason in ((True, "daily_cap"), (False, "own_key_quota")):
        monkeypatch.setattr(app_mod, "default_provider", lambda *a, _s=shared, **k: _OutOfQuota(_s))
        with client.websocket_connect("/ws/talk/max") as ws:
            ws.send_json({"type": "text", "text": "How much is a new battery?"})
            seen = []
            while not seen or seen[-1].get("type") != "break":
                seen.append(ws.receive_json())
            assert seen[-1]["reason"] == reason
            assert any(m.get("text") == prompts.TAKING_BREAK for m in seen)
            ws.send_json({"type": "hangup"})


def test_own_key_is_used_for_speech_too(client, monkeypatch, domains_db):
    from tests.test_voice_stream import FakeSTT, FakeTTS
    from verity import byok
    from verity.voice import providers
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    key, got = "AIza" + "D" * 35, []
    monkeypatch.setattr(byok, "validate", lambda k, model=None: k == key)
    monkeypatch.setattr(providers, "make_stt", lambda p=None, k=None, dg=None, langs=None, terms=None: got.append(k) or FakeSTT(""))
    monkeypatch.setattr(providers, "make_tts", lambda c, p=None, k=None: got.append(k) or FakeTTS())
    with client.websocket_connect("/ws/talk/max?byok=1") as ws:
        ws.send_json({"type": "byok", "key": key})
        assert ws.receive_json() == {"type": "byok", "ok": True}
        assert ws.receive_json()["type"] == "sentence"
        ws.send_json({"type": "hangup"})
    assert got == [key, key]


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

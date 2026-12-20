"""Bring your own key: validated, held in memory only, never logged."""

import logging

from verity import byok

KEY = "AIza" + "B" * 35


def test_key_shape():
    assert byok.looks_like_key(KEY)
    assert not byok.looks_like_key("sk-123") and not byok.looks_like_key("")


def test_redact_removes_keys_and_key_fields():
    assert KEY not in byok.redact(f"calling with {KEY}")
    assert "secret123" not in byok.redact('headers {"x-goog-api-key": "secret123"}')
    assert "secret123" not in byok.redact("api_key=secret123 ok")


def test_log_filter_redacts_keys(caplog):
    byok.install_log_filter()
    lg = logging.getLogger("uvicorn.error")
    lg.addFilter(byok.KeyRedactingFilter())
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        lg.info("ws message %s", {"type": "byok", "key": KEY})
    assert KEY not in caplog.text and "[key]" in caplog.text


def test_validate_rejects_bad_shape_without_a_network_call(monkeypatch):
    import google.genai as genai
    monkeypatch.setattr(genai, "Client", lambda **k: (_ for _ in ()).throw(AssertionError("no call")))
    assert byok.validate("not-a-key") is False


def test_validate_uses_one_cheap_call(monkeypatch):
    import google.genai as genai
    calls = []

    class Models:
        def get(self, model):
            calls.append(model)

    class Client:
        def __init__(self, api_key, http_options):
            assert api_key == KEY
            self.models = Models()
    monkeypatch.setattr(genai, "Client", Client)
    assert byok.validate(KEY) is True and len(calls) == 1


def test_ws_byok_swaps_the_provider_and_never_stores_the_key(domains_db, test_db, monkeypatch):
    from fastapi.testclient import TestClient

    import verity.app as app_mod
    from verity.llm import FakeProvider
    from verity.voice import providers
    from tests.test_voice_stream import FakeSTT, FakeTTS
    monkeypatch.setenv("POSTGRES_DB", test_db)
    monkeypatch.setattr(app_mod, "default_provider", lambda *a, **k: FakeProvider([]))
    monkeypatch.setattr(providers, "make_stt", lambda *a, **k: FakeSTT(""))
    monkeypatch.setattr(providers, "make_tts", lambda *a, **k: FakeTTS())
    monkeypatch.setattr(byok, "validate", lambda key, model=None: key == KEY)
    with TestClient(app_mod.app).websocket_connect("/ws/talk/max") as ws:
        ws.send_json({"type": "byok", "key": "wrong"})
        got = []
        while not got or got[-1].get("type") != "byok":
            got.append(ws.receive_json())
        assert got[-1] == {"type": "byok", "ok": False}
        ws.send_json({"type": "byok", "key": KEY})
        while True:
            m = ws.receive_json()
            if m.get("type") == "byok":
                break
        assert m == {"type": "byok", "ok": True}
        ws.send_json({"type": "hangup"})
    dump = domains_db.execute("SELECT coalesce(string_agg(transcript::text, ''), '') FROM call_logs").fetchone()[0]
    audit = domains_db.execute("SELECT coalesce(string_agg(args_json::text || result_summary, ''), '') FROM audit_events").fetchone()[0]
    assert KEY not in dump and KEY not in audit

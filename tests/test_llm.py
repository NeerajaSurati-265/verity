"""Tests for verity.llm. The live Ollama test runs only when the server and the
configured model are available (it is reported as skipped otherwise)."""

from __future__ import annotations

import json

import pytest

from verity.llm import FakeProvider, LLMError, LLMResponse, OllamaProvider, ToolCall, parse_message


def test_parse_structured_tool_calls_with_dict_or_string_args():
    content, calls = parse_message({"content": "", "tool_calls": [
        {"function": {"name": "search_faq", "arguments": {"query": "hours"}}},
        {"function": {"name": "request_callback", "arguments": '{"reason": "x"}'}},
        {"function": {"name": "get_firm_info", "arguments": "not json"}},
    ]})
    assert content == ""
    assert [(c.name, c.arguments) for c in calls] == [
        ("search_faq", {"query": "hours"}), ("request_callback", {"reason": "x"}), ("get_firm_info", {})]


def test_parse_recovers_text_tool_call_and_strips_it_and_think_blocks():
    msg = {"content": '<think>hmm</think>Sure.<tool_call>{"name": "get_firm_info", "arguments": {}}</tool_call>'}
    content, calls = parse_message(msg)
    assert content == "Sure."
    assert calls == [ToolCall("get_firm_info", {})]


def test_parse_strips_reasoning_before_an_unpaired_closing_think_tag():
    content, calls = parse_message({"content": "Okay, the user wants hours.\n</think>\n\nWe're open 9 to 5."})
    assert content == "We're open 9 to 5." and calls == []


def test_ollama_request_disables_thinking_and_passes_tools(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "some-model")
    p = OllamaProvider(host="http://127.0.0.1:9")
    body = p.build_request([{"role": "user", "content": "hi"}], [{"type": "function"}])
    assert body["model"] == "some-model"
    assert body["think"] is False and body["stream"] is False
    assert body["tools"] == [{"type": "function"}]
    assert body["options"]["temperature"] == 0
    assert "tools" not in p.build_request([], None)


def test_model_default_is_qwen3_8b(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    assert OllamaProvider().model == "qwen3:8b"


def test_cap_hit_is_reported(monkeypatch):
    p = OllamaProvider(host="http://127.0.0.1:9")
    monkeypatch.setattr(p, "_post", lambda path, body: {"message": {"content": "x"}, "done_reason": "length"})
    assert p.chat([]).truncated is True
    monkeypatch.setattr(p, "_post", lambda path, body: {"message": {"content": "x"}, "done_reason": "stop"})
    assert p.chat([]).truncated is False


def test_unreachable_ollama_raises_llm_error():
    p = OllamaProvider(host="http://127.0.0.1:9", timeout=2)
    with pytest.raises(LLMError):
        p.chat([{"role": "user", "content": "hi"}])
    assert p.available() is False


def test_fake_provider_scripts_and_records():
    fake = FakeProvider(["hello", LLMResponse("", [ToolCall("get_firm_info", {})]),
                         lambda msgs, tools: LLMResponse(f"n={len(msgs)}")])
    assert fake.chat([{"role": "user", "content": "a"}]).content == "hello"
    assert fake.chat([]).tool_calls[0].name == "get_firm_info"
    assert fake.chat([{}, {}]).content == "n=2"
    assert len(fake.requests) == 3
    with pytest.raises(LLMError):
        fake.chat([])


def test_as_message_round_trip():
    r = LLMResponse("", [ToolCall("search_faq", {"query": "q"})])
    assert r.as_message() == {"role": "assistant", "content": "",
                              "tool_calls": [{"function": {"name": "search_faq", "arguments": {"query": "q"}}}]}


_live = OllamaProvider()


@pytest.mark.skipif(not _live.available(), reason=f"Ollama model {_live.model} not available")
def test_live_ollama_calls_a_tool():
    tools = [{"type": "function", "function": {
        "name": "get_firm_info", "description": "Office hours, address and services of the firm.",
        "parameters": {"type": "object", "properties": {}, "required": []}}}]
    r = _live.chat([
        {"role": "system", "content": "You are a receptionist. Use tools to answer. Never guess."},
        {"role": "user", "content": "What are your office hours?"},
    ], tools)
    assert [c.name for c in r.tool_calls] == ["get_firm_info"], json.dumps(r.content)
    assert "<think>" not in r.content


# ------------------------------------------------------ Gemini (offline: urlopen is stubbed)
import io
import json as _json
import urllib.error

from verity.llm import GeminiProvider, LLMError, _RateLimiter, default_provider, parse_gemini, to_gemini

KEY = "test-key-not-real"


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _stub(monkeypatch, replies):
    """Each reply is a dict (200 response) or an int status (an HTTP error)."""
    seen = []

    def urlopen(req, timeout=None):
        seen.append(req)
        r = replies.pop(0)
        if isinstance(r, tuple):
            code, body = r
            raise urllib.error.HTTPError(req.full_url, code, "err", {}, io.BytesIO(_json.dumps(body).encode()))
        return _Resp(_json.dumps(r).encode())

    monkeypatch.setattr("verity.llm.urllib.request.urlopen", urlopen)
    return seen


@pytest.fixture
def gem(monkeypatch):
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    for k in ("GEMINI_THINKING_LEVEL", "GEMINI_THINKING_BUDGET"):
        monkeypatch.delenv(k, raising=False)
    _RateLimiter._next_at = 0.0
    return GeminiProvider(model="gemini-test", api_key=KEY, max_rpm=0, sleep=lambda s: None)


def _text(t, finish="STOP"):
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": t}]}, "finishReason": finish}]}


def test_gemini_request_merges_system_messages_and_declares_tools(gem):
    from verity.agent import LLM_TOOL_SCHEMAS
    msgs = [{"role": "system", "content": "You are a receptionist."},
            {"role": "user", "content": "hours?"},
            {"role": "system", "content": "Note from the system: retry."}]
    body = gem.build_request(msgs, LLM_TOOL_SCHEMAS)
    assert body["systemInstruction"]["parts"][0]["text"] == "You are a receptionist.\n\nNote from the system: retry."
    assert body["contents"] == [{"role": "user", "parts": [{"text": "hours?"}]}]
    decls = {d["name"]: d for d in body["tools"][0]["functionDeclarations"]}
    assert set(decls) == {t["function"]["name"] for t in LLM_TOOL_SCHEMAS}
    assert "parameters" not in decls["get_my_engagement_status"]          # no-arg tool
    assert decls["search_faq"]["parameters"]["required"] == ["query"]
    assert body["generationConfig"] == {"temperature": 0, "seed": 7, "maxOutputTokens": 160,
                                        "thinkingConfig": {"thinkingBudget": 0}}


def test_gemini_model_tool_call_round_trips_with_its_signature(gem, monkeypatch):
    part = {"functionCall": {"name": "search_faq", "args": {"query": "payroll"}}, "thoughtSignature": "sig=="}
    _stub(monkeypatch, [{"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP"}]}])
    r = gem.chat([{"role": "user", "content": "payroll?"}])
    assert [(c.name, c.arguments) for c in r.tool_calls] == [("search_faq", {"query": "payroll"})]
    history = [{"role": "user", "content": "payroll?"}, r.as_message(),
               {"role": "tool", "tool_name": "search_faq", "content": '{"results": []}'}]
    _, contents = to_gemini(history)
    assert contents[1] == {"role": "model", "parts": [part]}            # signature sent back unchanged
    assert contents[2]["parts"][0] == {"functionResponse": {"name": "search_faq", "response": {"results": []}}}


def test_gemini_code_run_tool_calls_are_sent_as_text_context(gem):
    history = [{"role": "user", "content": "my last four is [redacted]"},
               {"role": "assistant", "content": "",
                "tool_calls": [{"function": {"name": "verify_caller", "arguments": {"last4": "[redacted]"}}}]},
               {"role": "tool", "tool_name": "verify_caller", "content": '{"verified": true}'}]
    _, contents = to_gemini(history)
    assert all("functionCall" not in p and "functionResponse" not in p for c in contents for p in c["parts"])
    assert "verify_caller" in contents[1]["parts"][0]["text"]
    assert '{"verified": true}' in contents[2]["parts"][0]["text"]


def test_gemini_skips_thought_parts_and_reports_max_tokens(gem, monkeypatch):
    data = {"candidates": [{"content": {"parts": [{"text": "secret reasoning", "thought": True},
                                                  {"text": "We're open 9 to 5."}]}, "finishReason": "MAX_TOKENS"}]}
    content, calls, parts, truncated = parse_gemini(data)
    assert content == "We're open 9 to 5." and truncated and calls == []
    assert all(not p.get("thought") for p in parts)
    with pytest.raises(LLMError):
        parse_gemini({"promptFeedback": {"blockReason": "SAFETY"}})


def test_gemini_key_only_in_header_never_in_url_or_error(gem, monkeypatch):
    seen = _stub(monkeypatch, [(400, {"error": {"message": "bad request"}})])
    with pytest.raises(LLMError) as e:
        gem.chat([{"role": "user", "content": "hi"}])
    req = seen[0]
    assert KEY not in req.full_url and req.get_header("X-goog-api-key") == KEY
    assert KEY not in str(e.value) and "400" in str(e.value)


def test_gemini_retries_429_using_the_server_delay_then_succeeds(monkeypatch):
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    slept = []
    p = GeminiProvider(model="gemini-test", api_key=KEY, max_rpm=0, sleep=slept.append)
    retry = {"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                                  "retryDelay": "7s"}]}}
    _stub(monkeypatch, [(429, retry), _text("ok")])
    assert p.chat([{"role": "user", "content": "hi"}]).content == "ok"
    assert slept == [8.0]


def test_gemini_gives_up_after_max_tries(monkeypatch):
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    p = GeminiProvider(model="gemini-test", api_key=KEY, max_rpm=0, max_tries=2, sleep=lambda s: None)
    _stub(monkeypatch, [(503, {}), (503, {})])
    with pytest.raises(LLMError, match="503"):
        p.chat([{"role": "user", "content": "hi"}])


def test_gemini_without_key_or_model_is_unavailable_and_raises(monkeypatch):
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    p = GeminiProvider()
    assert not p.available()
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        p.chat([{"role": "user", "content": "hi"}])


def test_rate_limiter_spaces_requests():
    _RateLimiter._next_at = 0.0
    slept, now = [], [100.0]
    for _ in range(3):
        _RateLimiter.wait(30, sleep=slept.append, clock=lambda: now[0])
    assert slept == [2.0, 4.0]                 # 30 rpm = one request every 2 s
    _RateLimiter._next_at = 0.0


def test_default_provider_follows_llm_provider(monkeypatch):
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert default_provider().name.startswith("ollama:")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    assert default_provider().name.startswith("gemini:") and default_provider().local is False
    with pytest.raises(ValueError):
        default_provider("gpt")


def test_ollama_request_never_carries_gemini_parts(monkeypatch):
    from verity.llm import OllamaProvider
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    body = OllamaProvider(model="m").build_request(
        [{"role": "assistant", "content": "", "provider_parts": [{"x": 1}]}], None)
    assert "provider_parts" not in body["messages"][0]

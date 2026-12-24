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


# ------------------------------------------------------ Gemini (offline: a fake SDK client)
from types import SimpleNamespace as NS

from google.genai import types as gtypes

from verity.llm import (GeminiProvider, LLMQuotaError, LLMTransientError, _RateLimiter, default_provider,
                        parse_gemini, to_gemini)

KEY = "test-key-not-real"


class _APIError(Exception):
    """Stands in for google.genai.errors.APIError (has .code and .details)."""

    def __init__(self, code, details=None):
        super().__init__(f"{code} error")
        self.code, self.details = code, details or {}


class FakeModels:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def _next(self, kw):
        self.calls.append(kw)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def generate_content(self, **kw):
        return self._next(kw)

    def generate_content_stream(self, **kw):
        return iter(self._next(kw))

    def get(self, model):
        return NS(name=model)


def _client(replies):
    return NS(models=FakeModels(replies))


def _resp(*parts, finish="STOP", block=None):
    return gtypes.GenerateContentResponse.model_validate({
        "candidates": [{"content": {"role": "model", "parts": list(parts)}, "finishReason": finish}] if parts or finish else [],
        **({"promptFeedback": {"blockReason": block}} if block else {})})


@pytest.fixture
def gem(monkeypatch):
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    for k in ("GEMINI_THINKING_LEVEL", "GEMINI_THINKING_BUDGET", "GEMINI_MAX_OUTPUT_TOKENS"):
        monkeypatch.delenv(k, raising=False)
    _RateLimiter._sent.clear()

    def make(replies, **kw):
        return GeminiProvider(model="gemini-test", api_key=KEY, max_rpm=0, sleep=kw.pop("sleep", lambda s: None),
                              client=_client(replies), **kw)
    return make


def test_gemini_request_merges_system_messages_and_declares_tools(gem):
    from verity.agent import LLM_TOOL_SCHEMAS
    msgs = [{"role": "system", "content": "You are a receptionist."},
            {"role": "user", "content": "hours?"},
            {"role": "system", "content": "Note from the system: retry."}]
    req = gem([]).build_request(msgs, LLM_TOOL_SCHEMAS)
    cfg = req["config"]
    assert cfg["system_instruction"] == "You are a receptionist.\n\nNote from the system: retry."
    assert req["contents"] == [{"role": "user", "parts": [{"text": "hours?"}]}]
    decls = {d["name"]: d for d in cfg["tools"][0]["function_declarations"]}
    assert set(decls) == {t["function"]["name"] for t in LLM_TOOL_SCHEMAS}
    assert "parameters_json_schema" not in decls["get_my_engagement_status"]          # no-arg tool
    assert decls["search_faq"]["parameters_json_schema"]["required"] == ["query"]
    assert cfg["automatic_function_calling"] == {"disable": True}
    assert cfg["thinking_config"] == {"thinking_level": "MINIMAL"}
    # The config is valid for the real SDK types.
    gtypes.GenerateContentConfig.model_validate(cfg)
    gtypes.Content.model_validate(req["contents"][0])


def test_gemini_model_tool_call_round_trips_with_its_signature(gem):
    part = {"functionCall": {"name": "search_faq", "args": {"query": "payroll"}}, "thoughtSignature": b"sig"}
    p = gem([_resp(part)])
    r = p.chat([{"role": "user", "content": "payroll?"}])
    assert [(c.name, c.arguments) for c in r.tool_calls] == [("search_faq", {"query": "payroll"})]
    history = [{"role": "user", "content": "payroll?"}, r.as_message(),
               {"role": "tool", "tool_name": "search_faq", "content": '{"results": []}'}]
    _, contents = to_gemini(history)
    assert contents[1]["parts"][0].thought_signature == b"sig"          # signature sent back unchanged
    assert contents[2]["parts"][0] == {"function_response": {"name": "search_faq", "response": {"results": []}}}
    gtypes.Content.model_validate(contents[1])


def test_gemini_code_run_tool_calls_are_sent_as_text_context():
    history = [{"role": "user", "content": "my last four is [redacted]"},
               {"role": "assistant", "content": "",
                "tool_calls": [{"function": {"name": "verify_caller", "arguments": {"last4": "[redacted]"}}}]},
               {"role": "tool", "tool_name": "verify_caller", "content": '{"verified": true}'}]
    _, contents = to_gemini(history)
    assert all("function_call" not in p and "function_response" not in p for c in contents for p in c["parts"])
    assert "verify_caller" in contents[1]["parts"][0]["text"]
    assert '{"verified": true}' in contents[2]["parts"][0]["text"]


def test_gemini_skips_thought_parts_and_reports_max_tokens():
    resp = _resp({"text": "secret reasoning", "thought": True}, {"text": "We're open 9 to 5."}, finish="MAX_TOKENS")
    content, calls, parts, truncated, safety = parse_gemini(resp)
    assert content == "We're open 9 to 5." and truncated and calls == [] and not safety
    assert all(not p.thought for p in parts)


def test_gemini_safety_block_is_a_flag_not_an_error(gem):
    p = gem([_resp(finish=None, block="SAFETY"), _resp(finish="SAFETY")])
    for _ in range(2):
        r = p.chat([{"role": "user", "content": "hi"}])
        assert r.safety_blocked and r.content == "" and r.tool_calls == []


def test_gemini_key_never_in_errors(gem):
    p = gem([_APIError(400, {"error": {"message": "bad " + KEY}})])
    with pytest.raises(LLMError) as e:
        p.chat([{"role": "user", "content": "hi"}])
    assert KEY not in str(e.value) and "400" in str(e.value)
    assert not isinstance(e.value, LLMTransientError)


def test_gemini_retries_429_once_using_the_server_delay_then_succeeds(gem):
    slept = []
    retry = {"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                                  "retryDelay": "7s"}]}}
    p = gem([_APIError(429, retry), _resp({"text": "ok"})], sleep=slept.append)
    assert p.chat([{"role": "user", "content": "hi"}]).content == "ok"
    assert slept == [8.0]


def test_gemini_persistent_429_is_a_quota_error_and_503_is_transient(gem):
    p = gem([_APIError(429), _APIError(429)])
    with pytest.raises(LLMQuotaError):
        p.chat([{"role": "user", "content": "hi"}])
    p = gem([_APIError(503), _APIError(503)])
    with pytest.raises(LLMTransientError) as e:
        p.chat([{"role": "user", "content": "hi"}])
    assert not isinstance(e.value, LLMQuotaError)
    p = gem([ConnectionError("reset"), ConnectionError("reset")])
    with pytest.raises(LLMTransientError):
        p.chat([{"role": "user", "content": "hi"}])


def test_gemini_stream_yields_text_deltas_then_the_full_response(gem):
    p = gem([[_resp({"text": "We're open "}, finish=None), _resp({"text": "nine to five."})]])
    events = list(p.stream([{"role": "user", "content": "hours?"}]))
    assert [e.text for e in events if e.kind == "text"] == ["We're open ", "nine to five."]
    done = events[-1]
    assert done.kind == "done" and done.response.content == "We're open nine to five."
    assert done.response.first_token_ms is not None


def test_a_streamed_reply_is_one_request_however_many_chunks(gem, monkeypatch):
    from verity import usage
    counted = []
    monkeypatch.setattr(usage, "count", lambda p, n=1, shared=True: counted.append(p) or 0)
    waits = []
    monkeypatch.setattr(_RateLimiter, "wait", classmethod(lambda cls, *a, **k: waits.append(1)))
    p = gem([[_resp({"text": w}) for w in ("a ", "b ", "c ", "d ", "e")]])
    p.shared = True
    assert "".join(e.text for e in p.stream([{"role": "user", "content": "hi"}]) if e.kind == "text") == "a b c d e"
    assert counted == ["gemini"] and len(waits) == 1


def test_a_stream_that_fails_to_start_is_opened_again(gem):
    def broken():
        raise _APIError(503)
        yield
    p = gem([broken(), [_resp({"text": "hello"})]])
    assert [e.text for e in p.stream([{"role": "user", "content": "hi"}]) if e.kind == "text"] == ["hello"]
    assert len(p._sdk().models.calls) == 2


def test_a_stream_that_breaks_part_way_keeps_what_was_said(gem):
    def cut():
        yield _resp({"text": "We open at nine."})
        raise _APIError(503)
    ev = list(gem([cut()]).stream([{"role": "user", "content": "hi"}]))
    assert ev[-1].kind == "done" and ev[-1].response.content == "We open at nine."


def test_gemini_stream_tool_call_has_no_text_delta(gem):
    p = gem([[_resp({"functionCall": {"name": "get_menu", "args": {}}})]])
    events = list(p.stream([{"role": "user", "content": "menu?"}]))
    assert [e.kind for e in events] == ["done"]
    assert events[0].response.tool_calls[0].name == "get_menu"


def test_gemini_without_key_or_model_is_unavailable_and_raises(monkeypatch):
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    p = GeminiProvider()
    assert not p.available() and p.model == "gemini-3.5-flash-lite"      # code default model
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        p.chat([{"role": "user", "content": "hi"}])


def test_rate_limiter_allows_bursts_but_never_more_than_rpm_in_a_minute():
    _RateLimiter._sent.clear()
    slept, now = [], [100.0]
    wait = lambda: _RateLimiter.wait(3, sleep=slept.append, clock=lambda: now[0])  # noqa: E731
    wait(), wait()
    now[0] = 110.0
    wait()
    assert slept == []                          # three in a row go out at once
    assert _RateLimiter.seconds_until_free(3, 1, clock=lambda: now[0]) == 50.0
    wait(), wait(), wait()
    assert slept == [50.0, 50.0, 60.0]          # the 4th and 5th wait for 160, the 6th for 170
    wait()
    assert slept[-1] == 110.0                   # the 7th waits until a minute after the 4th
    now[0] = 400.0
    wait()
    assert len(slept) == 4
    _RateLimiter._sent.clear()


def test_default_provider_follows_llm_provider(monkeypatch):
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert default_provider().name.startswith("gemini:") and default_provider().local is False
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    assert default_provider().name.startswith("ollama:")
    assert default_provider("fake").name == "fake"
    byok = default_provider("gemini", api_key="visitor-key")
    assert byok._key == "visitor-key"
    with pytest.raises(ValueError):
        default_provider("gpt")


def test_ollama_and_fake_stream(monkeypatch):
    fake = FakeProvider(["Hello there.", LLMResponse("", [ToolCall("get_menu", {})])])
    ev = list(fake.stream([]))
    assert "".join(e.text for e in ev if e.kind == "text") == "Hello there." and ev[-1].kind == "done"
    ev = list(fake.stream([]))
    assert [e.kind for e in ev] == ["done"] and ev[0].response.tool_calls[0].name == "get_menu"


def test_ollama_request_never_carries_gemini_parts(monkeypatch):
    monkeypatch.setattr("verity.llm.load_dotenv", lambda: None)
    body = OllamaProvider(model="m").build_request(
        [{"role": "assistant", "content": "", "provider_parts": [{"x": 1}]}], None)
    assert "provider_parts" not in body["messages"][0]


def test_usage_counter_counts_and_caps(tmp_path, monkeypatch):
    from verity import usage
    monkeypatch.setenv("USAGE_FILE", str(tmp_path / "u.json"))
    monkeypatch.delenv("USAGE_DISABLED", raising=False)
    monkeypatch.setenv("GEMINI_DAILY_CAP", "2")
    assert usage.count("gemini") == 1 and usage.count("gemini") == 2
    with pytest.raises(LLMQuotaError):
        usage.count("gemini")
    assert usage.count("gemini", shared=False) == 0          # BYOK requests are not capped
    assert usage.used("gemini") == 2 and usage.remaining("gemini") == 0
    assert set((tmp_path / "u.json").read_text()) <= set('{}":, 0123456789-gemini')


def test_gemini_drops_an_unsupported_thinking_level_once(gem):
    p = gem([_APIError(400, {"error": {"message": "Thinking level MINIMAL is not supported for this model."}}),
             _resp({"text": "ok"})])
    assert p.chat([{"role": "user", "content": "hi"}]).content == "ok"
    calls = p._client.models.calls
    assert "thinking_config" in calls[0]["config"] and "thinking_config" not in calls[1]["config"]

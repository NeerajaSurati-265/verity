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

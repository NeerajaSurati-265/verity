"""LLM providers. The agent talks to `LLMProvider` only.

* `OllamaProvider`: local Ollama `/api/chat` with tool calling, `think: false`.
  The model comes from OLLAMA_MODEL (code default qwen3:8b).
* `FakeProvider`: scripted responses for tests; records every request.

Messages use Ollama's format:
  {"role": "system" | "user" | "assistant" | "tool", "content": str,
   "tool_calls": [...] (assistant only), "tool_name": str (tool only)}
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Protocol

from verity.db import load_dotenv

DEFAULT_MODEL = "qwen3:8b"
DEFAULT_HOST = "http://localhost:11434"


class LLMError(RuntimeError):
    """The provider failed (unreachable, timeout, bad response)."""


@dataclass
class ToolCall:
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    latency_ms: float = 0.0
    truncated: bool = False          # generation stopped at the num_predict cap

    def as_message(self) -> dict:
        """The assistant message to append to the conversation history."""
        msg: dict = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = [{"function": {"name": c.name, "arguments": c.arguments}}
                                 for c in self.tool_calls]
        return msg


class LLMProvider(Protocol):
    name: str

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse: ...


# --------------------------------------------------------------- parsing
_THINK_RE = re.compile(r"<think>.*?</think>", re.S)
_TOOL_TAG_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def _coerce_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            val = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            return {}
        return val if isinstance(val, dict) else {}
    return {}


def parse_message(message: dict) -> tuple[str, list[ToolCall]]:
    """Content and tool calls from an Ollama response message.

    Small models sometimes write a tool call as text inside <tool_call> tags
    instead of using the structured field; those are recovered here and
    removed from the content so they are never spoken.
    """
    content = _THINK_RE.sub("", message.get("content") or "")
    # Thinking models whose template opens <think> in the prompt emit only the
    # closing tag: drop everything up to it.
    if "</think>" in content:
        content = content.rsplit("</think>", 1)[1]
    calls = []
    for tc in message.get("tool_calls") or []:
        fn = tc.get("function") or {}
        if fn.get("name"):
            calls.append(ToolCall(fn["name"], _coerce_args(fn.get("arguments"))))
    if not calls:
        for m in _TOOL_TAG_RE.finditer(content):
            data = _coerce_args(m.group(1))
            if data.get("name"):
                calls.append(ToolCall(str(data["name"]), _coerce_args(data.get("arguments"))))
    content = _TOOL_TAG_RE.sub("", content).strip()
    return content, calls


# --------------------------------------------------------------- Ollama
class OllamaProvider:
    def __init__(self, model: str | None = None, host: str | None = None,
                 timeout: float = 120.0, options: dict | None = None):
        load_dotenv()
        self.model = model or os.environ.get("OLLAMA_MODEL") or DEFAULT_MODEL
        self.host = (host or os.environ.get("OLLAMA_HOST") or DEFAULT_HOST).rstrip("/")
        self.timeout = timeout
        # Deterministic-ish decoding for repeatable evals.
        # num_predict caps a reply at ~120 words: spoken replies are 1-3 sentences.
        self.options = {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_predict": 160} | (options or {})
        self.name = f"ollama:{self.model}"

    def build_request(self, messages: list[dict], tools: list[dict] | None) -> dict:
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": self.options,
        }
        if tools:
            body["tools"] = tools
        return body

    def _post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(
            self.host + path, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ConnectionError) as e:
            raise LLMError(f"Ollama request failed: {e}") from e

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        t0 = time.perf_counter()
        data = self._post("/api/chat", self.build_request(messages, tools))
        if "message" not in data:
            raise LLMError(f"Ollama returned no message: {str(data)[:200]}")
        content, calls = parse_message(data["message"])
        return LLMResponse(content, calls, (time.perf_counter() - t0) * 1000,
                           truncated=data.get("done_reason") == "length")

    def available(self) -> bool:
        try:
            req = urllib.request.Request(self.host + "/api/tags")
            with urllib.request.urlopen(req, timeout=3) as resp:
                names = {m["name"] for m in json.loads(resp.read()).get("models", [])}
            return self.model in names or f"{self.model}:latest" in names
        except Exception:
            return False


# --------------------------------------------------------------- Fake
Script = LLMResponse | str | Callable[[list[dict], list[dict] | None], LLMResponse]


class FakeProvider:
    """Returns scripted responses in order. A script item can be an
    LLMResponse, a plain string (a reply with no tool calls), or a function of
    (messages, tools). Every request is recorded in `.requests`."""

    name = "fake"

    def __init__(self, script: list[Script]):
        self.script = list(script)
        self.requests: list[tuple[list[dict], list[dict] | None]] = []

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        self.requests.append(([dict(m) for m in messages], tools))
        if not self.script:
            raise LLMError("FakeProvider script exhausted")
        item = self.script.pop(0)
        if callable(item):
            return item(messages, tools)
        if isinstance(item, str):
            return LLMResponse(item)
        return item


def default_provider() -> LLMProvider:
    return OllamaProvider()

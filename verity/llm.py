"""LLM providers. The agent talks to `LLMProvider` only.

* `OllamaProvider`: local Ollama `/api/chat` with tool calling, `think: false`.
  The model comes from OLLAMA_MODEL (code default qwen3:8b).
* `GeminiProvider`: Google Gemini API `generateContent` with function calling
  (hosted; free tier allowed only because all data is synthetic, CLAUDE.md s11).
* `FakeProvider`: scripted responses for tests; records every request.
* `default_provider()`: picks one from LLM_PROVIDER (ollama by default).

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
    # Opaque provider data that must go back with this turn on the next
    # request (Gemini thought signatures on function calls). Ollama: None.
    provider_parts: list | None = None

    def as_message(self) -> dict:
        """The assistant message to append to the conversation history."""
        msg: dict = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = [{"function": {"name": c.name, "arguments": c.arguments}}
                                 for c in self.tool_calls]
        if self.provider_parts:
            msg["provider_parts"] = self.provider_parts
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
        self.local = True

    def build_request(self, messages: list[dict], tools: list[dict] | None) -> dict:
        body = {
            "model": self.model,
            "messages": [{k: v for k, v in m.items() if k != "provider_parts"} for m in messages],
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


# --------------------------------------------------------------- Gemini
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
_RETRY_STATUS = {429, 500, 503}


class _RateLimiter:
    """Spaces requests to at most `rpm` per minute, shared by every Gemini
    provider in the process (the free tier's limit is per key, not per object)."""

    _next_at = 0.0

    @classmethod
    def wait(cls, rpm: float, sleep: Callable[[float], None] = time.sleep,
             clock: Callable[[], float] = time.monotonic) -> None:
        if rpm <= 0:
            return
        now = clock()
        if cls._next_at > now:
            sleep(cls._next_at - now)
            now = cls._next_at
        cls._next_at = now + 60.0 / rpm


def _schema_to_declarations(tools: list[dict]) -> list[dict]:
    decls = []
    for t in tools:
        fn = t.get("function", t)
        d = {"name": fn["name"], "description": fn.get("description", "")}
        params = fn.get("parameters") or {}
        if params.get("properties"):          # no-argument tools send no schema
            d["parameters"] = {k: v for k, v in params.items() if k in ("type", "properties", "required")}
        decls.append(d)
    return [{"functionDeclarations": decls}]


def _tool_payload(content: str) -> dict:
    try:
        val = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return {"result": content}
    return val if isinstance(val, dict) else {"result": val}


def to_gemini(messages: list[dict]) -> tuple[dict | None, list[dict]]:
    """(systemInstruction, contents) from the agent's Ollama-style messages.

    - Every system message (the prompt, and code notes such as the
      verification-ask retry) goes into systemInstruction.
    - A tool call the model made is sent back as it came, with any thought
      signature (`provider_parts`).
    - A tool call the code made itself (verification, the documents pre-call)
      has no signature, so it and its result are sent as plain text context,
      which every Gemini model accepts.
    - Adjacent turns of the same role are merged.
    """
    system: list[str] = []
    contents: list[dict] = []
    injected: set[str] = set()

    def add(role: str, parts: list[dict]) -> None:
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"].extend(parts)
        else:
            contents.append({"role": role, "parts": list(parts)})

    for m in messages:
        role, text = m.get("role"), m.get("content") or ""
        if role == "system":
            if text:
                system.append(text)
        elif role == "user":
            add("user", [{"text": text}])
        elif role == "assistant":
            calls = m.get("tool_calls") or []
            if m.get("provider_parts"):
                add("model", m["provider_parts"])
            elif calls:
                names = [c.get("function", {}).get("name", "") for c in calls]
                injected.update(names)
                add("model", [{"text": (text + "\n" if text else "") + "(Looked up: " + ", ".join(names) + ")"}])
            elif text:
                add("model", [{"text": text}])
        elif role == "tool":
            name = m.get("tool_name", "")
            if name in injected:
                add("user", [{"text": f"[Result of {name}, run by the system: {text}]"}])
            else:
                add("user", [{"functionResponse": {"name": name, "response": _tool_payload(text)}}])
    sys_inst = {"parts": [{"text": "\n\n".join(system)}]} if system else None
    return sys_inst, contents


def parse_gemini(data: dict) -> tuple[str, list[ToolCall], list[dict], bool]:
    """(content, tool calls, raw model parts, truncated) from a generateContent response."""
    cands = data.get("candidates") or []
    if not cands:
        reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
        raise LLMError(f"Gemini returned no candidate: {reason}")
    cand = cands[0]
    parts = (cand.get("content") or {}).get("parts") or []
    texts, calls = [], []
    for part in parts:
        if part.get("thought"):
            continue                          # thinking summaries are never spoken
        if "functionCall" in part:
            fc = part["functionCall"]
            if fc.get("name"):
                calls.append(ToolCall(fc["name"], _coerce_args(fc.get("args"))))
        elif "text" in part:
            texts.append(part["text"])
    content, extra = parse_message({"content": "".join(texts)})
    calls = calls or extra
    keep = [p for p in parts if not p.get("thought")]
    return content, calls, keep, cand.get("finishReason") == "MAX_TOKENS"


class GeminiProvider:
    """Google Gemini API (generateContent) with function calling, stdlib HTTP.
    The key goes in the x-goog-api-key header only, never in a URL or a log."""

    def __init__(self, model: str | None = None, api_key: str | None = None, timeout: float = 60.0,
                 max_rpm: float | None = None, max_tries: int = 4,
                 sleep: Callable[[float], None] = time.sleep):
        load_dotenv()
        self.model = model or os.environ.get("GEMINI_MODEL") or ""
        self._key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        self.timeout = timeout
        self.max_rpm = float(max_rpm if max_rpm is not None else os.environ.get("GEMINI_MAX_RPM", "8"))
        self.max_tries = max_tries
        self._sleep = sleep
        self.name = f"gemini:{self.model or '(GEMINI_MODEL not set)'}"
        self.local = False
        gen: dict = {"temperature": 0, "seed": 7, "maxOutputTokens": 160}
        level = os.environ.get("GEMINI_THINKING_LEVEL", "").strip()
        budget = os.environ.get("GEMINI_THINKING_BUDGET", "0").strip()
        if level:                             # newer models: thinkingLevel ("minimal", "low", ...)
            gen["thinkingConfig"] = {"thinkingLevel": level}
        elif budget != "":                    # 2.5 models: 0 turns thinking off
            gen["thinkingConfig"] = {"thinkingBudget": int(budget)}
        self.generation = gen

    def build_request(self, messages: list[dict], tools: list[dict] | None) -> dict:
        system, contents = to_gemini(messages)
        body: dict = {"contents": contents, "generationConfig": self.generation}
        if system:
            body["systemInstruction"] = system
        if tools:
            body["tools"] = _schema_to_declarations(tools)
        return body

    def _request(self, method: str, url: str, body: dict | None) -> dict:
        if not self._key:
            raise LLMError("GEMINI_API_KEY is not set")
        if not self.model:
            raise LLMError("GEMINI_MODEL is not set")
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(1, self.max_tries + 1):
            if method == "POST":
                _RateLimiter.wait(self.max_rpm, self._sleep)
            req = urllib.request.Request(url, data=data, method=method, headers={
                "Content-Type": "application/json", "x-goog-api-key": self._key})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read())
            except urllib.error.HTTPError as e:
                detail = _error_detail(e)
                if e.code in _RETRY_STATUS and attempt < self.max_tries:
                    self._sleep(_retry_delay(detail, attempt))
                    continue
                msg = (detail.get("error") or {}).get("message", "")[:200]
                raise LLMError(f"Gemini HTTP {e.code}: {msg}") from None
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ConnectionError) as e:
                if attempt < self.max_tries:
                    self._sleep(_retry_delay({}, attempt))
                    continue
                raise LLMError(f"Gemini request failed: {type(e).__name__}") from None
        raise LLMError("Gemini request failed")

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        t0 = time.perf_counter()
        data = self._request("POST", f"{GEMINI_BASE}/models/{self.model}:generateContent",
                             self.build_request(messages, tools))
        content, calls, parts, truncated = parse_gemini(data)
        return LLMResponse(content, calls, (time.perf_counter() - t0) * 1000, truncated=truncated,
                           provider_parts=parts if calls else None)

    def available(self) -> bool:
        if not (self._key and self.model):
            return False
        try:
            self._request("GET", f"{GEMINI_BASE}/models/{self.model}", None)
            return True
        except LLMError:
            return False


def _error_detail(e: urllib.error.HTTPError) -> dict:
    try:
        val = json.loads(e.read() or b"{}")
        return val if isinstance(val, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _retry_delay(detail: dict, attempt: int) -> float:
    """The server's RetryInfo delay if it gave one, else exponential backoff."""
    for d in (detail.get("error") or {}).get("details") or []:
        delay = str(d.get("retryDelay", ""))
        if delay.endswith("s"):
            try:
                return min(float(delay[:-1]) + 1.0, 120.0)
            except ValueError:
                pass
    return min(5.0 * 2 ** (attempt - 1), 60.0)


# --------------------------------------------------------------- Fake
Script = LLMResponse | str | Callable[[list[dict], list[dict] | None], LLMResponse]


class FakeProvider:
    """Returns scripted responses in order. A script item can be an
    LLMResponse, a plain string (a reply with no tool calls), or a function of
    (messages, tools). Every request is recorded in `.requests`."""

    name = "fake"
    local = True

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


def default_provider(name: str | None = None, model: str | None = None) -> LLMProvider:
    """The provider chosen by LLM_PROVIDER (ollama, the default, or gemini)."""
    load_dotenv()
    choice = (name or os.environ.get("LLM_PROVIDER") or "ollama").strip().lower()
    if choice == "gemini":
        return GeminiProvider(model=model)
    if choice == "ollama":
        return OllamaProvider(model=model)
    raise ValueError(f"unknown LLM_PROVIDER {choice!r} (use ollama or gemini)")

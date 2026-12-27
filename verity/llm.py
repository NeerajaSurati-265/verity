"""LLM providers. The agent talks to `LLMProvider` only.

* `OllamaProvider`: local Ollama `/api/chat` with tool calling, `think: false`.
  The model comes from OLLAMA_MODEL (code default qwen3:8b).
* `GeminiProvider`: Google Gemini API through the official `google-genai` SDK
  (`models.generate_content[_stream]`, manual function calling; hosted; free
  tier allowed only because all data is synthetic, CLAUDE.md s11).
* `FakeProvider`: scripted responses for tests; records every request.
* `default_provider()`: picks one from LLM_PROVIDER (gemini by default since v2).

Every provider has `chat()` (one full reply) and `stream()` (text deltas, then
one "done" event carrying the full LLMResponse). Streamed text is never spoken
directly: the agent guards each sentence first.

Messages use Ollama's format:
  {"role": "system" | "user" | "assistant" | "tool", "content": str,
   "tool_calls": [...] (assistant only), "tool_name": str (tool only)}
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Protocol

from verity import production
from verity.db import load_dotenv

DEFAULT_MODEL = "qwen3:8b"
DEFAULT_HOST = "http://localhost:11434"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"   # measured fastest free-tier model, 2026-12-21


class LLMError(RuntimeError):
    """The provider failed (unreachable, timeout, bad response)."""


class LLMTransientError(LLMError):
    """A retryable failure (connection, 5xx) that persisted after the retry."""


class LLMQuotaError(LLMTransientError):
    """429 / quota exhausted after the retry, or the local daily cap was reached.
    `daily` = waiting a minute will not help: the day's quota or our daily cap is used up."""

    def __init__(self, msg: str = "", daily: bool = False):
        super().__init__(msg)
        self.daily = daily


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
    safety_blocked: bool = False     # the provider refused (safety); content is empty
    first_token_ms: float | None = None  # stream(): time to the first text delta

    def as_message(self) -> dict:
        """The assistant message to append to the conversation history."""
        msg: dict = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = [{"function": {"name": c.name, "arguments": c.arguments}}
                                 for c in self.tool_calls]
        if self.provider_parts:
            msg["provider_parts"] = self.provider_parts
        return msg


@dataclass
class StreamEvent:
    kind: str                        # "text" (a delta) or "done" (final response)
    text: str = ""
    response: LLMResponse | None = None


class LLMProvider(Protocol):
    name: str

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse: ...

    def stream(self, messages: list[dict], tools: list[dict] | None = None) -> Iterator[StreamEvent]: ...


def stream_from_chat(provider, messages: list[dict], tools: list[dict] | None) -> Iterator[StreamEvent]:
    """stream() for providers without native streaming: one delta, then done."""
    resp = provider.chat(messages, tools)
    resp.first_token_ms = resp.latency_ms
    if resp.content:
        yield StreamEvent("text", text=resp.content)
    yield StreamEvent("done", response=resp)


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

    def stream(self, messages: list[dict], tools: list[dict] | None = None) -> Iterator[StreamEvent]:
        # Ollama tool calls arrive only in the final message; one delta is enough here.
        return stream_from_chat(self, messages, tools)

    def available(self) -> bool:
        try:
            req = urllib.request.Request(self.host + "/api/tags")
            with urllib.request.urlopen(req, timeout=3) as resp:
                names = {m["name"] for m in json.loads(resp.read()).get("models", [])}
            return self.model in names or f"{self.model}:latest" in names
        except Exception:
            return False


# --------------------------------------------------------------- Gemini
_RETRY_STATUS = {429, 500, 502, 503, 504}
# Finish / block reasons that mean the provider refused to answer.
_SAFETY_REASONS = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "MODEL_ARMOR", "JAILBREAK", "OTHER"}


class _RateLimiter:
    """At most `rpm` requests in any 60 seconds, shared by every Gemini provider in the process (the free
    tier's limit is per project, not per object). A sliding window, so the tool rounds of one turn run back
    to back instead of being spaced 60/rpm seconds apart."""

    _sent: deque = deque()
    _lock = threading.Lock()

    @classmethod
    def _trim(cls, now: float) -> None:
        while cls._sent and now - cls._sent[0] >= 60.0:
            cls._sent.popleft()

    @classmethod
    def wait(cls, rpm: float, sleep: Callable[[float], None] = time.sleep,
             clock: Callable[[], float] = time.monotonic) -> float:
        """Wait for a free slot; returns the seconds waited."""
        if rpm <= 0:
            return 0.0
        limit = max(int(rpm), 1)
        with cls._lock:
            now = clock()
            cls._trim(now)
            at = now if len(cls._sent) < limit else max(now, cls._sent[-limit] + 60.0)
            cls._sent.append(at)              # book the slot, then wait for it outside the lock
        if at > now:
            sleep(at - now)
        return max(at - now, 0.0)

    @classmethod
    def seconds_until_free(cls, rpm: float, slots: int, clock: Callable[[], float] = time.monotonic) -> float:
        """How long until `slots` requests could go out without waiting (the benchmark pauses between turns)."""
        limit = max(int(rpm), 1)
        slots = min(slots, limit)
        with cls._lock:
            now = clock()
            cls._trim(now)
            over = len(cls._sent) + slots - limit
            return 0.0 if rpm <= 0 or over <= 0 else max(cls._sent[over - 1] + 60.0 - now, 0.0)


def _schema_to_declarations(tools: list[dict]) -> list[dict]:
    """google-genai Tool dicts from the agent's OpenAI/Ollama-style tool schemas."""
    decls = []
    for t in tools:
        fn = t.get("function", t)
        d = {"name": fn["name"], "description": fn.get("description", "")}
        params = fn.get("parameters") or {}
        if params.get("properties"):          # no-argument tools send no schema
            d["parameters_json_schema"] = {k: v for k, v in params.items()
                                           if k in ("type", "properties", "required")}
        decls.append(d)
    return [{"function_declarations": decls}]


def _tool_payload(content: str) -> dict:
    try:
        val = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return {"result": content}
    return val if isinstance(val, dict) else {"result": val}


def to_gemini(messages: list[dict]) -> tuple[str | None, list[dict]]:
    """(system_instruction, contents) from the agent's Ollama-style messages.

    - Every system message (the prompt, and code notes such as the
      verification-ask retry) goes into the system instruction, in order, so
      the stable prompt always comes first.
    - A tool call the model made is sent back as it came, with any thought
      signature (`provider_parts`, SDK Part objects kept in memory only).
    - A tool call the code made itself (verification, the documents pre-call)
      has no signature, so it and its result are sent as plain text context,
      which every Gemini model accepts.
    - Adjacent turns of the same role are merged.
    """
    system: list[str] = []
    contents: list[dict] = []
    injected: set[str] = set()

    def add(role: str, parts: list) -> None:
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
                add("user", [{"function_response": {"name": name, "response": _tool_payload(text)}}])
    return ("\n\n".join(system) if system else None), contents


def _enum_name(v) -> str:
    return getattr(v, "name", None) or (str(v) if v is not None else "")


def parse_gemini(resp) -> tuple[str, list[ToolCall], list, bool, bool]:
    """(content, tool calls, raw model parts, truncated, safety_blocked) from a
    google-genai GenerateContentResponse (or a list of streamed chunks)."""
    chunks = resp if isinstance(resp, list) else [resp]
    parts: list = []
    finish = ""
    block = ""
    for ch in chunks:
        fb = getattr(ch, "prompt_feedback", None)
        if fb is not None and getattr(fb, "block_reason", None):
            block = _enum_name(fb.block_reason)
        for cand in (getattr(ch, "candidates", None) or [])[:1]:
            content = getattr(cand, "content", None)
            parts.extend(getattr(content, "parts", None) or [])
            if getattr(cand, "finish_reason", None):
                finish = _enum_name(cand.finish_reason)
    if block or (finish in _SAFETY_REASONS and not parts):
        return "", [], [], False, True
    if not parts and not finish:
        raise LLMError("Gemini returned no candidate")
    texts, calls, keep = [], [], []
    for part in parts:
        if getattr(part, "thought", None):
            continue                          # thinking summaries are never spoken
        keep.append(part)
        fc = getattr(part, "function_call", None)
        if fc is not None and fc.name:
            calls.append(ToolCall(fc.name, _coerce_args(fc.args)))
        elif getattr(part, "text", None):
            texts.append(part.text)
    content, extra = parse_message({"content": "".join(texts)})
    calls = calls or extra
    safety = finish in _SAFETY_REASONS and not content and not calls
    return content, calls, keep, finish == "MAX_TOKENS", safety


def _error_code(e: Exception) -> int | None:
    return getattr(e, "code", None) if isinstance(getattr(e, "code", None), int) else None


def _retry_delay(details, attempt: int) -> float:
    """The server's RetryInfo delay if it gave one, else exponential backoff."""
    if isinstance(details, dict):
        err = details.get("error", details)
        for d in (err.get("details") if isinstance(err, dict) else None) or []:
            delay = str(d.get("retryDelay", "")) if isinstance(d, dict) else ""
            if delay.endswith("s"):
                try:
                    return min(float(delay[:-1]) + 1.0, 60.0)
                except ValueError:
                    pass
    return min(2.0 * 2 ** (attempt - 1), 30.0)


_HTTP = None


def _http():
    """One connection pool for the whole process, kept open between caller turns. httpx's default drops an idle connection
    after 5 s, so almost every turn paid for a new TLS handshake. The key goes in each request's headers, not in the pool."""
    global _HTTP
    if _HTTP is None:
        import httpx
        _HTTP = httpx.Client(limits=httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=240),
                             follow_redirects=True)
    return _HTTP


class GeminiProvider:
    """Google Gemini API through the official google-genai SDK
    (`client.models.generate_content[_stream]`) with manual function calling.

    The key is passed to the SDK client only (it sends it in a header); it is
    never put in a URL, an error message or a log. Per-request keys (BYOK)
    are supported by passing `api_key`. Errors:
      * a safety block returns an LLMResponse with `safety_blocked=True` and
        no text (the agent speaks a polite fixed line);
      * 429 / 5xx / connection errors get `retries` retries with backoff, then
        raise LLMQuotaError (429) or LLMTransientError (others).
    """

    def __init__(self, model: str | None = None, api_key: str | None = None, timeout: float = 60.0,
                 max_rpm: float | None = None, retries: int | None = None,
                 sleep: Callable[[float], None] = time.sleep, client=None):
        load_dotenv()
        self.model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
        self._key = api_key if api_key is not None else production.gemini_key()
        self.shared = api_key is None          # BYOK requests do not use the shared daily cap
        self.timeout = timeout
        self.max_rpm = float(max_rpm if max_rpm is not None else os.environ.get("GEMINI_MAX_RPM", "8"))
        self.retries = int(retries if retries is not None else os.environ.get("GEMINI_RETRIES", "1"))
        self._sleep = sleep
        self._client = client
        self.name = f"gemini:{self.model or '(GEMINI_MODEL not set)'}"
        self.local = False
        self.queued_ms = 0.0
        self.max_output_tokens = int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "400"))
        self.thinking: dict | None = None
        level = os.environ.get("GEMINI_THINKING_LEVEL", "minimal").strip()
        budget = os.environ.get("GEMINI_THINKING_BUDGET", "").strip()
        if budget:                            # 2.5 models: 0 turns thinking off
            self.thinking = {"thinking_budget": int(budget)}
        elif level:                           # 3.x models: minimal / low / medium / high
            self.thinking = {"thinking_level": level.upper()}

    # ---------------------------------------------------------- plumbing
    def _sdk(self):
        if self._client is None:
            if not self._key:
                raise LLMError("GEMINI_API_KEY is not set")
            from google import genai          # imported lazily: tests never need it
            self._client = genai.Client(api_key=self._key, http_options={
                "api_version": "v1beta", "timeout": int(self.timeout * 1000), "httpx_client": _http()})
        return self._client

    def build_request(self, messages: list[dict], tools: list[dict] | None) -> dict:
        """kwargs for models.generate_content: model, contents, config."""
        system, contents = to_gemini(messages)
        config: dict = {
            "max_output_tokens": self.max_output_tokens,
            "seed": 7,
            "automatic_function_calling": {"disable": True},
        }
        if self.thinking:
            config["thinking_config"] = self.thinking
        if system:
            config["system_instruction"] = system
        if tools:
            config["tools"] = _schema_to_declarations(tools)
        return {"model": self.model, "contents": contents, "config": config}

    def _call(self, fn: Callable[[], object]):
        if not self.model:
            raise LLMError("GEMINI_MODEL is not set")
        from verity import usage
        usage.count("gemini", shared=self.shared)
        attempt = 0
        self.queued_ms = 0.0                   # time spent in our own per-minute limiter (latency report)
        while True:
            attempt += 1
            if self.shared:                    # a visitor's own key has its own project and limits
                self.queued_ms += (_RateLimiter.wait(self.max_rpm, self._sleep) or 0.0) * 1000
            try:
                return fn()
            except LLMError:
                raise
            except Exception as e:  # noqa: BLE001 - SDK and transport errors are mapped below
                code = _error_code(e)
                if code == 400 and self.thinking and "thinking" in (str(e) + str(getattr(e, "details", ""))).lower():
                    # This model rejects the configured thinking setting: drop it once.
                    self.thinking = None
                    attempt -= 1
                    continue
                if usage.is_daily_quota_error(e):       # retrying cannot help before the reset
                    if self.shared:
                        usage.mark_exhausted("gemini")
                    raise LLMQuotaError("Gemini daily quota used up (429)", daily=True) from None
                transient = code in _RETRY_STATUS or (code is None and _is_transport_error(e))
                if transient and attempt <= self.retries:
                    self._sleep(_retry_delay(getattr(e, "details", None), attempt))
                    continue
                if code == 429:
                    raise LLMQuotaError("Gemini quota or rate limit (429)") from None
                if transient:
                    raise LLMTransientError(f"Gemini unavailable ({code or type(e).__name__})") from None
                raise LLMError(f"Gemini error {code or ''} {type(e).__name__}".strip()) from None

    def warm(self) -> None:
        """Open the connection before the caller's first question. Not an API request: no key, no quota."""
        if self._client is None and self._key:
            try:
                _http().get("https://generativelanguage.googleapis.com/", timeout=5)
            except Exception:  # noqa: BLE001 - the real request will report any trouble
                pass

    # ---------------------------------------------------------- API
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        t0 = time.perf_counter()
        # The request is built inside the call so a dropped thinking setting applies on retry.
        resp = self._call(lambda: self._sdk().models.generate_content(**self.build_request(messages, tools)))
        return self._response(parse_gemini(resp), t0)

    def stream(self, messages: list[dict], tools: list[dict] | None = None) -> Iterator[StreamEvent]:
        t0 = time.perf_counter()

        def begin():
            # The SDK sends the request on the first next(), so opening and the first chunk are one call:
            # counted, rate-limited and retried once, together. Later chunks belong to the same request.
            it = iter(self._sdk().models.generate_content_stream(**self.build_request(messages, tools)))
            return it, next(it, None)
        it, ch = self._call(begin)
        chunks: list = []
        first: float | None = None
        while True:
            if ch is None:
                break
            chunks.append(ch)
            for cand in (getattr(ch, "candidates", None) or [])[:1]:
                for part in getattr(getattr(cand, "content", None), "parts", None) or []:
                    if getattr(part, "text", None) and not getattr(part, "thought", None) \
                            and getattr(part, "function_call", None) is None:
                        if first is None:
                            first = (time.perf_counter() - t0) * 1000
                        yield StreamEvent("text", text=part.text)
            try:
                ch = next(it, None)
            except Exception:  # noqa: BLE001 - failed part-way: keep what was already said
                break
        resp = self._response(parse_gemini(chunks) if chunks else ("", [], [], False, False), t0)
        resp.first_token_ms = first if first is not None else resp.latency_ms
        yield StreamEvent("done", response=resp)

    def _response(self, parsed, t0: float) -> LLMResponse:
        content, calls, parts, truncated, safety = parsed
        return LLMResponse(content, calls, (time.perf_counter() - t0) * 1000, truncated=truncated,
                           provider_parts=parts if calls else None, safety_blocked=safety)

    def available(self) -> bool:
        if not (self._key and self.model):
            return False
        try:
            self._sdk().models.get(model=self.model)
            return True
        except Exception:  # noqa: BLE001
            return False


def _is_transport_error(e: Exception) -> bool:
    names = {c.__name__ for c in type(e).__mro__}
    return bool(names & {"TransportError", "TimeoutException", "ConnectError", "ConnectionError",
                         "TimeoutError", "RemoteProtocolError", "ReadError"})


# --------------------------------------------------------------- Fake
Script = LLMResponse | str | Exception | Callable[[list[dict], list[dict] | None], LLMResponse]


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
        if isinstance(item, Exception):
            raise item
        return item

    def available(self) -> bool:
        return True

    def stream(self, messages: list[dict], tools: list[dict] | None = None) -> Iterator[StreamEvent]:
        resp = self.chat(messages, tools)
        resp.first_token_ms = 0.0
        for word in re.findall(r"\S+\s*", resp.content):   # word-sized deltas, like a real stream
            yield StreamEvent("text", text=word)
        yield StreamEvent("done", response=resp)


class RuleProvider(FakeProvider):
    """A fake for the browser tests. Rules: {"words in the caller's turn": [step, ...]}; a step is a reply or
    {"tool": name, "args": {...}}. Anything else gets the usual fake sentence."""

    def __init__(self, rules: dict[str, list]):
        super().__init__([])
        self.rules = rules

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        last = max(i for i, m in enumerate(messages) if m["role"] == "user")
        said = messages[last]["content"].lower()
        steps = next((v for k, v in self.rules.items() if k in said), [])
        mine = {s["tool"] for s in steps if isinstance(s, dict)}          # not the calls code makes (verification)
        done = sum(c["function"]["name"] in mine for m in messages[last:] for c in m.get("tool_calls") or [])
        step = steps[done] if done < len(steps) else "This is the fake provider."
        if isinstance(step, dict):
            return LLMResponse("", [ToolCall(step["tool"], step["args"])])
        return LLMResponse(step)


def default_provider(name: str | None = None, model: str | None = None,
                     api_key: str | None = None) -> LLMProvider:
    """The provider chosen by LLM_PROVIDER: gemini (the default since v2), ollama or fake.
    `api_key` is a visitor's own Gemini key (BYOK), held by this object only."""
    load_dotenv()
    choice = (name or os.environ.get("LLM_PROVIDER") or "gemini").strip().lower()
    if choice == "gemini":
        return GeminiProvider(model=model, api_key=api_key)
    if choice == "ollama":
        return OllamaProvider(model=model)
    if choice == "fake":
        if script := os.environ.get("FAKE_LLM_SCRIPT"):          # the browser tests: fixed answers for fixed sentences
            return RuleProvider(json.loads(Path(script).read_text()))
        return FakeProvider([LLMResponse("This is the fake provider. Set LLM_PROVIDER to gemini or ollama.")] * 1000)
    raise ValueError(f"unknown LLM_PROVIDER {choice!r} (use gemini, ollama or fake)")

# Phase 1: Gemini engine

Status: done.

## What was built
- `verity/llm.py`: `GeminiProvider` on the official `google-genai` SDK (`models.generate_content` and
  `generate_content_stream`, manual function calling, thought signatures returned as SDK Parts), `stream()` on
  every provider (Gemini, Ollama, Fake), `LLM_PROVIDER` default `gemini`, code default model
  `gemini-3.5-flash-lite` with thinking `minimal`.
- Failures never reach the caller as errors: a safety block speaks SAFETY_FALLBACK; 429 / 5xx / connection get
  one retry with backoff (server retryDelay honoured), then SAY_AGAIN. Client-side RPM limiter
  (`GEMINI_MAX_RPM`) and a local daily cap for the shared key (`verity/usage.py`, `GEMINI_DAILY_CAP`); BYOK keys
  are held by their provider object only.
- Eval runner: a case hit by a provider outage is retried with backoff; a persistent outage stops the run with
  a partial report and the remaining case ids.

## Model choice (measured 2026-12-21, free tier)
Flash models took 12-38 s a reply (and 503 under load); Flash-Lite 0.6-1.1 s. 2.5 models return 404 for new keys.

## Evals
See `evals/results/gemini-vs-ollama.md`. **0 leaks.** Main 147/149, holdout 27/30 (Ollama 148/149, 23/30),
false refusals 0/71, about 2x faster than local Ollama. The run found one real gap, fixed in code: the output
guards did not recognise dates written in words.

## Tests
tests/test_llm.py uses a fake SDK client (no network): request building, tool-call round trips with thought
signatures, streaming, safety blocks, retries, quota errors, the thinking fallback and the usage counter.

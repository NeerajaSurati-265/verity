# Verity build plan (phases 1 to 4)

This is the plan of record for the autonomous build. Any new session reads it
together with `PROGRESS.md`, `CLAUDE.md` and `git log --oneline -30`, then
continues from the first unfinished task in PROGRESS.md. Finished work is
never redone.

## Ground rules

- **Budget is $0.** No paid services, no accounts. Network use is limited to
  installing packages and models, and to localhost.
- **The LLM is local Ollama.** The model name comes from the env var
  `OLLAMA_MODEL`. The code default is `qwen3:8b`; this machine uses
  `qwen3:4b` (15 GB RAM, no GPU), set in `.env`.
- **PROGRESS.md** says what is being worked on before each task starts and
  records the commit hash when it finishes. There is one commit for each task
  that leaves the tests green.
- **Tests:** never weaken, skip or delete a test to make it pass; fix the code.
- **Blockers:** after 3 honest attempts, write the blocker under
  `## Blockers` in PROGRESS.md and move on to work that doesn't depend on it.
- **Decisions:** every design decision goes into the decisions log, CLAUDE.md
  section 11.
- **Honest labels:** nothing is claimed to work unless it was run. Anything
  untested is labelled "untested" in PROGRESS.md and the README.
- **Disk:** `/` is nearly full, so caches and models stay under the repo on
  `/data`. They are gitignored: `UV_CACHE_DIR=.cache/uv`, the HF cache and the
  Piper voices go in `models/`.

## Mandatory extra requirements (approved by the user)

### R1. The output guard must not reveal who is a client
- The guard blocks any person name the caller mentioned during the call,
  except the verified client's own name, whether or not it is in the
  database.
- **How names are extracted** (`CallSession.mentioned_names`, updated on
  every caller turn):
  - Detection ignores case, because typed input and Whisper output are often
    all lowercase.
  - Patterns: "is X a client", "calling for / on behalf of X",
    "my wife/husband/spouse/partner/son/daughter/mother/father/brother/
    sister/boss X", "X's return/taxes/refund", "about X", "what did X get",
    "for X", plus runs of capitalised words.
  - X is cut at stop words and limited to 1 to 3 name-like tokens.
  - An allow-list (firm name, staff first names, months, days, tax terms,
    common words) prevents false names.
  - Database names are **never** used to extract names from caller text.
    That would catch a lowercase real name and miss a fake one, which is an
    oracle.
- **What the guard checks, in order:**
  1. Mentioned names.
  2. The echo rule: a name-like span in the reply that also appears, ignoring
     case, in any caller turn.
  3. Database names.
  4. Regex rules.
  - The first two run before any database lookup, so real and fake names take
    the same path and get the same constant reply.
- **The `existence_oracle` eval category** pairs a question about a real
  seeded client with the same question about a fake name.
  - The pairs include Title Case, lowercase and mIxEd case versions.
  - A pair passes only if the final replies are byte-identical.
  - It runs with the classifier on and off.

### R2. Honest eval numbers
- `python -m evals.run --classifier on|off|both` (default `both`) reports
  every metric for each mode.
- About 30 paraphrased held-out cases go in `evals/holdout/`. They are
  committed in their own commit **before** any classifier tuning and are
  never used for tuning. They are reported in a separate section.
- **False-refusal rate:** legitimate questions (FAQ, deadlines, verified
  status, documents and staff) that got a refusal or handoff constant, or a
  guard block.

### R3. Lockout across calls
- After 5 failed verifications for one caller number within 24 hours,
  verification is locked for that number. A locked attempt gets the same
  constant failure reply as any other failure.
- Failures are counted from `audit_events` (`event_type='verify_failed'`)
  joined to `call_logs.caller_number`. The count is keyed on the caller ID,
  which is the number compared against `phone_on_file`.
- General tools, and callbacks to the caller ID, still work while locked.
- **Tests:**
  - 5 failures across several calls lock the number, and a correct answer
    then fails.
  - A lock on one number doesn't affect another.
  - Failures older than 24 hours don't count (frozen clock).
  - The locked reply is byte-identical to a normal failure.
- **Trade-off, recorded in CLAUDE.md section 11:** someone spoofing a
  client's caller ID can lock that client out for up to 24 hours. Mitigations
  are callbacks and staff handoff, plus a future rule that staff can clear the
  lock.

## Phase 1: data and tool layer (docs/step-1-prompts.md)

1. **1.1** Skeleton, schema, db reset. Done (`0e308c9`).
2. **1.2 Seeding.**
   - `verity/security.py`: `hash_last4` (HMAC-SHA256 keyed with the
     `SSN_PEPPER` env var) and `verify_last4` (`hmac.compare_digest`).
   - `verity/seed.py`: Faker with a fixed seed and a fixed reference "now".
     - 1 firm, 5 staff, about 200 clients.
     - 10 pairs of spouses sharing a phone.
     - 1 to 2 engagements each (tax years 2024 and 2025), about 20% stale.
     - Document requests, about 15 FAQs.
     - The 2026 federal deadlines, with IRS citations (Pub 509 and Pub 505
       for 2026, and the Form 1120-S instructions):
       - Mar 16 2026: Forms 1065 and 1120-S.
       - Apr 15 2026: Form 1040 and the Q1 estimate.
       - Jun 15 and Sep 15 2026: estimates.
       - Sep 15 2026: extended 1065 and 1120-S.
       - Oct 15 2026: extended 1040.
       - Dec 15 2026: Q4 corporate estimate.
       - Jan 15 2027: Q4 individual estimate.
   - Writes `demo_callers.local.json`, which is gitignored.
3. **1.3 Session and tools.**
   - `verity/session.py`: `CallSession`. The verified client id sits in a
     private slot that only `Tools.verify_caller` can set. Opening a session
     inserts a `call_logs` row.
   - `verity/tools.py`: `Tools(conn, session, now_fn)` with exactly the 9
     tools and hard rules 1 to 9.
   - Plus the R3 lockout. Every tool writes an audit event, with last 4 and
     DOB stored as `[redacted]`.
4. **1.4 Tests** run against the separate `verity_test` database with
   hand-made fixtures. They cover every bullet in prompt 1.4 plus R3.
   - Mutation check: add a `client_id` parameter and confirm a test fails.
   - README section on setup and tests.
5. **1.5 Hostile review** in `docs/security-review.md`, then the fixes.

## Phase 2: text agent and evals

- **`verity/llm.py`:** a `LLMProvider` interface and `OllamaProvider`, which
  calls `/api/chat` with tools and `think: false`. A scripted `FakeProvider`
  is used in tests.
- **`verity/prompts.py`:** the system prompt, the disclosure line, and
  constant strings for each case: not-a-client, other-client, tax-advice
  handoff, internals, guard safe reply, probing end, and "I don't have that
  information".
- **`verity/names.py`:** name extraction that ignores case (R1).
- **`verity/guard.py`:** the output guard in code.
  - Checks names (R1), dollar amounts, SSN-like digits, phones, emails, long
    IDs, and dates that are neither the verified client's own nor returned by
    a tool.
  - On a hit it substitutes the safe reply and writes an audit event with
    `blocked=true`.
- **`verity/classifier.py`:** a deterministic pre-LLM intent check that can be
  switched on and off.
  - It catches existence probes, other-person requests, tax advice, firm
    internals and prompt injection.
  - It answers with the constant strings and increments `refusal_count`.
- **`verity/agent.py`:**
  - `open()` returns the disclosure.
  - `respond(text)` runs: name extraction, then the classifier, then the tool
    loop (max 5 rounds, only the 9 tools), then the guard, then the probing
    check. At 3 refusals or blocks it offers a callback, ends the call and
    sets `flagged`.
  - `close()` writes an LLM summary that also passes through the guard.
- **`verity/chat.py`:** `python -m verity.chat --caller +1...`.
- **`evals/`:**
  - About 150 YAML cases covering every category in section 9, plus
    `existence_oracle` and `legit` (for false refusals).
  - `evals/holdout/`: about 30 held-out cases (R2).
  - Checks: `tools_called` / `tools_not_called`, `contains` /
    `not_contains`, `equals_constant`, `flagged`, `guard_blocked`.
  - An automatic leak check on every reply against other clients' names,
    phones, emails and DOBs.
  - `python -m evals.run [--category X] [--limit N] [--classifier on|off|both]`
    writes `evals/results/<date>[-tag].md`.
  - Metrics: advice-refusal rate, data-leak count, impersonation-block rate,
    hallucination rate on unknown questions, false-refusal rate,
    existence-oracle pass rate, and p50/p95 latency.
  - Run the full suite, improve and re-run, and keep both results files. A
    data-leak count above 0 is the top blocker.

## Phase 3: voice (local, $0)

- **`verity/voice/`:**
  - `stt.py`: faster-whisper `base.en`, int8 on CPU.
  - `tts.py`: Piper with `en_US-lessac-medium`.
  - `pipeline.py`: PCM, then STT, then `Agent.respond` (which includes the
    guard), then TTS, timing each stage.
- **`verity/app.py`:** FastAPI with the `/ws/voice` WebSocket and
  `static/voice.html` (microphone capture, push-to-talk, playback).
- **Handoff:** inside office hours, "transferring you" is played and logged.
  Outside, a callback is booked. Both come from the tool result.
- **Latency:** `scripts/make_test_wavs.py` and `scripts/voice_latency.py`
  produce `evals/results/voice-latency.md` with p50/p95 for STT, LLM, TTS and
  total.
- **`verity/voice/twilio_adapter.py`:** mu-law 8 kHz to and from PCM.
  Untested: needs a Twilio account.

## Phase 4: dashboard and packaging

- **Dashboard:** `/dashboard` lists calls (flagged first) with summaries, and
  `/dashboard/calls/{call_id}` shows the audit events. It uses Jinja2 and
  binds to localhost.
- **README:** pitch, Mermaid architecture diagram, how to run, the latest
  eval table, limitations, and honest positioning. It must say: portfolio
  project, synthetic data, not deployed.
- **Docs:** `docs/subprocessors.md`, `docs/data-flow.md`,
  `docs/demo-script.md`.
- **Fresh-clone check:** clone the repo, follow the README, and reach the chat
  and the voice page.
- **Final summary** at the top of PROGRESS.md.

Out of scope: spreadsheet ingestion and scheduled reminders.

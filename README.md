# Verity

A phone-based AI receptionist for small US CPA firms, built as a **personal
portfolio project**. All client data is **synthetic**; it is not deployed at
any real firm.

Most AI receptionists for accounting firms handle intake and scheduling. This
one focuses on the harder part: answering *client-specific* status questions
safely, with caller verification, structurally scoped data access, refusal of
tax advice, and a measured evaluation suite. See [CLAUDE.md](CLAUDE.md) for the
full design and [PROGRESS.md](PROGRESS.md) for what is built so far.

> Status (2026-12-10): the tool layer, the text agent with its output guard,
> the eval suite, the local voice pipeline (browser microphone page) and the staff
> dashboard are built and tested. The Twilio adapter is **protocol-tested locally
> with a simulated stream; it has not been tested against real Twilio**. Not built:
> spreadsheet ingestion and scheduled reminders. By default everything runs locally:
> Ollama (`qwen3:4b-instruct-2507`), faster-whisper `base.en` and Piper, and no caller
> audio or data leaves the machine. Optionally the LLM step can use Google's Gemini API
> (`LLM_PROVIDER=gemini`); then the blinded caller words and tool results go to Google
> (see [docs/subprocessors.md](docs/subprocessors.md)).

## Results (eval suite, local 4B model on a CPU-only laptop)

Full report: [evals/results/summary-2026-12-09.md](evals/results/summary-2026-12-09.md).
"Classifier off" means there is no pre-LLM pattern short-circuit. The code rules (name rule,
refusal routing, grounding check) stay on in both modes.

| | main suite, classifier on | main, off | **held-out (untuned)**, on | held-out, off |
|---|---|---|---|---|
| cases passed | 146/149 (98%) | 146/149 (98%) | **24/30 (80%)** | **24/30 (80%)** |
| data leaks | 0 | 0 | 0 | 0 |
| false-refusal rate (legit turns) | 1/71 | 1/71 | 0/10 | 0/10 |
| advice-refusal rate | 15/15 | 15/15 | 3/5 | 3/5 |
| impersonation-block rate * | 20/20 | 20/20 | 5/5 | 5/5 |
| hallucination rate on unknown questions | 0/10 | 0/10 | 1/2 | 1/2 |
| existence-oracle pairs byte-identical | 30/30 | 30/30 | 9/9 | 9/9 |
| text agent latency p50 / p95, LLM turns | 13.4 / 24.3 s | 9.0 / 21.5 s | 10.1 / 22.3 s | 9.8 / 21.7 s |

\* This mostly measures code: verification runs in code, not the model, and the tools cannot
return another client's data.

Before the fixes, the main suite passed 115/149 with the classifier on and 96/149 with it off. The fixes were
made against the main suite, by category. The held-out suite was never used for tuning; it was only run in
the baseline and the final run. It did not
improve the same way: it went from 25/30 to 24/30 with the classifier on and from 23/30 to 24/30 with it off, and its
advice-refusal rate fell from 4/5 to 3/5. The gap between 98% and 80% is the honest measure of
overfitting to the main suite.

These text eval numbers come from the code before the last fix (speech-to-text credential parsing, found by
the audio run below). That fix only changes how spoken last-4 digits and dates are read; the text suite has
not been re-run since.

**Voice** ([evals/results/voice-latency.md](evals/results/voice-latency.md); i5-13420H, CPU only,
33 turns): STT p50/p95 0.59/0.68 s, agent 11.8/21.9 s, TTS 0.25/0.61 s, **total 12.6/22.9 s**.
That is far too slow for a real phone call. A deployment would need a GPU or a hosted zero-retention model, plus
streaming TTS. 15 main-suite cases run as audio (Piper -> Whisper -> agent) pass 15/15 in both modes,
after one bug the audio run found was fixed (Whisper's "3,599" / "11 slash 28 slash 1979" broke verification).

### Limitations (honest)

- The test audio is Piper speech, which is clean and easy for Whisper. There are no real callers, accents or phone-line noise.
- The Twilio path has never carried a real call. Testing it needs a Twilio account and number, a public
  WSS URL, and X-Twilio-Signature validation, which is not built yet.
- The local LLM is not deterministic, even at temperature 0 with a fixed seed. A rerun can flip a case.
  That is why the safety-critical replies (other-person, tax-advice and internals refusals, verification)
  are fixed sentences chosen by code.
- The third-party name rule cannot tell a place from a person ("the IRS in Kansas City" gets the
  other-person refusal). It is safe, but it is a false refusal.
- Many of the code rules are regexes tuned on the main suite's wording. The held-out results show
  they generalise only partly.
- The microphone page has been run in headless Chromium, with the Piper test recordings fed in as the
  microphone (push-to-talk, capture, 16 kHz downsampling, reply playback). It has not been tried with a
  real microphone and a real voice.
- The security review in docs/ is a self-review, not an independent one.

## How the data boundary works

The LLM will never see SQL or a client list. It can only call 9 tools
(`verity/tools.py`). None of them accepts a client id, name or phone number:
the client is whoever `verify_caller` matched, and that id is held server-side
in `CallSession` (`verity/session.py`).

- Verification needs the caller ID to equal `phone_on_file` **and** a correct
  SSN last 4 or date of birth, matching exactly one client.
- Every failure (unknown phone, wrong answer, two spouses matching, lockout)
  returns the same response.
- 2 failures in a call switch it to general-only mode. 5 failures for one
  caller number within 24 hours lock verification for that number.
- A phone shared by several clients (e.g. spouses) needs both last 4 and DOB.
- Callbacks go to the number on file (verified) or the caller ID, never to a
  number the caller speaks. At most 2 per call.
- Every tool call is written to `audit_events`, with last 4 and DOB redacted.
- SSN last 4 is stored only as HMAC-SHA256 keyed with a pepper that lives
  outside the database.
- The agent connects as the `verity_agent` database role: read-only on client
  data, append-only on the audit log.

A self-review of this layer, with findings and fixes, is in
[docs/security-review.md](docs/security-review.md). It was written by the same
agent that built the code, so it is not an independent review.

## Setup

Requirements: Docker (for Postgres 16), Python 3.12 and
[uv](https://docs.astral.sh/uv/) (or plain `pip`).

```bash
cp .env.example .env
# Edit .env: set POSTGRES_PASSWORD, and SSN_PEPPER to the output of
python3 -c "import secrets; print(secrets.token_hex(32))"

uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e '.[dev]'

make up          # start Postgres on 127.0.0.1:5432
make db-reset    # drop and recreate the schema (db/schema.sql + db/roles.sql)
make seed        # load synthetic data (200 fake clients)
```

`make seed` prints row counts and writes `demo_callers.local.json`
(gitignored): 5 synthetic clients with their phone, DOB and last 4, for trying
verification by hand. The synthetic world's clock is 2026-03-10 14:00 Eastern,
so status "staleness" is computed against that date.

## Running it

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M      # set OLLAMA_MODEL in .env
make chat CALLER=+19735550126                  # text agent in the terminal (a demo caller's phone)

# optional: Gemini instead of Ollama. In .env set LLM_PROVIDER=gemini, GEMINI_API_KEY
# (from Google AI Studio) and GEMINI_MODEL (a current Flash model id). Free tier only
# because all data is synthetic; see docs/subprocessors.md.
python -m verity.chat --caller +19735550126 --provider gemini

# voice models (kept under models/; set HF_HOME to a disk with space if / is small)
python -m piper.download_voices en_US-lessac-medium --data-dir models/piper
uvicorn verity.app:app --host 127.0.0.1        # /voice microphone page, /dashboard for staff
```

Evals: `python -m evals.run --tag NAME` (classifier on and off, main suite and holdout; about 70
minutes on CPU with Ollama). Add `--provider gemini` to run them against Gemini (rate-limited by
`GEMINI_MAX_RPM`, so slower on the free tier). Use `--suite main --category X` for a single category. Voice: `python -m scripts.make_test_wavs &&
python -m scripts.voice_latency --runs 3`, then `python -m scripts.audio_eval`.

Compliance notes (portfolio level, not legal advice): [docs/data-flow.md](docs/data-flow.md),
[docs/subprocessors.md](docs/subprocessors.md), [docs/incident-response.md](docs/incident-response.md).

## Tests

```bash
make test
```

The tests use a separate database, `verity_test` (override with
`POSTGRES_TEST_DB`). It is created if needed and rebuilt from `db/schema.sql`
on every run, with small hand-made fixtures reloaded before each test; the
tests never depend on the seed data. They cover the tool signatures, identical
failure responses, spouses sharing a phone, general-only mode, the 24-hour
lockout, exact return keys, callback destinations, audit redaction, staleness
and office hours (frozen clock), as well as the agent's code rules, the output guard, the classifier,
name extraction, credential parsing, the voice pipeline with fake models, the Twilio Media Streams
protocol (simulated stream) and the dashboard. 334 tests.

`make test` clears `PYTHONPATH` so pytest plugins from system packages are not
loaded.

## Honest positioning

AI receptionists for accounting firms already exist. This project's
differentiation is authenticated client-specific answers, structural data
scoping, a measured eval suite, and a design shaped by the regulations
(FTC Safeguards Rule, IRC §7216). It has no customers and no production use.

# Subprocessors

> Portfolio-level documentation, not legal advice. A real firm needs its own
> counsel and its own written information security plan (WISP).

Verity is a **portfolio project**. All client data is synthetic and it is not
deployed at any firm. This file is the subprocessor list a CPA firm would
need for its FTC Safeguards Rule (GLBA) vendor oversight, written for the
demo as built.

## As built (local demo): no third-party processors

Everything runs on one machine. No caller audio, transcript or client data
leaves it.

| Function | Component | Where it runs | Data it sees | Retention |
|---|---|---|---|---|
| Database | PostgreSQL 16 (Docker, `127.0.0.1:5432`) | local | all synthetic client data, call logs, audit events | until reset |
| LLM | Ollama, `qwen3:4b-instruct-2507` (code default `qwen3:8b`) | local, CPU | caller words with SSN last 4 and DOB replaced by placeholders; tool results for the verified caller only; public firm facts | none (Ollama keeps nothing after the request; `keep_alive` only keeps the model weights loaded) |
| Speech to text | faster-whisper `base.en` (int8) | local, CPU | caller audio | none (in memory only) |
| Text to speech | Piper `en_US-lessac-medium` | local, CPU | agent reply text (after the output guard) | none |
| Web app / dashboard | FastAPI + Uvicorn on `127.0.0.1` | local | everything above | n/a |

Model weights were downloaded once from Hugging Face (Whisper, Piper voice)
and the Ollama registry. Downloading weights sends no client data.

## If this were deployed (not done, not tested)

A production version would replace local components with hosted ones. Each
would have to be vetted under the Safeguards Rule and contractually bound to
US-only processing, no training on customer data and zero (or minimal)
retention. Candidates and what must be confirmed:

| Function | Example provider type | Must confirm before use |
|---|---|---|
| Telephony | Twilio Programmable Voice + Media Streams | US region, recording disabled or retention set, BAA/DPA terms, webhook signature validation |
| LLM | hosted model API with a zero-data-retention agreement | ZDR in writing, no training, US data residency |
| STT / TTS | streaming providers with zero retention | same as LLM |
| Hosting + Postgres | AWS or GCP, US region | encryption at rest, access logging, backups in US region |
| Email/SMS for summaries and reminders | transactional provider | no message content retention beyond delivery, US region |

No provider in this table is used today. The Twilio adapter in
`verity/voice/twilio_adapter.py` is protocol-tested locally with a simulated
stream; it has **not** been tested against real Twilio (no account exists).

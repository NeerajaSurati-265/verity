# Subprocessors

> Portfolio-level documentation, not legal advice. A real firm needs its own
> counsel and its own written information security plan (WISP).

Verity is a **portfolio project**. All client data is synthetic and it is not
deployed at any firm. This file is the subprocessor list a CPA firm would
need for its FTC Safeguards Rule (GLBA) vendor oversight, written for the
demo as built.

## As built (local demo)

Since v2 the default is `LLM_PROVIDER=gemini`, so Google is a subprocessor for the LLM step (next section). If the Gemini
voice or Gemini listening option is chosen (`VOICE_STT`, `VOICE_TTS` or the voice picker), Google also gets the caller's audio or the
guarded reply text. With `LLM_PROVIDER=ollama` and the local speech models (the speech default), everything runs on one machine and
no caller audio, transcript or client data leaves it.

| Function | Component | Where it runs | Data it sees | Retention |
|---|---|---|---|---|
| Database | PostgreSQL 16 (Docker, `127.0.0.1:5432`) | local | all synthetic client data, call logs, audit events | until reset |
| LLM | Ollama, `qwen3:4b-instruct-2507` (code default `qwen3:8b`) | local, CPU | caller words with SSN last 4 and DOB replaced by placeholders; tool results for the verified caller only; public firm facts | none (Ollama keeps nothing after the request; `keep_alive` only keeps the model weights loaded) |
| Speech to text | faster-whisper `base.en` (int8) | local, CPU | caller audio | none (in memory only) |
| Text to speech | Piper, one voice per character (`en_US-lessac-medium` for v1) | local, CPU | agent reply text (after the output guard) | none |
| Web app / dashboard | FastAPI + Uvicorn on `127.0.0.1` | local | everything above | n/a |

Model weights were downloaded once from Hugging Face (Whisper, Piper voice)
and the Ollama registry. Downloading weights sends no client data.

## Optional hosted LLM: Google Gemini API (`LLM_PROVIDER=gemini`)

| Function | Component | Where it runs | Data it sees | Retention / use |
|---|---|---|---|---|
| LLM | Google Gemini API (`generateContent`), model from `GEMINI_MODEL` | Google cloud (region not chosen by us) | the same as the local LLM row: caller words with SSN last 4 and DOB replaced by placeholders and mentioned names blinded; tool results for the verified caller only; public firm facts and FAQ | per Google's Gemini API terms. On the **free tier**, Google may use prompts and responses to improve its products |

This is allowed for the portfolio build only because **all data is
synthetic** (CLAUDE.md section 11). It does not meet the deployment bar
below: a real firm would need a paid tier with no training on its data,
zero or minimal retention in writing, and US data residency. The API key
lives only in `.env` (gitignored) and is sent in a request header, never in a
URL or a log.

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

No provider in this table is used today (the optional Gemini free tier above
does not meet these terms). The Twilio adapter in
`verity/voice/twilio_adapter.py` is protocol-tested locally with a simulated
stream; it has **not** been tested against real Twilio (no account exists).

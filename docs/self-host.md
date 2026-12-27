# Self-hosting Verity (portfolio build)

Fictional businesses, fake data. These notes are for running the demo yourself, not for running a real
business on it. A real deployment needs the items under "Before real callers".

## Run it
1. `docker compose up -d` (Postgres 16), then `make db-reset seed` (synthetic data from a fixed seed).
2. `cp .env.example .env` and fill in what you need: `SSN_PEPPER` (long random), `GEMINI_API_KEY` (or
   `LLM_PROVIDER=ollama` with a local model), `WEBHOOK_SECRET` (long random).
3. `cd web && npm install && npm run build`, then `uvicorn verity.app:app` and open http://127.0.0.1:8000/play.
4. Optional: `python -m verity.outbox` (webhook delivery), `python -m verity.runtime purge` daily (deletes
   transcripts older than 7 days).

## Your own receptionist
Copy a file in `characters/`, change the business, texts, tools and `allowed_origins`, give it a new
`widget_id`, and restart: a broken file stops startup with the file and field named. New business data goes
in the tables of `db/schema_v2.sql` (see `verity/seed_domains.py` for the shape). Point
`WEBHOOK_URL_<SLUG>` at your system and check signatures as in `examples/webhook_receiver.py`.

## Before real callers (not done in this build)
- Staff sign-in on `/backoffice`, `/dashboard` and the API (the demo screens have no login).
- Paid model and speech providers under no-training, zero-retention terms; list them as subprocessors.
- A privacy review for your country (DPDP Act 2023 in India; GLBA Safeguards / state recording-consent rules
  in the US), consent and recording notices, a data-retention policy and an incident-response process.
- TLS (the compose file in phase 7 uses Caddy), secrets in a secret manager, backups, monitoring.
- Real-number telephony (Twilio adapter exists, tested only against a simulated stream) with
  `X-Twilio-Signature` validation.

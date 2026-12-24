# Phase 7: protection and deploy files

Status: done. Nothing is deployed and no account was created.

## Protection
| What | How | Default |
|---|---|---|
| New calls per visitor | sliding window, `DEMO_CALLS_PER_HOUR` | 12 |
| Turns per visitor | `DEMO_TURNS_PER_MINUTE`; over it, "please wait a moment" | 20 |
| API requests per visitor | `API_REQUESTS_PER_MINUTE`; key checks limited to 5 | 120 |
| Length of a call | `DEMO_MAX_CALL_SECONDS` | 300 (5 minutes) |
| Daily caps on the shared key | separate counters: `GEMINI_DAILY_CAP`, `GEMINI_STT_DAILY_CAP`, `GEMINI_TTS_DAILY_CAP` | 400, 60, 50 |
| Off switch | `DEMO_ENABLED=0` | on |

- **Why these caps:** Google limits requests per project **and per model** and publishes no free-tier table; AI Studio shows each
  project's limits. On 21 Dec the real daily limit was reached at 528 counted requests. The language model and Gemini listening use the
  same model, so their caps together stay under 500. The Gemini voice model's daily limit is unknown; if it is lower than the cap, the
  server notices and uses the local voice for the rest of the day.
- **Break screen:** shown when the demo is off, when our cap is used up, and when Google itself says the day's quota is gone, also in
  the middle of a call (a fixed goodbye line, then the screen). On a used-up quota it offers bring-your-own-key.
- **Own key:** covers the language model and Gemini speech for that call only, and skips the shared caps and limiter.
- **Per-minute limiter:** now a sliding window. The old one spaced every request 7.5 s apart, which slowed any turn that used a tool
  even with a single visitor.

Counters are in memory (visitor limits) or one JSON file (daily caps): right for one process, not for several.

## Deploy files
`Dockerfile` (builds the site, then the Python app, runs as a normal user), `compose.prod.yml` (app, Postgres 16 on a volume, Caddy for
HTTPS and WebSockets, webhook worker, daily transcript purge), `/healthz`, and [DEPLOY.md](../../DEPLOY.md).

Run on this laptop on 24 Dec 2026 with the fake model, then removed: HTTPS, health check, a WebSocket conversation with audio, worker,
purge, data kept after the app container was recreated, and rate limits that a faked `X-Forwarded-For` header did not get around.
Not tested: an Arm VM, a real certificate.

## Tests
tests/test_protection.py, web/tests/break.test.tsx.

# Phase 5 and 5B: business side, developers, back office

Fictional businesses, fake data. Nothing here is for sale or deployed.

## Built
| Piece | Where | Tested by |
|---|---|---|
| "Try me" page: 5 steps, illustrative pricing marked not for sale, go-live checklist with DPDP basics | `/try-me` | Playwright |
| Bring your own Gemini key: sessionStorage (localStorage only on request), sent inside the call's WebSocket, checked with one `models.get`, held by that call's provider only, never stored or logged; log filter redacts key-shaped strings | `verity/byok.py`, `web/src/lib/byok.ts` | tests/test_byok.py, web/tests/byok.test.tsx |
| Developer guide: widget, character files, tool contract, webhooks, safety and data, architecture, phone (later) | `/developers`, OpenAPI at `/developers/api`, `docs/v2/architecture.md` (Mermaid) | Playwright |
| Website widget: `widget.js` + `/api/widget/{id}` (Origin must be in the YAML's `allowed_origins`) + `/embed/{id}` (`frame-ancestors` from the same list; all other pages `'self'`) | `verity/developers_routes.py`, `web/public/widget.js` | tests/test_backoffice.py, Playwright on `/demo/glow-dental` |
| Owner dashboard: calls, verified %, refusals, guard blocks, hand-overs, actions, the clinic diary; no transcripts or numbers | `/dashboard/glow` (and the other slugs) | tests/test_backoffice.py, Playwright |
| Outbox worker: claims with SKIP LOCKED, HMAC-signed requests with timestamp, idempotency key, backoff, failed after 6 tries | `python -m verity.outbox` | tests/test_backoffice.py |
| Sample receiver (in the app) and a 50-line standalone one | `/sample-receiver/{slug}`, `examples/webhook_receiver.py` | both tested against the worker's signatures |
| Staff screens with live push and checked status moves (role `verity_staff`, status columns only) | `/backoffice/{slug}`, "See what the kitchen sees" beside each character | tests/test_backoffice.py, Playwright |
| Self-hosting notes incl. what a real deployment still needs | `docs/self-host.md` | |

## Not built
- Tools that call a business's own backend (the page says so; results reach businesses as webhooks).
- Staff login on the back office and dashboard (documented as required before real use).
- The BYOK offer on the "taking a break" screen comes with phase 7.

## Notes
- The dev database had to be rebuilt once (`make db-reset seed`) for the new tables and roles; it holds only
  seeded synthetic data. Later grant changes were applied by re-running `db/roles.sql`, which is idempotent.
- Playwright runs against the dev database with the fake LLM, so they leave a few web call logs there.

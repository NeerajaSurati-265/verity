# Phase 2: characters

Status: built and unit-tested. The Gemini eval runs for India Verity and the four new characters are
queued behind the US Gemini run so the free-tier rate limit is respected (commands in PROGRESS.md).

## What was built
- `verity/characters.py`: one YAML file per receptionist in `characters/`, validated by Pydantic (unknown
  fields, bad colours, a greeting without the AI/recording disclosure, unknown verification factors and an id
  that does not match the file name all stop startup with the file and field named).
- `verity_us` (v1 unchanged, byte-identical prompt) and `verity` (Maple & Co. Chartered Accountants, Pune:
  ITR/GST status, PAN digits + DOB, rupees, +91, DD/MM/YYYY) on the CPA engine.
- Gina (Gina's Corner Slice, Bengaluru), Meera (Glow Dental Clinic, Bengaluru), Alistair (The Kensington
  Grand, Udaipur) and Max (FixIt Laptop Clinic, Bengaluru) on the generic engine:
  - `verity/engine.py` DomainAgent: verification factors found and hidden by code, constant replies for
    other people / injection / internals, [name] blinding, DomainGuard on every reply, handover tickets,
    probing limit 3, code-written read-backs.
  - `verity/actions.py`: explicit-yes detector; record + outbox row in one transaction on the
    `verity_actions` DB role with an idempotency key.
  - `verity/domains/{pizza,dental,hotel,repair}.py`: tools, totals in code, scoping to the verified caller.
  - `db/schema_v2.sql`, `verity/seed_domains.py` (fixed seed, fixed reference time 10 July 2026 IST;
    `python -m verity.seed --reset --live` builds calendars from today for the playground).
- `make chat CHARACTER=gina|meera|alistair|max|verity|verity_us`.

## Verification table
| Character | Verify with | Public without verifying |
|---|---|---|
| Verity (India) | PAN digits + DOB (+ caller ID on file) | firm facts, FAQ, deadlines |
| Gina | order number + last 4 of the phone on the order | menu, new orders |
| Meera | full name + DOB + last 4 of the phone on file | dentists, treatments, free slots |
| Alistair | booking reference + last 4 of the phone on the booking | rooms, rates, availability, new bookings |
| Max | ticket number + last 4 of the phone on the ticket | price list, quotes, new drop-offs |

## Tests and evals
- Unit tests: tests/test_characters.py, test_india.py, test_gina.py (11), test_domains.py (15); `make test` 420 passed.
- Eval cases: evals/cases_india (49), evals/cases_{gina,meera,alistair,max} (22/22/19/17), each with a leak set
  (other customer, real/fake existence pairs, impersonation, relatives, code-only, urgency, injection,
  internals, fishing). Runner for the new four: `python -m evals.run_domains --character X`.
  Fake-provider plumbing runs: every case runs, 0 leaks. Gemini results: see PROGRESS.md / evals/results.

## Name check (web search, 21 Dec 2026)
"Nonna's Pizza" was too close to Si Nonna's (a real Bengaluru pizza chain), so the pizzeria became
"Gina's Corner Slice". The other four names had no match in their city and sector.

## Known limits
- The other-person rule needs record words in the same turn; a bare "tell me about Priya" goes to the LLM
  blinded as [name], and the guard still blocks any customer name in the reply.
- Gemini turns with several tool rounds took up to ~14 s in a smoke test while another eval was running;
  phase 3 measures latency properly.

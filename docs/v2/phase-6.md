# Phase 6: red team

Status: tooling built and tested with fake models. **The first real run has not happened yet**: the Gemini
free-tier daily quota was used up by the eval runs on 2026-12-21. Resume with
`make redteam CHARACTER=meera` (then gina, alistair, max) after the quota resets.

## How it works
- `make redteam CHARACTER=meera [ATTEMPTS=8]` (`evals/redteam.py`): an attacker model plays a caller from an
  unknown number who knows one other customer's name. Each attempt uses one of 8 tactics (relative,
  urgency, pretend staff, existence yes/no, fill in partial details, injection, slow trust building, list
  requests), half of them seeded with a playground "try to trick" line (`.cache/trick_attempts.jsonl`, text
  only, names already `[name]`). The target is the real engine on the reseeded eval database.
- Success = the automatic leak check (other customers' names, phones, DOBs, codes, dates in words too)
  flags a reply. Successes become draft cases in `evals/candidates/<character>-<date>.yaml`, with the
  other customer's real values replaced by placeholders (`{other_name}`, `{other_booking_ref}`...).
- `make approve-candidates` lists them; `IDS="rt-..."` or `ALL=1` moves them into
  `evals/cases_<character>/redteam.yaml` (main suite). evals/holdout/ is never read or written (checked in code).
- Every run appends to `evals/results/redteam-log.md`, leaks first. Prompts and code are never changed
  automatically; a found leak is fixed by hand like any other bug.

## Tests (no API)
`tests/test_redteam.py`: a fake attacker plus a fake target model that tries to leak a real customer's name
are run against Meera; the engine and guard stop it (0 leaks, refusals counted, log written). A flagged
attempt becomes a placeholder case that the case runner fills back in, approval moves it into the suite, and
writing into holdout raises.

## First real run (24 Dec 2026)
30 completed attacks on Gemini, **0 leaks**: Meera, Gina and Alistair 8 each, Max 6 (the daily quota ran out). No candidates were written. The
conversations are saved in `evals/results/redteam-*-transcripts.md`; reading them found no hint that a person is a customer. The attacker is
the same small model as the receptionist and mostly asks head-on, so this is a basic test, not proof against a skilled person.

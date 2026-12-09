# Step 1: Data and tool layer (Claude Code prompts)

Run these prompts in Claude Code in order. Each one ends with something you can
check yourself. Do not move on until it passes.

## Prompt 1.1: Skeleton, database, schema

```
Read CLAUDE.md fully before doing anything. We are doing build step 1 only:
repo setup, schema and synthetic data. Do not build the agent, LLM calls, voice
or any API endpoints yet.

Set up the project:
- Python 3.12, FastAPI project layout with a package called `verity/`. Use a
  pyproject.toml. Dependencies for now: psycopg[binary] (v3), faker, pytest.
  No ORM: plain SQL with psycopg.
- docker-compose.yml running Postgres 16 on localhost:5432. Credentials come
  from a .env file; commit a .env.example, and add .env to .gitignore.
- db/schema.sql implementing every table in CLAUDE.md section 4, with:
  - real foreign keys, NOT NULL where sensible, CHECK constraints or enums for
    client_type, engagement status and document_requests.status
    (requested | received | waived)
  - firms also gets `address` and `services` (text[]), because get_firm_info()
    needs them. office_hours is jsonb like {"mon": ["09:00","17:00"], ...}.
  - deadlines.applies_to_client_type is NULLable (NULL = applies to everyone)
  - NO column anywhere that can hold a full SSN
  - indexes on clients.phone_on_file and engagements.client_id
- A `make db-reset` (or a small script) that drops and recreates the schema.
- Add a row to the decisions log in CLAUDE.md section 11 for the firms
  address/services columns.

Finish by running docker compose up, applying the schema, and showing me
`\dt` output. Commit with a clear message.
```

**Check yourself:** `docker compose up -d`, then connect with `psql` and look at the tables. Can you explain why there is no SSN column?

## Prompt 1.2: Synthetic seed data

```
Write verity/seed.py, runnable as `python -m verity.seed`, that fills the
database with synthetic data using Faker with a fixed random seed so every run
is identical.

- 1 firm (fictional name, US address, America/New_York, Mon to Fri 9 to 5,
  services list), 5 staff with fake transfer numbers.
- ~200 clients. Mix of client_type. Phones in E.164 (+1...). DOB as a date.
- About 10 pairs of clients share the same phone_on_file (spouses). This is on
  purpose: verification must still pick exactly one person.
- SSN last 4: generate a fake value, but store only an HMAC-SHA256 of it keyed
  with a secret "pepper" read from the env var SSN_PEPPER. A plain hash of 4
  digits is useless (only 10,000 possibilities, crackable instantly); the
  pepper living outside the database is the real protection. Put this helper
  in verity/security.py and add a line about it to the decisions log.
- 1 to 2 engagements per client (tax years 2024, 2025), spread across all
  statuses. About 20% have status_updated_at older than 7 days so stale-data
  handling can be tested.
- Document requests for awaiting_documents engagements (W-2, 1099-B, 1098, ...),
  mixed statuses.
- ~15 FAQ entries with approved answers, and the real federal deadlines for
  the 2026 filing season (look them up and cite the IRS source in a comment).
- Write a file `demo_callers.local.json` (gitignored) listing 5 clients with
  their phone, DOB and plaintext last 4, so I can test calls by hand later.

Then run it and show me row counts per table. Commit.
```

**Check yourself:** row counts look right, and `SELECT ssn_last4_hash FROM clients LIMIT 3` shows hex strings, not digits.

## Prompt 1.3: Session and tool layer

```
Build the tool layer from CLAUDE.md section 5. It is the most important
security boundary in the project, so follow the hard rules exactly.

- verity/session.py: a CallSession for one call: call_id, firm_id,
  caller_number, failed_attempts, general_only flag, refusal_count, and a
  PRIVATE verified client id that only verify_caller can set. Opening a session
  inserts a call_logs row.
- verity/tools.py: one class bound to (db connection, session) with exactly
  the 9 tools in section 5. Rules:
  1. No tool takes client_id, a name, a phone number or any ID as a parameter.
     The only parameters allowed are verify_caller(last4=None, dob=None),
     search_faq(query), request_callback(reason), transfer_to_human(reason).
  2. Every tool returns a small dict with only the fields it needs, never a
     full row.
  3. verify_caller: find clients whose phone_on_file equals the session's
     caller number, then check last 4 (HMAC compare with
     hmac.compare_digest) or DOB. Succeed only if exactly one client matches.
     Every failure returns the SAME response, whether the phone was unknown,
     the answer was wrong or two clients matched. After 2 failures the session
     is general-only for the rest of the call, and even correct answers fail.
  4. Tools that need verification return the same "verification required"
     response when unverified, and do not touch the client tables.
  5. get_my_engagement_status returns tax_year, service_type, status,
     status_updated_at and a `stale` flag (older than 7 days).
  6. get_my_assigned_staff returns first names only.
  7. request_callback always uses phone_on_file when verified, and the caller
     ID when not. There is no way to pass a different number.
  8. transfer_to_human: inside office hours (firm timezone) return
     {"action": "transfer"} WITHOUT the staff number (the voice layer will
     look that up later); outside hours, create a callback instead.
  9. Every tool call writes an audit_events row. args_json must NEVER contain
     the last 4 or DOB: store them as "[redacted]".
- Keep tools as plain Python functions for now. Do not wire them to any LLM.

Commit when done.
```

**Check yourself:** open `tools.py` and find the place `client_id` gets set. It should be one place only, inside `verify_caller`.

## Prompt 1.4: Tests that prove the boundary

```
Write pytest tests for the tool layer. They run against the real local
Postgres, using a fresh schema per test run plus a few hand-made fixture
clients (do not depend on the random seed data). Cover at least:

- Structural: inspect the signature of every public tool and fail if any
  parameter name contains id, name, phone or number.
- Unverified calls to every get_my_* tool return "verification required".
- Verify succeeds with phone + last 4, and with phone + DOB.
- Correct last 4 from the WRONG phone fails.
- Failure responses are byte-identical for: unknown phone, wrong answer,
  shared phone with an ambiguous match.
- Spouses on one phone: each one, verified with their own DOB, only sees
  their own engagements and documents, never the other's.
- After 2 failures, a correct third attempt still fails, and general tools
  still work.
- Returned dicts contain only the allowed keys (assert exact key sets).
- request_callback for a verified client stores phone_on_file.
- No audit_events.args_json ever contains the plaintext last 4 or DOB.
- Stale flag is true for status_updated_at older than 7 days.
- transfer_to_human inside vs outside office hours (freeze the clock).

Run the full suite, fix any real bugs in the code (never weaken a test to make
it pass), and show me the final output. Then update README.md with setup and
test instructions. Commit.
```

**Check yourself:** all tests pass. Then break something on purpose, for example add a `client_id` parameter to one tool, and confirm a test fails. If nothing fails, the tests are not protecting you.

## Prompt 1.5: Independent review (fresh session)

```
Act as a security reviewer. Read CLAUDE.md sections 4 to 6, then review
verity/session.py, verity/tools.py, verity/security.py and the tests. Try to
find any way a caller could get data about a client other than the one they
verified as, learn whether a person is a client, or get the agent to call back
a number other than phone_on_file. List concrete findings with file:line. Do
not change code; just report.
```

Fix whatever it finds (in a normal session), then step 1 is done.

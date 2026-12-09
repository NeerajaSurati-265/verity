# Security review: phase 1 (data and tool layer)

**Scope:** `verity/session.py`, `verity/tools.py`, `verity/security.py`,
`db/schema.sql` and the tests, reviewed against CLAUDE.md sections 4 to 6 and
PLAN R3, at commit `a00c418`.

**Questions asked:** Can a caller:
1. get data about a client other than the one they verified as;
2. learn whether a person (or a phone number) is a client;
3. make the system call back a number other than `phone_on_file`?

**Reviewer:** the same agent that wrote the code, in the same session, acting
as a hostile reviewer. This is **not** an independent review. Prompt 1.5
asks for a fresh session; a second review by a different person or session is
still worth doing.

Line numbers refer to `a00c418`, before the fixes.

## Summary

| # | Finding | Severity | Status |
|---|---|---|---|
| F1 | Parallel calls bypass the 24-hour lockout (race) | High | Fixed |
| F2 | Household member on a shared phone verifies as their spouse with DOB alone | Medium | Fixed (shared phones need both factors) |
| F3 | Log scrubbing misses separated digits, number words and month dates | Medium | Fixed |
| F4 | Session caller ID and firm can be reassigned after the call opens | Low | Fixed |
| F5 | Timing difference reveals whether a caller ID is on file | Low | Fixed |
| F6 | Unlimited callbacks per call flood the staff queue | Low | Fixed |
| F7 | Agent DB connection can write anything; audit log not append-only | Medium | Fixed (`verity_agent` role) |
| A1 | Caller ID is spoofable | Design risk | Accepted, documented |
| A2 | DOB is a weak knowledge factor | Design risk | Accepted, partly mitigated by F2 |
| A3 | Third-party names a caller speaks can land in audit `args_json` | Low | Accepted |
| C1 | The LLM dispatcher must whitelist tools and arguments | Phase 2 requirement | Carried forward |
| C2 | Exceptions from tools must map to a generic reply | Phase 2 requirement | Carried forward |
| C3 | Staff dashboard must escape callback reasons and audit text | Phase 4 requirement | Carried forward |

No path was found that returns another client's data through the tools, or
that sends a callback to a number the caller speaks. Both are structural:
no tool takes an id, name or phone (`tools.py:129-322`), and the callback
destination is read from `clients.phone_on_file` or the session's caller ID
only (`tools.py:279-294`).

## Findings

### F1. Parallel calls bypass the lockout (High)

`tools.py:142` reads the failure count, and the failure is written at
`tools.py:175`. Between the two, other calls from the same number read the
same count. An attacker who spoofs a client's caller ID and places many
simultaneous calls gets 2 guesses per call instead of 5 per 24 hours. With
100 parallel calls that is 200 guesses at a 4-digit last 4, about a 2% chance
per burst.

**Fix:** `verify_caller` takes a transaction-scoped Postgres advisory lock on
`verify:<firm>:<caller number>` before reading the count. The failure insert
commits in the same transaction, so the next attempt sees it.
**Test:** `test_parallel_calls_cannot_bypass_the_lockout` puts 4 failures on
record, releases 8 simultaneous attempts, and asserts that exactly one of them
reached a real check. Without the lock the test failed 3 of 3 runs; with it, it
passed 5 of 5.

### F2. Shared phone plus DOB lets a household member verify as their spouse (Medium)

`tools.py:149-162` accepts DOB alone. The caller ID check adds nothing when
spouses share the phone, and a spouse almost always knows the other's birthday.
CLAUDE.md section 6 forbids sharing data about family members.

**Fix:** when more than one client has the caller's phone on file, both last 4
**and** DOB are required. Single-client phones still accept either, as CLAUDE.md
section 5 says. The failure response is unchanged.
**Residual risk:** a spouse who knows the partner's SSN last 4 (likely for
joint filers) can still verify as them. Knowledge checks cannot separate
members of one household. A real deployment would need a per-client PIN or a
one-time code to a personal device.
**Test change:** prompt 1.4 asked for spouses "verified with their own DOB".
Those tests now pass both factors. The isolation they check is unchanged, and
`test_shared_phone_needs_both_factors` covers the new rule.

### F3. Scrubbing misses spoken forms (Medium)

`tools.py:73-77` redacts digit runs joined by spaces or dashes only. "4, 3, 2,
1", "4.3.2.1", "four three two one", "May 17th" and "17th of May" reached
`audit_events.args_json` and `callbacks.reason` unredacted. The LLM will
paraphrase speech, so these forms are realistic.

**Fix:** new patterns for digits joined by spaces, commas, dots, dashes or
slashes, for runs of number words, and for month plus day dates. Redaction is
deliberately aggressive ("2025" and "1099" are redacted too).
**Tests:** `test_scrub_removes_spoken_numbers_and_dates`, `test_scrub_keeps_ordinary_text`.

### F4. Identity fields are mutable (Low)

`session.py:50-53`: `caller_number`, `firm_id` and `call_id` are plain
attributes. A bug in later agent code (for example, "update the caller's
number" logic) could reassign `caller_number` to someone else's phone, which
would redirect both verification and callbacks. The LLM cannot do this
directly, but it is the anchor of the whole check.

**Fix:** these three are write-once. **Test:** `test_session_identity_is_fixed_after_open`.

### F5. Timing oracle on unknown phone numbers (Low)

`tools.py:149-158`: an unknown caller ID returns no rows and skips HMAC work,
while a known one runs an HMAC per candidate. Over a phone line the difference
(microseconds) is lost in network and speech latency, so this is mostly
theoretical, but it is cheap to close.

**Fix:** with no candidate rows, one HMAC compare runs against a dummy digest.

### F6. Unlimited callbacks (Low)

`tools.py:279-300` and `tools.py:313-322`: each `request_callback` or out-of-hours
`transfer_to_human` inserts a row. One caller, or a prompt-injected loop, can
fill the staff queue.

**Fix:** at most 2 callbacks per call. Further requests return the same
confirmation (a callback is already booked) and are audited as
`suppressed:limit`. **Test:** `test_callbacks_per_call_are_capped`.

### F7. Over-privileged DB connection (Medium, defense in depth)

The agent would connect as the database owner, so a bug anywhere in agent code
could modify client records (CLAUDE.md says the agent is read-only), or edit
and delete audit events.

**Fix:** `db/roles.sql` creates the `verity_agent` role. It can read the
firm, client and work tables. It can insert `call_logs`, `callbacks` and
`audit_events`, and update only four `call_logs` columns. It has no UPDATE,
DELETE or TRUNCATE on `audit_events`. `verity.db.connect_agent()` uses it,
and the whole test suite now runs as this role.
**Limit:** `connect_agent` uses `SET ROLE` on the admin login. This guards
against code bugs, not against someone who can run SQL. Production should use a
separate LOGIN role with its own password.
**Test:** `test_agent_db_role_cannot_change_client_data_or_audit`.

## Accepted risks

- **A1. Caller ID spoofing.** Verification is anchored on caller ID, which can
  be spoofed. The knowledge check is the second factor, and R3 plus F1 limit
  guessing. Phase 3 could record Twilio's STIR/SHAKEN attestation
  (`StirVerstat`) and require a full attestation for client-specific answers.
  That is untested and needs a Twilio account.
- **A2. DOB is weak.** Birthdays are often public. CLAUDE.md allows last 4 *or*
  DOB. F2 requires both on shared phones; the system prompt (phase 2) will ask
  for last 4 first.
- **A3. Names in audit logs.** `search_faq(query)` and callback reasons can
  contain names the caller says ("is John Smith a client"). The audit log is
  staff-only, and these names are needed to review probing. This is accepted;
  digits and dates are redacted.
- **Lockout denial of service** (recorded in CLAUDE.md section 11): anyone
  spoofing a client's number can lock that client out for 24 hours.

## Carried forward

- **C1 (phase 2).** The LLM's tool calls must go through a dispatcher that
  accepts only the names in `PUBLIC_TOOLS` and only the parameters in each
  signature. It must reject extra keys such as `client_id` and coerce values to
  strings. Methods starting with `_` must never be reachable.
- **C2 (phase 2).** Any exception raised in a tool (for example a missing
  pepper or a database error) must turn into the generic "I don't have that
  information" reply, never a stack trace or error text.
- **C3 (phase 4).** The dashboard shows caller-influenced text (callback
  reasons, audit args, summaries). Jinja2 autoescape must stay on.

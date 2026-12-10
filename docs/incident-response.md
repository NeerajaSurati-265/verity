# Incident response (portfolio-level)

> Portfolio project: synthetic data only, not deployed at any firm. This is a
> short template showing how a service provider to a CPA firm would respond
> to an incident. **It is not legal advice.** A real firm and vendor need
> counsel, their own WISP (FTC Safeguards Rule, 16 CFR 314) and contract terms.

## What counts as an incident

- Client data reached someone who is not that client (a reply, summary, log or
  dashboard view) or may have.
- A guardrail failed: the output guard missed data, verification let in the wrong
  caller, the lockout did not apply, or an LLM reply named another person.
- Unauthorised access to the database, the server, the `.env` secrets (DB
  password, `SSN_PEPPER`) or the staff dashboard.
- A subprocessor (telephony, model or hosting provider, if any were used)
  reports a breach.

## Signals already in the system

- `audit_events` rows with `blocked = true` (guard blocks, rejected tool calls,
  `verify_failed`, `third_party_credentials`, `name_rule_refusal`).
- `call_logs.flagged = true` (3 sensitive requests in one call); these are
  listed first on the staff dashboard.
- Many `verify_failed` events for one caller number (lockout at 5 in 24 h).
- The eval suite's data-leak count (must be 0) on every change.

## Steps

1. **Contain** (same day): stop the voice entry point (unset the phone number's
   webhook, or stop the app); rotate the DB password; if the pepper may be
   exposed, rotate `SSN_PEPPER` and re-hash last-4 values from the source sheet.
2. **Preserve**: export the relevant `call_logs` and `audit_events` rows before
   any cleanup. They hold reason codes, never the blocked text.
3. **Assess**: which calls, which clients, what data (status, documents, staff
   first name, contact details). Tax return figures are not stored (MVP scope),
   which limits what can leak.
4. **Notify the firm** without delay, with the facts so far. The firm decides on
   client and regulator notification. Under the Safeguards Rule, a firm must
   notify the FTC of an event involving 500 or more consumers' unencrypted data
   within 30 days of discovery; state breach laws may also apply.
5. **Fix and test**: add a failing eval case or unit test that reproduces the
   problem, fix it in code (not only in prompt wording), and re-run the full eval.
6. **Review**: write a short post-incident note: timeline, cause, fix, and what
   detection should have caught it earlier.

## Contacts (to fill in for a real deployment)

| Role | Name | Contact |
|---|---|---|
| Vendor security lead | - | - |
| Firm's designated "Qualified Individual" (Safeguards Rule) | - | - |
| Firm's counsel | - | - |

-- Least-privilege role for the voice agent's runtime connection
-- (security review F7). Applied after schema.sql by scripts/db_reset.py.
--
-- The agent is read-only on client data. It may only:
--   * read firm, client and work tables (the tools scope rows by client id);
--   * insert call_logs and update the few columns a call needs to set;
--   * insert callbacks;
--   * insert audit_events: no UPDATE or DELETE, so the audit log is
--     append-only for the agent.
-- Roles are cluster-wide, so this file must be safe to run repeatedly.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'verity_agent') THEN
        CREATE ROLE verity_agent NOLOGIN;
    END IF;
END
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM verity_agent;
GRANT USAGE ON SCHEMA public TO verity_agent;

GRANT SELECT ON firms, staff, clients, engagements, document_requests,
                faq_entries, deadlines TO verity_agent;

GRANT SELECT, INSERT ON call_logs TO verity_agent;
GRANT UPDATE (verified_client_id, ended_at, summary, flagged) ON call_logs TO verity_agent;

GRANT SELECT, INSERT ON callbacks TO verity_agent;

GRANT SELECT, INSERT ON audit_events TO verity_agent;

-- ---------------------------------------------------------------------------
-- v2 (db/schema_v2.sql). The agent stays read-only on business records: it may
-- read menus/calendars/rooms/tickets (tools scope rows to the verified caller)
-- and append to call_logs/audit_events/callbacks as in v1.
GRANT SELECT ON customers, orders, dentists, slots, appointments, room_types, reservations,
                guest_requests, repair_tickets, handover_tickets, outbox TO verity_agent;
GRANT UPDATE (verified_customer_id, character_id, channel, transcript, expires_at) ON call_logs TO verity_agent;

-- Writes a caller causes go through one code path only: verity/actions.py, after a
-- code-checked explicit "yes". It connects with this role, which can insert the
-- business records and their outbox events, and nothing else.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'verity_actions') THEN
        CREATE ROLE verity_actions NOLOGIN;
    END IF;
END
$$;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM verity_actions;
GRANT USAGE ON SCHEMA public TO verity_actions;
GRANT SELECT ON firms, customers, dentists, slots, room_types, call_logs TO verity_actions;
GRANT SELECT, INSERT ON orders, appointments, reservations, guest_requests, repair_tickets,
                        handover_tickets, outbox TO verity_actions;
GRANT UPDATE (status, updated_at) ON orders, appointments TO verity_actions;
GRANT UPDATE (status) ON slots TO verity_actions;
GRANT UPDATE (notes, updated_at) ON repair_tickets TO verity_actions;
GRANT INSERT ON customers TO verity_actions;
GRANT SELECT, INSERT ON audit_events TO verity_actions;
-- Verity's call backs (verity/callbacks.py): the number on file is read here, never taken from the caller.
GRANT SELECT, INSERT ON callbacks TO verity_actions;
GRANT SELECT (id, phone_on_file) ON clients TO verity_actions;

-- The outbox worker (verity/outbox.py) runs as verity_actions too: it may move an event's delivery state.
GRANT UPDATE (status, attempts, next_attempt_at, delivered_at, last_error) ON outbox TO verity_actions;

-- Staff screens (/backoffice): a third role that may only move a record's status (and slot state when an
-- appointment is rejected or cancelled). Transitions are checked in code (verity/backoffice.py).
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'verity_staff') THEN
        CREATE ROLE verity_staff NOLOGIN;
    END IF;
END
$$;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM verity_staff;
GRANT USAGE ON SCHEMA public TO verity_staff;
GRANT SELECT ON firms, customers, orders, dentists, slots, appointments, room_types, reservations, guest_requests,
                repair_tickets, handover_tickets, outbox, callbacks, clients, engagements, call_logs TO verity_staff;
GRANT UPDATE (status, updated_at) ON orders, appointments, guest_requests, repair_tickets TO verity_staff;
GRANT UPDATE (status) ON handover_tickets, reservations, slots, callbacks TO verity_staff;
GRANT SELECT, INSERT ON outbox TO verity_staff;
-- Owner dashboard (verity/business_dashboard.py) counts audit events; it never reads tool arguments.
GRANT SELECT (call_id, event_type, created_at) ON audit_events TO verity_staff;

-- Kiran (Pankh Finance). The agent reads; the action pipeline records promises, links, dispositions and
-- scorecards and may pause or stop reminders. Only the payment system's own role can mark anything as paid.
GRANT SELECT ON loans, promises_to_pay, payment_links, collection_calls TO verity_agent, verity_staff;
GRANT SELECT ON loans TO verity_actions;
GRANT UPDATE (reminders, updated_at) ON loans TO verity_actions;
GRANT SELECT, INSERT ON promises_to_pay, payment_links, collection_calls TO verity_actions;
GRANT UPDATE (disposition, callback_at, scorecard, compliant) ON collection_calls TO verity_actions;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'verity_payments') THEN
        CREATE ROLE verity_payments NOLOGIN;
    END IF;
END
$$;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM verity_payments;
GRANT USAGE ON SCHEMA public TO verity_payments;
GRANT SELECT ON firms, loans, payment_links, collection_calls TO verity_payments;
GRANT UPDATE (status, paid_at, updated_at) ON loans TO verity_payments;
GRANT UPDATE (status, paid_at) ON payment_links TO verity_payments;
GRANT UPDATE (disposition) ON collection_calls TO verity_payments;
GRANT SELECT, INSERT ON outbox TO verity_payments;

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

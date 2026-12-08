-- Verity schema (CLAUDE.md section 4).
-- Applied by scripts/db_reset.py, which drops and recreates the `public` schema first.
--
-- Security notes:
--   * There is deliberately NO column anywhere that can hold a full SSN.
--     clients.ssn_last4_hash stores HMAC-SHA256(pepper, last4) as 64 hex chars;
--     the CHECK constraint rejects anything else (e.g. raw digits).
--   * The agent is read-only; only seed/ingestion code writes client tables.

-- ---------------------------------------------------------------------------
-- Enums
-- ---------------------------------------------------------------------------
CREATE TYPE client_type AS ENUM ('individual', 'business', 'estimated_payer');

CREATE TYPE engagement_status AS ENUM (
    'not_started',
    'awaiting_documents',
    'in_progress',
    'ready_for_signature',
    'filed',
    'on_hold'
);

CREATE TYPE document_request_status AS ENUM ('requested', 'received', 'waived');

CREATE TYPE callback_status AS ENUM ('pending', 'completed', 'cancelled');

-- ---------------------------------------------------------------------------
-- Firms and staff
-- ---------------------------------------------------------------------------
CREATE TABLE firms (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name         text   NOT NULL,
    phone        text   NOT NULL CHECK (phone ~ '^\+[1-9][0-9]{7,14}$'),  -- E.164
    address      text   NOT NULL,
    services     text[] NOT NULL DEFAULT '{}',
    -- e.g. {"mon": ["09:00","17:00"], ..., "sat": null}
    office_hours jsonb  NOT NULL CHECK (jsonb_typeof(office_hours) = 'object'),
    timezone     text   NOT NULL  -- IANA name, e.g. America/New_York
);

CREATE TABLE staff (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id         bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    name            text   NOT NULL,
    role            text   NOT NULL,
    transfer_number text   CHECK (transfer_number ~ '^\+[1-9][0-9]{7,14}$')
);

-- ---------------------------------------------------------------------------
-- Clients and their work
-- ---------------------------------------------------------------------------
CREATE TABLE clients (
    id             bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id        bigint      NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    full_name      text        NOT NULL,
    phone_on_file  text        NOT NULL CHECK (phone_on_file ~ '^\+[1-9][0-9]{7,14}$'),
    email          text,
    dob            date        NOT NULL,
    -- HMAC-SHA256 hex digest only. Can never hold digits of an SSN.
    ssn_last4_hash text        NOT NULL CHECK (ssn_last4_hash ~ '^[0-9a-f]{64}$'),
    client_type    client_type NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);

-- Verification looks clients up by caller ID. Not unique: spouses share phones.
CREATE INDEX clients_phone_on_file_idx ON clients (phone_on_file);

CREATE TABLE engagements (
    id                bigint            GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id         bigint            NOT NULL REFERENCES clients (id) ON DELETE CASCADE,
    tax_year          smallint          NOT NULL CHECK (tax_year BETWEEN 2000 AND 2100),
    service_type      text              NOT NULL,
    status            engagement_status NOT NULL,
    assigned_staff_id bigint            REFERENCES staff (id) ON DELETE SET NULL,
    status_updated_at timestamptz       NOT NULL DEFAULT now(),
    UNIQUE (client_id, tax_year, service_type)
);

CREATE INDEX engagements_client_id_idx ON engagements (client_id);

CREATE TABLE document_requests (
    id            bigint                  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    engagement_id bigint                  NOT NULL REFERENCES engagements (id) ON DELETE CASCADE,
    document_name text                    NOT NULL,
    status        document_request_status NOT NULL DEFAULT 'requested',
    requested_at  timestamptz             NOT NULL DEFAULT now()
);

CREATE INDEX document_requests_engagement_id_idx ON document_requests (engagement_id);

-- ---------------------------------------------------------------------------
-- General (non-client) content
-- ---------------------------------------------------------------------------
CREATE TABLE faq_entries (
    id              bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id         bigint      NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    question        text        NOT NULL,
    approved_answer text        NOT NULL,
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE deadlines (
    id                     bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id                bigint      NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    name                   text        NOT NULL,
    due_date               date        NOT NULL,
    applies_to_client_type client_type  -- NULL = applies to everyone
);

-- ---------------------------------------------------------------------------
-- Call handling
-- ---------------------------------------------------------------------------
CREATE TABLE callbacks (
    id           bigint          GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id      bigint          NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    client_id    bigint          REFERENCES clients (id) ON DELETE SET NULL,  -- NULL if unverified
    phone        text            NOT NULL,
    reason       text            NOT NULL,
    requested_at timestamptz     NOT NULL DEFAULT now(),
    status       callback_status NOT NULL DEFAULT 'pending'
);

CREATE TABLE call_logs (
    id                 bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id            bigint      NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    call_id            text        NOT NULL UNIQUE,
    caller_number      text        NOT NULL,
    verified_client_id bigint      REFERENCES clients (id) ON DELETE SET NULL,
    started_at         timestamptz NOT NULL DEFAULT now(),
    ended_at           timestamptz,
    summary            text,
    flagged            boolean     NOT NULL DEFAULT false,
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);

CREATE TABLE audit_events (
    id             bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    call_id        text        NOT NULL REFERENCES call_logs (call_id) ON DELETE CASCADE,
    event_type     text        NOT NULL,
    tool_name      text,
    args_json      jsonb       NOT NULL DEFAULT '{}'::jsonb,
    result_summary text,
    blocked        boolean     NOT NULL DEFAULT false,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX audit_events_call_id_idx ON audit_events (call_id);

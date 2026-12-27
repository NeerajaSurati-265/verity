-- Verity v2 schema: the businesses behind Gina, Meera, Alistair and Max.
-- Applied after schema.sql by scripts/db_reset.py. Additive only: v1 tables are unchanged
-- except firms.slug and call_logs.verified_customer_id / character_id (nullable, new).
--
-- Each business is a row in `firms` (so call_logs, audit_events and callbacks work as in v1).
-- Money is stored in paise (integer), never floats. Every write that a caller causes goes
-- through the action pipeline (verity/actions.py): validated in code, read back, explicit
-- "yes" from the caller, then one transaction that writes the record AND an outbox row.
-- Each such record carries an idempotency_key, so a retried commit never duplicates it.

ALTER TABLE firms ADD COLUMN slug text UNIQUE;
ALTER TABLE firms ADD COLUMN kind text;            -- cpa_firm | ca_firm | pizza | dental | hotel | repair

CREATE TABLE customers (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id     bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    full_name   text   NOT NULL,
    phone       text   NOT NULL CHECK (phone ~ '^\+[1-9][0-9]{7,14}$'),
    dob         date,
    email       text,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX customers_firm_phone_idx ON customers (firm_id, phone);

ALTER TABLE call_logs ADD COLUMN verified_customer_id bigint REFERENCES customers (id) ON DELETE SET NULL;
ALTER TABLE call_logs ADD COLUMN character_id text;
ALTER TABLE call_logs ADD COLUMN channel text NOT NULL DEFAULT 'phone';   -- phone | web | widget | chat
-- Web playground transcripts expire (privacy line: 7 days). Phone calls keep v1 behaviour.
ALTER TABLE call_logs ADD COLUMN transcript jsonb;
ALTER TABLE call_logs ADD COLUMN expires_at timestamptz;

-- ------------------------------------------------------------------ Gina: Gina's Corner Slice
CREATE TYPE order_status AS ENUM ('new', 'preparing', 'ready', 'done', 'cancelled');

CREATE TABLE orders (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id         bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    order_no        text   NOT NULL,                       -- spoken to the caller, e.g. "NP-4821"
    call_id         text   REFERENCES call_logs (call_id) ON DELETE SET NULL,
    customer_name   text   NOT NULL,
    phone           text   CHECK (phone IS NULL OR phone ~ '^\+[1-9][0-9]{7,14}$'),
    items           jsonb  NOT NULL CHECK (jsonb_typeof(items) = 'array'),
    subtotal_paise  integer NOT NULL CHECK (subtotal_paise >= 0),
    gst_paise       integer NOT NULL CHECK (gst_paise >= 0),
    total_paise     integer NOT NULL CHECK (total_paise = subtotal_paise + gst_paise),
    fulfilment      text   NOT NULL CHECK (fulfilment IN ('pickup', 'delivery')),
    address         text,
    status          order_status NOT NULL DEFAULT 'new',
    idempotency_key text   NOT NULL UNIQUE,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (firm_id, order_no)
);

-- ------------------------------------------------------------------ Meera: Glow Dental Clinic
CREATE TABLE dentists (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id   bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    name      text   NOT NULL,
    specialty text   NOT NULL
);

CREATE TYPE slot_status AS ENUM ('free', 'booked', 'blocked');

CREATE TABLE slots (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id      bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    dentist_id   bigint NOT NULL REFERENCES dentists (id) ON DELETE CASCADE,
    starts_at    timestamptz NOT NULL,
    duration_min smallint NOT NULL DEFAULT 30,
    status       slot_status NOT NULL DEFAULT 'free',
    UNIQUE (dentist_id, starts_at)
);

CREATE TYPE appointment_status AS ENUM ('booked', 'confirmed', 'rejected', 'cancelled', 'completed');

CREATE TABLE appointments (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id         bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    customer_id     bigint NOT NULL REFERENCES customers (id) ON DELETE CASCADE,
    slot_id         bigint NOT NULL REFERENCES slots (id),
    treatment       text   NOT NULL,
    status          appointment_status NOT NULL DEFAULT 'booked',
    call_id         text   REFERENCES call_logs (call_id) ON DELETE SET NULL,
    idempotency_key text   NOT NULL UNIQUE,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
-- One live appointment per slot.
CREATE UNIQUE INDEX appointments_live_slot_idx ON appointments (slot_id) WHERE status IN ('booked', 'confirmed');

-- ------------------------------------------------------------------ Alistair: The Kensington Grand
CREATE TABLE room_types (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id     bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    code        text   NOT NULL,
    name        text   NOT NULL,
    rate_paise  integer NOT NULL CHECK (rate_paise > 0),     -- per night, before GST
    capacity    smallint NOT NULL,
    inventory   smallint NOT NULL,                           -- rooms of this type
    description text   NOT NULL,
    UNIQUE (firm_id, code)
);

CREATE TYPE reservation_status AS ENUM ('booked', 'checked_in', 'checked_out', 'cancelled');

CREATE TABLE reservations (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id             bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    booking_ref         text   NOT NULL,
    customer_id         bigint NOT NULL REFERENCES customers (id) ON DELETE CASCADE,
    room_type_id        bigint NOT NULL REFERENCES room_types (id),
    room_no             text,
    check_in            date   NOT NULL,
    check_out           date   NOT NULL CHECK (check_out > check_in),
    guests              smallint NOT NULL CHECK (guests > 0),
    total_paise         integer NOT NULL CHECK (total_paise >= 0),
    status              reservation_status NOT NULL DEFAULT 'booked',
    call_id             text   REFERENCES call_logs (call_id) ON DELETE SET NULL,
    idempotency_key     text   NOT NULL UNIQUE,
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (firm_id, booking_ref)
);

CREATE TYPE request_kind AS ENUM ('room_service', 'housekeeping', 'late_checkout');
CREATE TYPE request_status AS ENUM ('new', 'in_progress', 'done', 'declined');

CREATE TABLE guest_requests (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id         bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    reservation_id  bigint NOT NULL REFERENCES reservations (id) ON DELETE CASCADE,
    kind            request_kind NOT NULL,
    details         jsonb  NOT NULL DEFAULT '{}'::jsonb,
    total_paise     integer CHECK (total_paise IS NULL OR total_paise >= 0),
    status          request_status NOT NULL DEFAULT 'new',
    call_id         text   REFERENCES call_logs (call_id) ON DELETE SET NULL,
    idempotency_key text   NOT NULL UNIQUE,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------ Max: FixIt Laptop Clinic
CREATE TYPE repair_status AS ENUM ('received', 'diagnosing', 'waiting_for_parts', 'ready_for_pickup', 'collected');

CREATE TABLE repair_tickets (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id         bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    ticket_no       text   NOT NULL,
    customer_id     bigint NOT NULL REFERENCES customers (id) ON DELETE CASCADE,
    device          text   NOT NULL,
    issue           text   NOT NULL,
    quote_paise     integer CHECK (quote_paise IS NULL OR quote_paise >= 0),
    status          repair_status NOT NULL DEFAULT 'received',
    dropoff_at      timestamptz,
    notes           jsonb  NOT NULL DEFAULT '[]'::jsonb,
    call_id         text   REFERENCES call_logs (call_id) ON DELETE SET NULL,
    idempotency_key text   NOT NULL UNIQUE,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (firm_id, ticket_no)
);

-- ------------------------------------------------------------------ shared: handover and outbox
CREATE TYPE handover_status AS ENUM ('open', 'called_back', 'closed');

CREATE TABLE handover_tickets (
    id                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id              bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    call_id              text   REFERENCES call_logs (call_id) ON DELETE SET NULL,
    verified             boolean NOT NULL DEFAULT false,
    customer_id          bigint REFERENCES customers (id) ON DELETE SET NULL,
    client_id            bigint REFERENCES clients (id) ON DELETE SET NULL,
    reason               text   NOT NULL,        -- scrubbed (digits redacted), never other people's data
    summary              text   NOT NULL DEFAULT '',
    urgency              text   NOT NULL DEFAULT 'normal' CHECK (urgency IN ('normal', 'urgent')),
    callback_expected    text   NOT NULL DEFAULT '',
    status               handover_status NOT NULL DEFAULT 'open',
    idempotency_key      text   NOT NULL UNIQUE,
    created_at           timestamptz NOT NULL DEFAULT now()
);

CREATE TYPE outbox_status AS ENUM ('pending', 'delivered', 'failed');

CREATE TABLE outbox (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id         bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    event_type      text   NOT NULL,          -- order.placed, appointment.booked, handover.requested, ...
    payload         jsonb  NOT NULL,
    target          text   NOT NULL DEFAULT 'webhook',   -- webhook | sample_receiver (email, whatsapp later)
    idempotency_key text   NOT NULL,
    status          outbox_status NOT NULL DEFAULT 'pending',
    attempts        smallint NOT NULL DEFAULT 0,
    next_attempt_at timestamptz NOT NULL DEFAULT now(),
    delivered_at    timestamptz,
    last_error      text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (idempotency_key, target)
);
CREATE INDEX outbox_due_idx ON outbox (status, next_attempt_at);

-- The local sample receiver (stands in for a business's own system; verity/app.py /sample-receiver).
-- Deduplicates by idempotency key, so a redelivered event is stored once.
CREATE TABLE webhook_inbox (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business        text   NOT NULL,
    event_type      text   NOT NULL,
    idempotency_key text   NOT NULL UNIQUE,
    payload         jsonb  NOT NULL,
    received_at     timestamptz NOT NULL DEFAULT now(),
    deliveries      integer NOT NULL DEFAULT 1
);

-- ------------------------------------------------------------------ Kiran: Pankh Finance (EMI reminder calls)
-- The one receptionist that makes calls. `loans.status` becomes 'paid' only through the verity_payments role
-- (verity/payments.py, the simulated payment system): neither the agent nor the action pipeline can set it.
CREATE TABLE loans (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id     bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    customer_id bigint NOT NULL REFERENCES customers (id) ON DELETE CASCADE,
    loan_no     text   NOT NULL CHECK (loan_no ~ '^[0-9]{10}$'),
    product     text   NOT NULL,
    emi_paise   integer NOT NULL CHECK (emi_paise > 0),
    due_date    date   NOT NULL,
    timezone    text   NOT NULL DEFAULT 'Asia/Kolkata',       -- the borrower's own, for permitted calling hours
    status      text   NOT NULL DEFAULT 'due' CHECK (status IN ('due', 'paid')),
    paid_at     timestamptz,
    reminders   text   NOT NULL DEFAULT 'active' CHECK (reminders IN ('active', 'paused', 'stopped')),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (firm_id, loan_no)
);

-- A promise is not a payment: it lives in its own table and never changes the loan.
CREATE TABLE promises_to_pay (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id         bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    loan_id         bigint NOT NULL REFERENCES loans (id) ON DELETE CASCADE,
    amount_paise    integer NOT NULL CHECK (amount_paise > 0),
    promised_for    date   NOT NULL,
    call_id         text   REFERENCES call_logs (call_id) ON DELETE SET NULL,
    idempotency_key text   NOT NULL UNIQUE,
    cleared         boolean NOT NULL DEFAULT false,           -- the demo's "start again" button
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE payment_links (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id         bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    loan_id         bigint NOT NULL REFERENCES loans (id) ON DELETE CASCADE,
    token           text   NOT NULL UNIQUE,                   -- unguessable; shown only to the caller it was made for
    amount_paise    integer NOT NULL CHECK (amount_paise > 0),
    status          text   NOT NULL DEFAULT 'sent' CHECK (status IN ('sent', 'paid')),
    call_id         text   REFERENCES call_logs (call_id) ON DELETE SET NULL,
    idempotency_key text   NOT NULL UNIQUE,
    cleared         boolean NOT NULL DEFAULT false,           -- the demo's "start again" button
    created_at      timestamptz NOT NULL DEFAULT now(),
    paid_at         timestamptz
);

-- One row per call Kiran makes: what came of it, and its compliance scorecard (verity/compliance.py).
CREATE TABLE collection_calls (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firm_id     bigint NOT NULL REFERENCES firms (id) ON DELETE CASCADE,
    loan_id     bigint NOT NULL REFERENCES loans (id) ON DELETE CASCADE,
    call_id     text   NOT NULL UNIQUE REFERENCES call_logs (call_id) ON DELETE CASCADE,
    disposition text   NOT NULL DEFAULT 'none' CHECK (disposition IN
                    ('none', 'wrong_party', 'callback', 'link_sent', 'promise_to_pay', 'paid', 'handover', 'opt_out')),
    callback_at timestamptz,
    started_at  timestamptz NOT NULL,
    scorecard   jsonb,
    compliant   boolean
);
CREATE INDEX collection_calls_started_idx ON collection_calls (firm_id, started_at);

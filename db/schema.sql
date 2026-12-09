-- PostgreSQL 16 schema for the transfers service (Task 1).

CREATE TABLE customers (
    -- Identity column: the database hands out ids, so two rows can never clash.
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Blocks empty or whitespace-only names, which would be useless on a receipt.
    CONSTRAINT customers_name_not_blank CHECK (length(trim(name)) > 0)
);

CREATE TABLE recipients (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id BIGINT NOT NULL,
    name        TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- A recipient belongs to exactly one customer; RESTRICT stops deleting a customer
    -- who still has recipients, so money records are never silently lost.
    CONSTRAINT recipients_customer_fk
        FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE RESTRICT,

    CONSTRAINT recipients_name_not_blank CHECK (length(trim(name)) > 0),

    -- Needed so transfers can point at the PAIR (recipient, owner). See transfers_recipient_owner_fk.
    CONSTRAINT recipients_id_customer_unique UNIQUE (id, customer_id)
);

CREATE TABLE transfers (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id BIGINT NOT NULL,
    recipient_id BIGINT NOT NULL,
    -- NUMERIC is exact decimal maths; float would drift by fractions of a cent.
    amount      NUMERIC(12,2) NOT NULL,
    fee         NUMERIC(12,2) NOT NULL,
    total       NUMERIC(12,2) NOT NULL,
    status      TEXT NOT NULL DEFAULT 'PENDING',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- The customer must exist, and their transfers cannot be deleted by deleting them.
    CONSTRAINT transfers_customer_fk
        FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE RESTRICT,

    -- Stronger than a plain recipient FK: the recipient must belong to THIS customer,
    -- so nobody can send money to another customer's saved recipient, even by a bug.
    CONSTRAINT transfers_recipient_owner_fk
        FOREIGN KEY (recipient_id, customer_id) REFERENCES recipients (id, customer_id)
        ON DELETE RESTRICT,

    -- The brief's limits: USD 10 to USD 1,000 inclusive.
    CONSTRAINT transfers_amount_range CHECK (amount BETWEEN 10.00 AND 1000.00),

    -- A negative fee would pay the customer instead of charging them.
    CONSTRAINT transfers_fee_not_negative CHECK (fee >= 0),

    -- The customer pays amount + fee; the stored total can never disagree with its parts.
    CONSTRAINT transfers_total_matches CHECK (total = amount + fee),

    -- Only the four lifecycle states from the brief; a typo like 'PAYED' is rejected.
    CONSTRAINT transfers_status_valid CHECK (status IN ('PENDING', 'PAID', 'FAILED', 'CANCELLED'))
);

-- Query (a): PENDING transfers older than 1 hour. Partial index holds only PENDING rows,
-- so it stays small and the "older than" range scan on created_at is fast.
CREATE INDEX transfers_pending_created_at_idx
    ON transfers (created_at)
    WHERE status = 'PENDING';

-- Query (b): totals per customer for this month. Finds this month's rows by created_at range.
CREATE INDEX transfers_created_at_idx
    ON transfers (created_at);

-- Query (c): customers with no transfer (NOT EXISTS lookup by customer_id).
-- Also serves GET /customers/{id}/transfers, newest first.
CREATE INDEX transfers_customer_created_at_idx
    ON transfers (customer_id, created_at DESC);

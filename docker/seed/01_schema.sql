-- Claims-style source schema for M0 development and testing.
-- Mirrors a government health/benefits adjudication system.
-- Contains deliberate dirty rows so DQ and quarantine paths have something to catch.

CREATE TABLE IF NOT EXISTS providers (
    provider_id   SERIAL PRIMARY KEY,
    provider_name VARCHAR(200) NOT NULL,
    npi           CHAR(10),               -- National Provider Identifier (CUI)
    specialty     VARCHAR(100),
    active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS members (
    member_id    SERIAL PRIMARY KEY,
    ssn          CHAR(11),                -- PII: Social Security Number
    first_name   VARCHAR(100) NOT NULL,
    last_name    VARCHAR(100) NOT NULL,
    dob          DATE,                    -- PII: Date of birth
    gender       CHAR(1),
    plan_id      VARCHAR(20) NOT NULL,
    enrolled_at  DATE NOT NULL,
    terminated_at DATE
);

CREATE TABLE IF NOT EXISTS claims (
    claim_id        SERIAL PRIMARY KEY,
    member_id       INTEGER,   -- no FK: legacy source has orphan records (caught by DQ referential_integrity rule)
    provider_id     INTEGER,   -- no FK: same reason
    service_date    DATE NOT NULL,
    procedure_code  VARCHAR(10),          -- ICD/CPT (CUI)
    diagnosis_code  VARCHAR(10),          -- ICD (PHI)
    claim_amount    NUMERIC(12, 2),
    paid_amount     NUMERIC(12, 2),
    claim_status    VARCHAR(20) NOT NULL, -- SUBMITTED | APPROVED | DENIED | PENDING
    submitted_at    TIMESTAMP NOT NULL DEFAULT NOW(),
    processed_at    TIMESTAMP,
    denial_reason   VARCHAR(500)
);

-- Quarantine table: bad claim records land here with a reason code
CREATE TABLE IF NOT EXISTS claims_quarantine (
    qid          SERIAL PRIMARY KEY,
    source_row   JSONB NOT NULL,
    reason_code  VARCHAR(100) NOT NULL,
    detected_at  TIMESTAMP NOT NULL DEFAULT NOW()
);

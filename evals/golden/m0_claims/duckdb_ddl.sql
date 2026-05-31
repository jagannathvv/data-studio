-- Golden file: expected DuckDB DDL for m0_claims spec.
-- Any compiler change that alters this output must be deliberate and reviewed.

CREATE OR REPLACE TABLE raw_claims (
    claim_id INTEGER NOT NULL,
    member_id INTEGER,
    claim_amount DECIMAL,
    claim_status VARCHAR NOT NULL,
    _extracted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    _load_mode VARCHAR NOT NULL
);
CREATE OR REPLACE TABLE raw_claims_quarantine (
    qid INTEGER NOT NULL,
    source_row JSON NOT NULL,
    reason_code VARCHAR NOT NULL,
    detected_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE OR REPLACE TABLE dim_claims (
    claim_id INTEGER NOT NULL,
    member_id INTEGER,
    claim_amount DECIMAL,
    claim_status VARCHAR NOT NULL
);

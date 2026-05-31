"""
Integration tests against live Docker Postgres (docker-source-postgres-1, port 5433).
Run with: pytest -m integration
Skip automatically if Postgres is unreachable.
"""
from __future__ import annotations

import pytest

from adapter_postgres.adapter import PostgresAdapter
from adapters.base import SourceProfile
from spec.ir import LoadMode

DSN = "host=localhost port=5433 user=studio password=studio_dev_only dbname=source"


def _pg_available() -> bool:
    try:
        import psycopg2
        conn = psycopg2.connect(DSN, connect_timeout=2)
        conn.close()
        return True
    except Exception:
        return False


pg_required = pytest.mark.skipif(
    not _pg_available(),
    reason="Docker Postgres not reachable on port 5433"
)


@pg_required
@pytest.mark.integration
class TestPostgresAdapterLiveDiscover:
    def setup_method(self):
        self.adapter = PostgresAdapter(dsn=DSN)

    def test_discover_claims_returns_profile(self):
        profile = self.adapter.discover("claims")
        assert isinstance(profile, SourceProfile)
        assert profile.table == "claims"
        assert profile.row_count == 13  # seed has 13 rows

    def test_discover_claims_field_count(self):
        profile = self.adapter.discover("claims")
        field_names = [f.name for f in profile.fields]
        assert "claim_id" in field_names
        assert "member_id" in field_names
        assert "claim_amount" in field_names
        assert "claim_status" in field_names

    def test_discover_pii_flagged(self):
        profile = self.adapter.discover("members")
        ssn_field = next(f for f in profile.fields if f.name == "ssn")
        assert ssn_field.candidate_pii is True

    def test_discover_cui_flagged(self):
        profile = self.adapter.discover("claims")
        amount_field = next(f for f in profile.fields if f.name == "claim_amount")
        assert amount_field.candidate_cui is True

    def test_discover_null_counts_accurate(self):
        profile = self.adapter.discover("claims")
        # claim_id is PK — should have 0 nulls
        claim_id = next(f for f in profile.fields if f.name == "claim_id")
        assert claim_id.null_count == 0

    def test_discover_members_row_count(self):
        profile = self.adapter.discover("members")
        assert profile.row_count == 6  # seed has 6 members

    def test_nonexistent_table_raises(self):
        with pytest.raises(ValueError, match="does not exist"):
            self.adapter.discover("nonexistent_xyz")


@pg_required
@pytest.mark.integration
class TestPostgresAdapterLiveExtract:
    def setup_method(self):
        self.adapter = PostgresAdapter(dsn=DSN)

    def test_full_extract_all_rows(self):
        rows = list(self.adapter.extract("claims", LoadMode.full))
        assert len(rows) == 13

    def test_extract_yields_dicts_with_all_columns(self):
        rows = list(self.adapter.extract("claims", LoadMode.full))
        assert "claim_id" in rows[0]
        assert "claim_amount" in rows[0]
        assert "claim_status" in rows[0]

    def test_dirty_row_negative_amount_present(self):
        rows = list(self.adapter.extract("claims", LoadMode.full))
        neg = [r for r in rows if r["claim_amount"] is not None and r["claim_amount"] < 0]
        assert len(neg) == 1, "Expected 1 row with negative claim_amount"

    def test_dirty_row_invalid_status_present(self):
        rows = list(self.adapter.extract("claims", LoadMode.full))
        invalid = [r for r in rows if r["claim_status"] == "INVALID_STATUS"]
        assert len(invalid) == 1

    def test_dirty_row_orphan_member_id_present(self):
        rows = list(self.adapter.extract("claims", LoadMode.full))
        orphans = [r for r in rows if r["member_id"] == 999]
        assert len(orphans) == 1

    def test_extract_members_all_rows(self):
        rows = list(self.adapter.extract("members", LoadMode.full))
        assert len(rows) == 6

    def test_incremental_extract_with_watermark(self):
        rows = list(self.adapter.extract(
            "claims", LoadMode.incremental,
            watermark_col="submitted_at",
            watermark_value="2024-09-01",
        ))
        # Only rows submitted after 2024-09-01
        assert all(str(r["submitted_at"]) > "2024-09-01" for r in rows)
        assert len(rows) > 0

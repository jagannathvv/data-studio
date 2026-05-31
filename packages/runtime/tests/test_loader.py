from __future__ import annotations

import pytest

from runtime.loader import DataLoader
from spec.ir import LoadMode


def _mock_adapter(rows: list[dict]):
    from unittest.mock import MagicMock
    adapter = MagicMock()
    adapter.extract.return_value = iter(rows)
    return adapter


class TestDataLoaderDuckDB:
    def test_load_rows_into_bronze(self, tmp_path):
        pytest.importorskip("duckdb")
        import duckdb

        db_path = str(tmp_path / "test.duckdb")
        conn = duckdb.connect(db_path)
        conn.execute("""
            CREATE TABLE raw_claims (
                claim_id INTEGER,
                claim_amount DECIMAL,
                _extracted_at TIMESTAMP,
                _load_mode VARCHAR
            )
        """)
        conn.close()

        rows = [
            {"claim_id": 1, "claim_amount": 100.0},
            {"claim_id": 2, "claim_amount": 200.0},
            {"claim_id": 3, "claim_amount": 300.0},
        ]
        adapter = _mock_adapter(rows)
        loader = DataLoader(batch_size=2)
        stats = loader.load_to_duckdb(
            adapter, table="claims", bronze_table="raw_claims",
            db_path=db_path, mode=LoadMode.full,
            col_names=["claim_id", "claim_amount", "_extracted_at", "_load_mode"],
        )

        assert stats.rows_loaded == 3
        assert len(stats.errors) == 0

        conn = duckdb.connect(db_path)
        count = conn.execute("SELECT COUNT(*) FROM raw_claims").fetchone()[0]
        assert count == 3
        modes = conn.execute("SELECT DISTINCT _load_mode FROM raw_claims").fetchall()
        assert modes[0][0] == "full"
        conn.close()

    def test_load_mode_written_to_metadata(self, tmp_path):
        pytest.importorskip("duckdb")
        import duckdb

        db_path = str(tmp_path / "test2.duckdb")
        conn = duckdb.connect(db_path)
        conn.execute("""
            CREATE TABLE raw_claims (
                claim_id INTEGER,
                _extracted_at TIMESTAMP,
                _load_mode VARCHAR
            )
        """)
        conn.close()

        adapter = _mock_adapter([{"claim_id": 1}])
        loader = DataLoader()
        loader.load_to_duckdb(
            adapter, "claims", "raw_claims", db_path,
            mode=LoadMode.full,
            col_names=["claim_id", "_extracted_at", "_load_mode"],
        )

        conn = duckdb.connect(db_path)
        mode = conn.execute("SELECT _load_mode FROM raw_claims").fetchone()[0]
        assert mode == "full"
        conn.close()

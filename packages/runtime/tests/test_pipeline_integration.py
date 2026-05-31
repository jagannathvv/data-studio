"""
Full Postgres→DuckDB pipeline integration test.
Requires live Docker Postgres. No cloud needed.
"""
from __future__ import annotations

import pytest

from spec.ir import PipelineSpec

DSN = "host=localhost port=5433 user=studio password=studio_dev_only dbname=source"
GOLDEN_SPEC = "G:/projects/data-studio/evals/golden/m0_claims/spec.json"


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
class TestPostgresToDuckDBPipeline:
    def test_full_pipeline_loads_and_transforms(self, tmp_path):
        pytest.importorskip("duckdb")
        from adapter_postgres.adapter import PostgresAdapter
        from compiler_duckdb.compiler import DuckDBCompiler
        from runtime.pipeline import run_pipeline_full

        spec = PipelineSpec.from_json_file(GOLDEN_SPEC)
        adapter = PostgresAdapter(dsn=DSN)
        compiler = DuckDBCompiler()
        db_path = str(tmp_path / "pipeline.duckdb")

        result = run_pipeline_full(
            spec=spec,
            adapter=adapter,
            compiler=compiler,
            deploy_env={"DUCKDB_PATH": db_path},
            db_path=db_path,
            target="duckdb",
        )

        print("\n" + result.summary())

        # Bronze loaded all 13 source rows
        assert result.load_stats is not None
        assert result.load_stats.rows_loaded == 13

        # Transform produced the dim_claims model
        assert "dim_claims" in result.row_counts
        # Valid rows only (excludes INVALID_STATUS row)
        assert result.row_counts["dim_claims"] == 12

    def test_dq_catches_dirty_rows(self, tmp_path):
        pytest.importorskip("duckdb")
        import duckdb
        from adapter_postgres.adapter import PostgresAdapter
        from compiler_duckdb.compiler import DuckDBCompiler
        from runtime.pipeline import run_pipeline_full

        spec = PipelineSpec.from_json_file(GOLDEN_SPEC)
        adapter = PostgresAdapter(dsn=DSN)
        compiler = DuckDBCompiler()
        db_path = str(tmp_path / "pipeline_dq.duckdb")

        result = run_pipeline_full(
            spec=spec,
            adapter=adapter,
            compiler=compiler,
            deploy_env={"DUCKDB_PATH": db_path},
            db_path=db_path,
            target="duckdb",
        )

        dq_by_rule = {r["rule_name"]: r for r in result.dq_results}

        # Negative claim_amount (1 dirty row, severity=warn — pipeline still succeeds)
        assert "claim_amount_positive" in dq_by_rule
        assert dq_by_rule["claim_amount_positive"]["violation_count"] >= 1

        # claim_id must be unique and not null (clean data — 0 violations)
        assert dq_by_rule["claim_id_not_null"]["violation_count"] == 0
        assert dq_by_rule["claim_id_unique"]["violation_count"] == 0

        # Bronze row count > 0
        assert dq_by_rule["claim_row_count"]["violation_count"] == 0

    def test_pipeline_result_is_success_despite_warn_violations(self, tmp_path):
        """warn-severity DQ violations don't fail the pipeline."""
        pytest.importorskip("duckdb")
        from adapter_postgres.adapter import PostgresAdapter
        from compiler_duckdb.compiler import DuckDBCompiler
        from runtime.pipeline import run_pipeline_full

        spec = PipelineSpec.from_json_file(GOLDEN_SPEC)
        adapter = PostgresAdapter(dsn=DSN)
        compiler = DuckDBCompiler()
        db_path = str(tmp_path / "pipeline_warn.duckdb")

        result = run_pipeline_full(
            spec=spec,
            adapter=adapter,
            compiler=compiler,
            deploy_env={"DUCKDB_PATH": db_path},
            db_path=db_path,
        )

        # warn violations present but pipeline succeeds
        assert result.success is True
        assert result.fail_violations == []

    def test_profile_and_classify_on_live_source(self):
        from adapter_postgres.adapter import PostgresAdapter
        from runtime.profiler import profile_and_classify

        adapter = PostgresAdapter(dsn=DSN)
        classified = profile_and_classify(adapter, "claims")

        assert classified.row_count == 13
        field_map = {f.profile.name: f for f in classified.fields}

        assert field_map["claim_amount"].classification == "CUI"
        assert field_map["claim_id"].classification == "INTERNAL"
        # claim_status has few distinct values — REVIEW_REQUIRED or INTERNAL depending on cardinality
        assert field_map["claim_status"].classification in ("REVIEW_REQUIRED", "INTERNAL")

"""
Snowflake end-to-end test: Postgres → Snowflake STUDIO_DEV.DEV.
Skipped unless SNOWFLAKE_ACCOUNT is set in .env and Postgres is live.
Uses STUDIO_DEV_ROLE so it can only touch the dev database.
"""
from __future__ import annotations

import os
import pytest

GOLDEN_SPEC = "G:/projects/data-studio/evals/golden/m0_claims/spec.json"
DSN = "host=localhost port=5433 user=studio password=studio_dev_only dbname=source"


def _pg_available() -> bool:
    try:
        import psycopg2
        conn = psycopg2.connect(DSN, connect_timeout=2)
        conn.close()
        return True
    except Exception:
        return False


def _sf_available() -> bool:
    from runtime.env_loader import load_env
    load_env()
    return bool(os.environ.get("SNOWFLAKE_ACCOUNT", "").strip())


def _sf_conn():
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import serialization
    import snowflake.connector
    from runtime.env_loader import load_env, snowflake_params

    load_env()
    p = snowflake_params()
    with open(p["private_key_path"], "rb") as f:
        private_key = serialization.load_pem_private_key(
            f.read(), password=None, backend=default_backend()
        )
    pkb = private_key.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return snowflake.connector.connect(
        account=p["account"], user=p["user"], private_key=pkb,
        role=p["role"], warehouse=p["warehouse"],
        database=p["database"], schema=p["schema"],
    )


both_required = pytest.mark.skipif(
    not (_pg_available() and _sf_available()),
    reason="Requires live Postgres on port 5433 AND SNOWFLAKE_ACCOUNT in .env",
)


@both_required
@pytest.mark.snowflake
@pytest.mark.integration
class TestPostgresToSnowflakePipeline:
    def test_full_snowflake_pipeline(self):
        from adapter_postgres.adapter import PostgresAdapter
        from compiler_snowflake.compiler import SnowflakeCompiler
        from runtime.env_loader import load_env, snowflake_params
        from runtime.pipeline import run_pipeline_snowflake
        from spec.ir import PipelineSpec

        load_env()
        spec = PipelineSpec.from_json_file(GOLDEN_SPEC)
        adapter = PostgresAdapter(dsn=DSN)
        compiler = SnowflakeCompiler(connection_params=snowflake_params())
        conn = _sf_conn()

        try:
            result = run_pipeline_snowflake(
                spec=spec,
                adapter=adapter,
                compiler=compiler,
                snowflake_conn=conn,
            )
        finally:
            conn.close()

        print("\n" + result.summary())

        assert result.load_stats is not None
        assert result.load_stats.rows_loaded == 13

        assert "dim_claims" in result.row_counts
        # Transform filters INVALID_STATUS — 12 valid rows
        assert result.row_counts["dim_claims"] == 12

    def test_snowflake_dq_catches_negative_amount(self):
        from adapter_postgres.adapter import PostgresAdapter
        from compiler_snowflake.compiler import SnowflakeCompiler
        from runtime.env_loader import load_env, snowflake_params
        from runtime.pipeline import run_pipeline_snowflake
        from spec.ir import PipelineSpec

        load_env()
        spec = PipelineSpec.from_json_file(GOLDEN_SPEC)
        adapter = PostgresAdapter(dsn=DSN)
        compiler = SnowflakeCompiler(connection_params=snowflake_params())
        conn = _sf_conn()

        try:
            result = run_pipeline_snowflake(
                spec=spec, adapter=adapter,
                compiler=compiler, snowflake_conn=conn,
            )
        finally:
            conn.close()

        dq_by_rule = {r["rule_name"]: r for r in result.dq_results}
        assert dq_by_rule["claim_amount_positive"]["violation_count"] >= 1
        assert dq_by_rule["claim_id_not_null"]["violation_count"] == 0
        # warn violations — pipeline still succeeds
        assert result.success is True

"""
Golden-file tests for M0: spec.json -> DuckDB DDL and Snowflake DDL.
Any change to compiler output that touches these files is intentional and reviewed.
"""
from __future__ import annotations

import json
import os
import re

import pytest

GOLDEN = os.path.join(os.path.dirname(__file__), "../golden/m0_claims")


def _load_spec():
    from spec.ir import PipelineSpec
    return PipelineSpec.from_json_file(os.path.join(GOLDEN, "spec.json"))


def _normalize(sql: str) -> str:
    """Strip comments, collapse whitespace for comparison."""
    sql = re.sub(r"--[^\n]*", "", sql)
    sql = re.sub(r"\s+", " ", sql).strip()
    return sql


def _load_golden(filename: str) -> str:
    with open(os.path.join(GOLDEN, filename)) as f:
        return _normalize(f.read())


class TestDuckDBGolden:
    def test_spec_loads_valid(self):
        spec = _load_spec()
        assert spec.name == "claims_pipeline"
        assert spec.source.table == "claims"
        assert spec.bronze.table == "raw_claims"
        assert len(spec.models) == 1
        assert len(spec.dq_rules) == 5

    def test_duckdb_ddl_matches_golden(self):
        from compiler_duckdb.compiler import DuckDBCompiler
        spec = _load_spec()
        c = DuckDBCompiler()
        artifacts = c.compile(spec)
        actual = _normalize("\n".join(artifacts.ddl))
        golden = _load_golden("duckdb_ddl.sql")
        assert actual == golden, (
            f"\n=== ACTUAL ===\n{actual}\n\n=== GOLDEN ===\n{golden}\n"
            "Update evals/golden/m0_claims/duckdb_ddl.sql if this change is intentional."
        )

    def test_duckdb_dq_contains_all_rules(self):
        from compiler_duckdb.compiler import DuckDBCompiler
        spec = _load_spec()
        c = DuckDBCompiler()
        artifacts = c.compile(spec)
        combined = "\n".join(artifacts.dq_checks)
        for rule in spec.dq_rules:
            assert rule.name in combined, f"DQ rule '{rule.name}' missing from compiled checks"

    def test_duckdb_masking_warning_present(self):
        from compiler_duckdb.compiler import DuckDBCompiler
        spec = _load_spec()
        c = DuckDBCompiler()
        artifacts = c.compile(spec)
        assert any("masking" in w.lower() for w in artifacts.warnings)

    def test_duckdb_end_to_end(self, tmp_path):
        pytest.importorskip("duckdb")
        from compiler_duckdb.compiler import DuckDBCompiler
        spec = _load_spec()
        c = DuckDBCompiler()
        artifacts = c.compile(spec)
        db_path = str(tmp_path / "m0.duckdb")
        c.deploy(artifacts, {"DUCKDB_PATH": db_path})
        results = c.run()
        assert "transforms" in results
        assert "dq" in results
        assert c.status()["state"] == "deployed"


class TestSnowflakeGolden:
    def test_snowflake_ddl_matches_golden(self):
        from compiler_snowflake.compiler import SnowflakeCompiler
        spec = _load_spec()
        c = SnowflakeCompiler(connection_params={
            "account": "test", "user": "test",
            "role": "DEV_ROLE", "warehouse": "DEV_WH",
            "database": "DEV_DB", "schema": "DEV_SCHEMA",
            "private_key_path": "",
        })
        artifacts = c.compile(spec)
        actual = _normalize("\n".join(artifacts.ddl))
        golden = _load_golden("snowflake_ddl.sql")
        assert actual == golden, (
            f"\n=== ACTUAL ===\n{actual}\n\n=== GOLDEN ===\n{golden}\n"
            "Update evals/golden/m0_claims/snowflake_ddl.sql if this change is intentional."
        )

    def test_snowflake_dq_contains_all_rules(self):
        from compiler_snowflake.compiler import SnowflakeCompiler
        spec = _load_spec()
        c = SnowflakeCompiler(connection_params={
            "account": "test", "user": "test",
            "role": "DEV_ROLE", "warehouse": "DEV_WH",
            "database": "DEV_DB", "schema": "DEV_SCHEMA",
            "private_key_path": "",
        })
        artifacts = c.compile(spec)
        combined = "\n".join(artifacts.dq_checks)
        for rule in spec.dq_rules:
            assert rule.name in combined, f"DQ rule '{rule.name}' missing from Snowflake checks"

    def test_snowflake_no_warnings(self):
        from compiler_snowflake.compiler import SnowflakeCompiler
        spec = _load_spec()
        c = SnowflakeCompiler(connection_params={
            "account": "test", "user": "test",
            "role": "DEV_ROLE", "warehouse": "DEV_WH",
            "database": "DEV_DB", "schema": "DEV_SCHEMA",
            "private_key_path": "",
        })
        artifacts = c.compile(spec)
        assert artifacts.warnings == []

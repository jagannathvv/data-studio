from __future__ import annotations

import pytest

from compiler_duckdb.compiler import DuckDBCompiler
from spec.ir import (
    BronzeDef,
    Classification,
    DQCheck,
    DQRule,
    FieldDef,
    LoadMode,
    ModelDef,
    PipelineSpec,
    Severity,
    SourceDef,
)


def _claims_spec() -> PipelineSpec:
    return PipelineSpec(
        name="claims_pipeline",
        source=SourceDef(
            adapter="postgres",
            connection_ref="POSTGRES_DSN",
            table="claims",
            primary_key=["claim_id"],
        ),
        bronze=BronzeDef(table="raw_claims"),
        models=[
            ModelDef(
                name="dim_claims",
                sql=(
                    "SELECT claim_id, member_id, claim_amount, claim_status "
                    "FROM raw_claims WHERE claim_status != 'INVALID_STATUS'"
                ),
                fields=[
                    FieldDef(name="claim_id", data_type="integer", nullable=False,
                             classification=Classification.internal),
                    FieldDef(name="member_id", data_type="integer", nullable=True,
                             classification=Classification.internal),
                    FieldDef(name="claim_amount", data_type="numeric", nullable=True,
                             classification=Classification.cui),
                    FieldDef(name="claim_status", data_type="varchar", nullable=False,
                             classification=Classification.internal),
                ],
            )
        ],
        dq_rules=[
            DQRule(name="claim_id_not_null", model="dim_claims", field="claim_id",
                   check=DQCheck.not_null, severity=Severity.fail),
            DQRule(name="claim_id_unique", model="dim_claims", field="claim_id",
                   check=DQCheck.unique, severity=Severity.fail),
            DQRule(name="claim_row_count", model="raw_claims",
                   check=DQCheck.row_count_gt, params={"value": 0}, severity=Severity.fail),
            DQRule(name="claim_amount_positive", model="dim_claims", field="claim_amount",
                   check=DQCheck.min_value, params={"value": 0}, severity=Severity.warn),
            DQRule(name="claim_status_values", model="dim_claims", field="claim_status",
                   check=DQCheck.accepted_values,
                   params={"values": ["SUBMITTED", "APPROVED", "DENIED", "PENDING"]},
                   severity=Severity.quarantine),
        ],
    )


class TestDuckDBCompilerCapabilities:
    def test_is_batch_only(self):
        c = DuckDBCompiler()
        caps = c.capabilities()
        assert caps.streaming_ingest is False
        assert caps.cdc is False

    def test_incremental_supported(self):
        c = DuckDBCompiler()
        assert c.capabilities().incremental_transform is True


class TestDuckDBCompilerCompile:
    def test_compile_returns_artifacts(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        assert artifacts.target == "duckdb"
        assert len(artifacts.ddl) > 0
        assert len(artifacts.transforms) > 0
        assert len(artifacts.dq_checks) > 0

    def test_bronze_table_in_ddl(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.ddl)
        assert "raw_claims" in combined
        assert "_extracted_at" in combined

    def test_quarantine_table_in_ddl(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.ddl)
        assert "raw_claims_quarantine" in combined
        assert "reason_code" in combined

    def test_model_table_in_ddl(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.ddl)
        assert "dim_claims" in combined

    def test_dq_not_null_check_compiled(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.dq_checks)
        assert "claim_id_not_null" in combined
        assert "IS NULL" in combined

    def test_dq_unique_check_compiled(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.dq_checks)
        assert "claim_id_unique" in combined
        assert "DISTINCT" in combined

    def test_dq_row_count_compiled(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.dq_checks)
        assert "claim_row_count" in combined
        assert "> 0" in combined

    def test_dq_min_value_compiled(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.dq_checks)
        assert "claim_amount_positive" in combined
        assert "< 0" in combined

    def test_dq_accepted_values_compiled(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.dq_checks)
        assert "claim_status_values" in combined
        assert "NOT IN" in combined
        assert "'APPROVED'" in combined

    def test_column_masking_warning_emitted(self):
        c = DuckDBCompiler()
        artifacts = c.compile(_claims_spec())
        assert any("masking" in w.lower() for w in artifacts.warnings)


class TestDuckDBCompilerDeployRun:
    def test_deploy_and_run_in_memory(self, tmp_path):
        pytest.importorskip("duckdb")
        c = DuckDBCompiler()
        spec = _claims_spec()
        artifacts = c.compile(spec)
        db_path = str(tmp_path / "test.duckdb")
        c.deploy(artifacts, {"DUCKDB_PATH": db_path})
        results = c.run()
        assert "transforms" in results
        assert "dq" in results

    def test_status_after_deploy(self, tmp_path):
        pytest.importorskip("duckdb")
        c = DuckDBCompiler()
        spec = _claims_spec()
        artifacts = c.compile(spec)
        db_path = str(tmp_path / "test.duckdb")
        c.deploy(artifacts, {"DUCKDB_PATH": db_path})
        status = c.status()
        assert status["state"] == "deployed"

    def test_run_before_deploy_raises(self):
        c = DuckDBCompiler()
        with pytest.raises(RuntimeError, match="deploy"):
            c.run()

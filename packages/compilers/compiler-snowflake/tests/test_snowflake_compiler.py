"""
Snowflake compiler tests — compile-only (no live Snowflake connection required).
deploy() and run() require credentials and are integration tests; skip here.
"""
from __future__ import annotations

import pytest

from compiler_snowflake.compiler import SnowflakeCompiler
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


def _compiler() -> SnowflakeCompiler:
    return SnowflakeCompiler(connection_params={
        "account": "test_account",
        "user": "test_user",
        "role": "DEV_ROLE",
        "warehouse": "DEV_WH",
        "database": "DEV_DB",
        "schema": "DEV_SCHEMA",
        "private_key_path": "",
    })


class TestSnowflakeCompilerCapabilities:
    def test_all_capabilities_supported(self):
        c = _compiler()
        caps = c.capabilities()
        assert caps.streaming_ingest is True
        assert caps.column_masking is True
        assert caps.lineage is True
        assert caps.cdc is True


class TestSnowflakeCompilerCompile:
    def test_compile_returns_artifacts(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        assert artifacts.target == "snowflake"
        assert len(artifacts.ddl) > 0
        assert len(artifacts.transforms) > 0
        assert len(artifacts.dq_checks) > 0

    def test_bronze_table_qualified_name(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.ddl)
        assert "DEV_DB.DEV_SCHEMA.RAW_CLAIMS" in combined

    def test_quarantine_table_in_ddl(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.ddl)
        assert "RAW_CLAIMS_QUARANTINE" in combined
        assert "VARIANT" in combined

    def test_masking_policy_for_cui_field(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.ddl)
        assert "MASKING POLICY" in combined
        assert "CLAIM_AMOUNT" in combined

    def test_model_ddl_uppercase(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.ddl)
        assert "DIM_CLAIMS" in combined

    def test_transform_uses_insert_overwrite(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.transforms)
        assert "INSERT OVERWRITE INTO" in combined
        assert "DEV_DB.DEV_SCHEMA.DIM_CLAIMS" in combined

    def test_dq_not_null_snowflake_syntax(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.dq_checks)
        assert "claim_id_not_null" in combined
        assert "IS NULL" in combined

    def test_dq_row_count_uses_iff(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.dq_checks)
        assert "IFF(" in combined

    def test_dq_min_value_snowflake(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.dq_checks)
        assert "claim_amount_positive" in combined

    def test_dq_accepted_values_snowflake(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        combined = "\n".join(artifacts.dq_checks)
        assert "NOT IN" in combined
        assert "'APPROVED'" in combined

    def test_capability_map_in_metadata(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        assert "capability_map" in artifacts.metadata

    def test_no_warnings_emitted(self):
        c = _compiler()
        artifacts = c.compile(_claims_spec())
        assert artifacts.warnings == []

    def test_run_before_deploy_raises(self):
        c = _compiler()
        with pytest.raises(RuntimeError, match="deploy"):
            c.run()

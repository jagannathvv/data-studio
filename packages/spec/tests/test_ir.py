import pytest
from pydantic import ValidationError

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
from spec.validate import validate_spec


def _minimal_spec(**overrides) -> PipelineSpec:
    defaults = dict(
        name="test_pipeline",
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
                sql="SELECT claim_id, patient_id, claim_amount FROM raw_claims",
                fields=[
                    FieldDef(name="claim_id", data_type="integer", nullable=False,
                             classification=Classification.internal),
                    FieldDef(name="patient_id", data_type="varchar", classification=Classification.pii),
                    FieldDef(name="claim_amount", data_type="numeric", classification=Classification.cui),
                ],
            )
        ],
        dq_rules=[
            DQRule(name="claim_id_not_null", model="dim_claims", field="claim_id",
                   check=DQCheck.not_null, severity=Severity.fail),
            DQRule(name="claim_row_count", model="raw_claims",
                   check=DQCheck.row_count_gt, params={"value": 0}, severity=Severity.fail),
        ],
    )
    defaults.update(overrides)
    return PipelineSpec(**defaults)


class TestPipelineSpec:
    def test_minimal_spec_valid(self):
        spec = _minimal_spec()
        assert spec.name == "test_pipeline"
        assert spec.source.adapter == "postgres"

    def test_empty_name_rejected(self):
        with pytest.raises(ValidationError, match="pipeline name"):
            _minimal_spec(name="  ")

    def test_incremental_without_watermark_rejected(self):
        with pytest.raises(ValidationError, match="watermark_column"):
            SourceDef(
                adapter="postgres",
                connection_ref="POSTGRES_DSN",
                table="claims",
                load_mode=LoadMode.incremental,
            )

    def test_incremental_with_watermark_valid(self):
        src = SourceDef(
            adapter="postgres",
            connection_ref="POSTGRES_DSN",
            table="claims",
            load_mode=LoadMode.incremental,
            watermark_column="updated_at",
        )
        assert src.watermark_column == "updated_at"

    def test_schema_evolution_invalid(self):
        with pytest.raises(ValidationError):
            BronzeDef(table="raw", schema_evolution="drop_all")

    def test_dq_field_check_without_field_rejected(self):
        with pytest.raises(ValidationError, match="requires a field name"):
            DQRule(name="bad", model="raw_claims", check=DQCheck.not_null, severity=Severity.fail)

    def test_serialization_roundtrip(self, tmp_path):
        spec = _minimal_spec()
        path = str(tmp_path / "spec.json")
        spec.to_json_file(path)
        loaded = PipelineSpec.from_json_file(path)
        assert loaded.name == spec.name
        assert loaded.source.table == spec.source.table


class TestValidateSpec:
    def test_valid_spec_passes(self):
        spec = _minimal_spec()
        result = validate_spec(spec)
        assert result.valid, result.errors

    def test_missing_pk_rule_is_error(self):
        spec = _minimal_spec(dq_rules=[
            DQRule(name="row_count", model="raw_claims",
                   check=DQCheck.row_count_gt, params={"value": 0}, severity=Severity.fail),
        ])
        result = validate_spec(spec)
        assert not result.valid
        assert any("claim_id" in e for e in result.errors)

    def test_pk_rule_wrong_severity_is_error(self):
        spec = _minimal_spec(dq_rules=[
            DQRule(name="claim_id_not_null", model="dim_claims", field="claim_id",
                   check=DQCheck.not_null, severity=Severity.warn),
            DQRule(name="row_count", model="raw_claims",
                   check=DQCheck.row_count_gt, params={"value": 0}, severity=Severity.fail),
        ])
        result = validate_spec(spec)
        assert not result.valid
        assert any("severity" in e for e in result.errors)

    def test_review_required_classification_is_warning(self):
        spec = _minimal_spec()
        spec.models[0].fields[0].classification = Classification.review_required
        result = validate_spec(spec)
        assert result.valid
        assert any("REVIEW_REQUIRED" in w for w in result.warnings)

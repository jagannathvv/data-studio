from __future__ import annotations

from unittest.mock import MagicMock

from adapters.base import FieldProfile, SourceProfile
from runtime.profiler import ClassifiedProfile, profile_and_classify, _classify_field


def _make_field(name: str, nullable: bool = True, distinct: int = 100) -> FieldProfile:
    return FieldProfile(
        name=name, data_type="varchar", nullable=nullable,
        row_count=100, null_count=0, distinct_count=distinct,
        sample_values=[], candidate_pii=False, candidate_cui=False,
    )


def _mock_adapter(fields: list[FieldProfile], row_count: int = 100):
    adapter = MagicMock()
    profile = SourceProfile(
        adapter="postgres", schema_name="public",
        table="claims", row_count=row_count, fields=fields,
    )
    adapter.discover.return_value = profile
    return adapter


class TestClassifyField:
    def test_ssn_is_pii(self):
        f = _make_field("ssn")
        result = _classify_field(f)
        assert result.classification == "PII"
        assert result.confidence == "high"

    def test_first_name_is_pii(self):
        assert _classify_field(_make_field("first_name")).classification == "PII"

    def test_diagnosis_is_phi(self):
        assert _classify_field(_make_field("diagnosis_code")).classification == "PHI"

    def test_claim_amount_is_cui(self):
        assert _classify_field(_make_field("claim_amount")).classification == "CUI"

    def test_npi_is_cui(self):
        assert _classify_field(_make_field("npi")).classification == "CUI"

    def test_claim_id_is_internal(self):
        assert _classify_field(_make_field("claim_id")).classification == "INTERNAL"

    def test_low_cardinality_nullable_is_review_required(self):
        f = _make_field("some_code", nullable=True, distinct=5)
        result = _classify_field(f)
        assert result.classification == "REVIEW_REQUIRED"

    def test_candidate_pii_flag_from_adapter(self):
        f = _make_field("weird_column_name")
        f.candidate_pii = True
        result = _classify_field(f)
        assert result.classification == "PII"
        assert result.confidence == "medium"


class TestProfileAndClassify:
    def test_returns_classified_profile(self):
        fields = [_make_field("claim_id"), _make_field("ssn"), _make_field("claim_amount")]
        adapter = _mock_adapter(fields)
        result = profile_and_classify(adapter, "claims")
        assert isinstance(result, ClassifiedProfile)
        assert len(result.fields) == 3

    def test_ssn_classified_pii(self):
        fields = [_make_field("ssn")]
        adapter = _mock_adapter(fields)
        result = profile_and_classify(adapter, "claims")
        assert result.fields[0].classification == "PII"

    def test_discover_called_with_table(self):
        adapter = _mock_adapter([_make_field("id")])
        profile_and_classify(adapter, "claims", schema="myschema")
        adapter.discover.assert_called_once_with("claims", "myschema")

"""
profile_and_classify: wraps adapter.discover() and applies heuristic PII/CUI
classification to produce a classified SourceProfile ready for spec authoring.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from adapters.base import FieldProfile, SourceProfile

# Heuristic patterns — same logic as the adapter's candidate flags but authoritative here
_PII = re.compile(
    r"(ssn|social_security|dob|date_of_birth|birth_date|"
    r"first_name|last_name|full_name|email|phone|address|zip|patient)",
    re.I,
)
_PHI = re.compile(
    r"(diagnosis|icd|ndc|condition|symptom|allerg|medication|prescription)",
    re.I,
)
_CUI = re.compile(
    r"(npi|procedure|cpt|claim_amount|paid_amount|payment|salary|tax_id|ein)",
    re.I,
)


@dataclass
class ClassifiedField:
    profile: FieldProfile
    classification: str  # PII | PHI | CUI | INTERNAL | REVIEW_REQUIRED
    confidence: str      # high | medium | low
    rationale: str


@dataclass
class ClassifiedProfile:
    source: SourceProfile
    fields: list[ClassifiedField] = field(default_factory=list)

    @property
    def table(self) -> str:
        return self.source.table

    @property
    def row_count(self) -> int:
        return self.source.row_count


def profile_and_classify(adapter, table: str, schema: str = "public") -> ClassifiedProfile:
    profile = adapter.discover(table, schema)
    classified = [_classify_field(f) for f in profile.fields]
    return ClassifiedProfile(source=profile, fields=classified)


def _classify_field(f: FieldProfile) -> ClassifiedField:
    name = f.name.lower()

    if _PII.search(name):
        return ClassifiedField(f, "PII", "high", f"Field name '{f.name}' matches PII pattern")
    if _PHI.search(name):
        return ClassifiedField(f, "PHI", "high", f"Field name '{f.name}' matches PHI pattern")
    if _CUI.search(name):
        return ClassifiedField(f, "CUI", "high", f"Field name '{f.name}' matches CUI pattern")

    # Candidate flags from the adapter's own profiling
    if f.candidate_pii:
        return ClassifiedField(f, "PII", "medium",
                               f"Adapter flagged '{f.name}' as candidate PII")
    if f.candidate_cui:
        return ClassifiedField(f, "CUI", "medium",
                               f"Adapter flagged '{f.name}' as candidate CUI")

    # ID/key columns — low-risk internal
    if re.search(r"_id$|^id$", name):
        return ClassifiedField(f, "INTERNAL", "high", "Surrogate key — internal only")

    # Everything else: flag for human review if nullable and has < 20 distinct values
    if f.distinct_count > 0 and f.distinct_count < 20 and f.nullable:
        return ClassifiedField(f, "REVIEW_REQUIRED", "low",
                               f"Low-cardinality nullable field ({f.distinct_count} distinct values) — check manually")

    return ClassifiedField(f, "INTERNAL", "medium", "No sensitive pattern detected")

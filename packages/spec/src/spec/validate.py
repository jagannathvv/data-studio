from __future__ import annotations

from dataclasses import dataclass, field

from .ir import Classification, DQCheck, PipelineSpec, Severity


@dataclass
class ValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_spec(spec: PipelineSpec) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []

    _check_classifications(spec, errors, warnings)
    _check_dq_coverage(spec, warnings)
    _check_pk_rules(spec, errors)

    return ValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings)


def _check_classifications(spec: PipelineSpec, errors: list, warnings: list) -> None:
    for model in spec.models:
        for f in model.fields:
            if f.classification == Classification.review_required:
                warnings.append(
                    f"model '{model.name}' field '{f.name}' has REVIEW_REQUIRED classification"
                )


def _check_pk_rules(spec: PipelineSpec, errors: list) -> None:
    if not spec.source.primary_key:
        return
    pk_fields = set(spec.source.primary_key)
    covered = set()
    for rule in spec.dq_rules:
        if rule.check == DQCheck.not_null and rule.field in pk_fields:
            if rule.severity != Severity.fail:
                errors.append(
                    f"DQ rule '{rule.name}' checks PK field '{rule.field}' "
                    f"but severity is '{rule.severity}' — must be 'fail'"
                )
            covered.add(rule.field)
    missing = pk_fields - covered
    if missing:
        errors.append(
            f"Primary key fields {missing} have no not_null DQ rule with severity=fail"
        )


def _check_dq_coverage(spec: PipelineSpec, warnings: list) -> None:
    model_names = {m.name for m in spec.models}
    model_names.add(spec.bronze.table)
    covered = {r.model for r in spec.dq_rules}
    uncovered = model_names - covered
    for m in uncovered:
        warnings.append(f"model/table '{m}' has no DQ rules")

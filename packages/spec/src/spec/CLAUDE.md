# packages/spec — IR invariants

## The contract
PipelineSpec is the ONLY stable contract between adapters and compilers.
Every field must have a classification tag. Untagged fields are caught by validate_spec().

## Invariants
- The IR is target-neutral. No target-specific fields here.
- PK fields must have DQRule(check=not_null, severity=fail). validate_spec() enforces this.
- schema_evolution must be: additive | strict | none.
- incremental LoadMode requires watermark_column. Enforced by model validator.
- REVIEW_REQUIRED classification is allowed in-flight but must be resolved before deploy.

## How to extend
- Add new fields to existing models only if they are target-neutral.
- Adding a new DQCheck enum value requires a corresponding implementation in BOTH compilers.
- Never remove or rename existing enum values — use deprecation notes instead.

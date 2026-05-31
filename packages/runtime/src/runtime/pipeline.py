"""
Full pipeline orchestrator: discover → load → compile → transform → DQ → assert.
This is the deterministic engine. Agents draft the spec; this runs it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from spec.ir import LoadMode, PipelineSpec
from spec.validate import validate_spec

from .loader import DataLoader, LoadStats


@dataclass
class PipelineResult:
    spec_name: str
    target: str
    load_stats: LoadStats | None = None
    dq_results: list[dict[str, Any]] = field(default_factory=list)
    row_counts: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    fail_violations: list[dict] = field(default_factory=list)
    success: bool = True
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None

    def summary(self) -> str:
        status = "SUCCESS" if self.success else "FAILED"
        lines = [f"Pipeline {self.spec_name} → {self.target}: {status}"]
        if self.load_stats:
            lines.append(f"  Loaded {self.load_stats.rows_loaded} rows into bronze")
        for model, count in self.row_counts.items():
            lines.append(f"  {model}: {count} rows")
        for dq in self.dq_results:
            flag = "FAIL" if dq["violation_count"] > 0 else "PASS"
            lines.append(
                f"  [{dq['severity'].upper():<12}] {dq['rule_name']:<35} {flag} "
                f"(violations: {dq['violation_count']})"
            )
        if self.fail_violations:
            for v in self.fail_violations:
                lines.append(f"  !! FAIL: {v['rule_name']} — {v['violation_count']} violations")
        return "\n".join(lines)


def run_pipeline_full(
    spec: PipelineSpec,
    adapter,
    compiler,
    deploy_env: dict[str, str],
    db_path: str = ":memory:",
    target: str = "duckdb",
) -> PipelineResult:
    result = PipelineResult(spec_name=spec.name, target=target)

    # Validate spec before doing anything
    validation = validate_spec(spec)
    if not validation.valid:
        result.success = False
        result.fail_violations = [{"rule_name": "spec_validation", "violation_count": 1,
                                   "detail": e} for e in validation.errors]
        result.finished_at = datetime.now(timezone.utc)
        return result

    result.warnings.extend(validation.warnings)

    # Compile
    artifacts = compiler.compile(spec)
    result.warnings.extend(artifacts.warnings)

    # Deploy (creates tables)
    compiler.deploy(artifacts, deploy_env)

    # Load data into bronze
    loader = DataLoader()
    if target == "duckdb":
        load_stats = loader.load_to_duckdb(
            adapter=adapter,
            table=spec.source.table,
            bronze_table=spec.bronze.table,
            db_path=db_path,
            mode=LoadMode(spec.source.load_mode),
        )
    else:
        raise NotImplementedError(f"run_pipeline_full does not yet support target={target} directly; use run_pipeline_snowflake")

    result.load_stats = load_stats

    # Run transforms + DQ
    run_output = compiler.run()
    result.dq_results = run_output.get("dq", [])
    result.row_counts = {m: v["row_count"] for m, v in run_output.get("transforms", {}).items()}

    for dq in result.dq_results:
        if dq["violation_count"] > 0 and dq["severity"] == "fail":
            result.fail_violations.append(dq)
            result.success = False

    result.finished_at = datetime.now(timezone.utc)
    return result


def run_pipeline_snowflake(
    spec: PipelineSpec,
    adapter,
    compiler,
    snowflake_conn,
) -> PipelineResult:
    result = PipelineResult(spec_name=spec.name, target="snowflake")

    validation = validate_spec(spec)
    if not validation.valid:
        result.success = False
        result.fail_violations = [{"rule_name": "spec_validation", "violation_count": 1,
                                   "detail": e} for e in validation.errors]
        result.finished_at = datetime.now(timezone.utc)
        return result

    result.warnings.extend(validation.warnings)

    artifacts = compiler.compile(spec)
    result.warnings.extend(artifacts.warnings)

    # deploy() opens its own connection internally
    compiler.deploy(artifacts, {})

    db = compiler._params.get("database", "STUDIO_DEV")
    schema = compiler._params.get("schema", "DEV")

    loader = DataLoader()
    load_stats = loader.load_to_snowflake(
        adapter=adapter,
        table=spec.source.table,
        bronze_table=spec.bronze.table,
        snowflake_conn=snowflake_conn,
        db=db,
        schema=schema,
        mode=LoadMode(spec.source.load_mode),
    )
    result.load_stats = load_stats

    run_output = compiler.run()
    result.dq_results = run_output.get("dq", [])
    result.row_counts = {m: v["row_count"] for m, v in run_output.get("transforms", {}).items()}

    for dq in result.dq_results:
        if dq["violation_count"] > 0 and dq["severity"] == "fail":
            result.fail_violations.append(dq)
            result.success = False

    result.finished_at = datetime.now(timezone.utc)
    return result

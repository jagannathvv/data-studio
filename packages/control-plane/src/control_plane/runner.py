"""
M0 pipeline runner: compile -> deploy -> run -> assert.

Usage:
  python -m control_plane.runner --spec path/to/spec.json --target duckdb [--db-path ./dev.duckdb]
  python -m control_plane.runner --spec path/to/spec.json --target snowflake
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RunResult:
    target: str
    spec_name: str
    compiled_warnings: list[str] = field(default_factory=list)
    dq_results: list[dict[str, Any]] = field(default_factory=list)
    row_counts: dict[str, int] = field(default_factory=dict)
    fail_violations: list[dict] = field(default_factory=list)
    success: bool = True


def run_pipeline(
    spec_path: str,
    target: str = "duckdb",
    db_path: str = ":memory:",
    dry_run: bool = False,
) -> RunResult:
    from spec.ir import PipelineSpec

    spec = PipelineSpec.from_json_file(spec_path)

    compiler = _get_compiler(target, db_path)
    artifacts = compiler.compile(spec)

    result = RunResult(
        target=target,
        spec_name=spec.name,
        compiled_warnings=artifacts.warnings,
    )

    if dry_run:
        _print_artifacts(artifacts)
        return result

    compiler.deploy(artifacts, _deploy_env(target, db_path))
    run_output = compiler.run()

    result.dq_results = run_output.get("dq", [])
    result.row_counts = {
        m: v["row_count"] for m, v in run_output.get("transforms", {}).items()
    }

    for dq in result.dq_results:
        if dq["violation_count"] > 0 and dq["severity"] == "fail":
            result.fail_violations.append(dq)
            result.success = False

    _print_result(result)
    return result


def _get_compiler(target: str, db_path: str):
    if target == "duckdb":
        import sys, os
        _add_path(os.path.join(os.path.dirname(__file__), "../../../../compilers/compiler-duckdb/src"))
        _add_path(os.path.join(os.path.dirname(__file__), "../../../../compilers/src"))
        from compiler_duckdb.compiler import DuckDBCompiler
        return DuckDBCompiler()
    elif target == "snowflake":
        _add_path(os.path.join(os.path.dirname(__file__), "../../../../compilers/compiler-snowflake/src"))
        _add_path(os.path.join(os.path.dirname(__file__), "../../../../compilers/src"))
        from compiler_snowflake.compiler import SnowflakeCompiler
        return SnowflakeCompiler()
    else:
        raise ValueError(f"Unknown target: {target}. Supported: duckdb, snowflake")


def _add_path(p: str) -> None:
    import os
    p = os.path.abspath(p)
    if p not in sys.path:
        sys.path.insert(0, p)


def _deploy_env(target: str, db_path: str) -> dict[str, str]:
    if target == "duckdb":
        return {"DUCKDB_PATH": db_path}
    return {}


def _print_artifacts(artifacts) -> None:
    print(f"\n=== Compiled artifacts for {artifacts.target} ===")
    print("\n--- DDL ---")
    for stmt in artifacts.ddl:
        print(stmt)
    print("\n--- Transforms ---")
    for stmt in artifacts.transforms:
        print(stmt)
    print("\n--- DQ Checks ---")
    for stmt in artifacts.dq_checks:
        print(stmt)
    if artifacts.warnings:
        print("\n--- Warnings ---")
        for w in artifacts.warnings:
            print(f"  WARNING: {w}")


def _print_result(result: RunResult) -> None:
    status = "SUCCESS" if result.success else "FAILED"
    print(f"\n=== Pipeline run: {result.spec_name} -> {result.target} [{status}] ===")
    if result.compiled_warnings:
        for w in result.compiled_warnings:
            print(f"  WARNING: {w}")
    print("\nRow counts:")
    for model, count in result.row_counts.items():
        print(f"  {model}: {count} rows")
    print("\nDQ results:")
    for dq in result.dq_results:
        flag = "FAIL" if dq["violation_count"] > 0 else "PASS"
        print(f"  [{dq['severity'].upper():<12}] {dq['rule_name']:<35} {flag} "
              f"(violations: {dq['violation_count']})")
    if result.fail_violations:
        print("\nFailed DQ rules (severity=fail):")
        for v in result.fail_violations:
            print(f"  !! {v['rule_name']}: {v['violation_count']} violations")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a Data Studio pipeline")
    parser.add_argument("--spec", required=True, help="Path to spec JSON file")
    parser.add_argument("--target", default="duckdb", choices=["duckdb", "snowflake"])
    parser.add_argument("--db-path", default=":memory:", help="DuckDB database path")
    parser.add_argument("--dry-run", action="store_true", help="Compile only, do not deploy")
    args = parser.parse_args()

    result = run_pipeline(args.spec, args.target, args.db_path, args.dry_run)
    sys.exit(0 if result.success else 1)


if __name__ == "__main__":
    main()

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from compilers.base import BaseCompiler, CompiledArtifacts, TargetCapabilities
from spec.ir import DQCheck, FieldDef, LoadMode, ModelDef, PipelineSpec, Severity


# IR type -> DuckDB type
_TYPE_MAP: dict[str, str] = {
    "integer": "INTEGER",
    "bigint": "BIGINT",
    "smallint": "SMALLINT",
    "numeric": "DECIMAL",
    "float": "DOUBLE",
    "varchar": "VARCHAR",
    "char": "VARCHAR",
    "text": "VARCHAR",
    "boolean": "BOOLEAN",
    "date": "DATE",
    "timestamp": "TIMESTAMP",
    "timestamptz": "TIMESTAMPTZ",
    "jsonb": "JSON",
    "json": "JSON",
}


def _map_type(ir_type: str) -> str:
    return _TYPE_MAP.get(ir_type.lower(), ir_type.upper())


class DuckDBCompiler(BaseCompiler):
    """
    Inner-loop compiler. Produces DuckDB DDL + SQL from a PipelineSpec.
    State is kept in a local .duckdb file specified at deploy time.
    """

    def __init__(self) -> None:
        self._db_path: str | None = None
        self._last_spec: PipelineSpec | None = None
        self._last_artifacts: CompiledArtifacts | None = None

    def capabilities(self) -> TargetCapabilities:
        return TargetCapabilities(
            streaming_ingest=False,     # DuckDB is batch only
            incremental_transform=True,  # via incremental SQL / WHERE clauses
            declarative_dq=False,        # DQ runs as assertions, not native constraints
            column_masking=False,        # no native masking policies; warn
            lineage=False,               # lineage parsed from SQL externally
            cdc=False,
        )

    def compile(self, spec: PipelineSpec) -> CompiledArtifacts:
        warnings: list[str] = []
        caps = self.capabilities()

        if not caps.column_masking:
            warnings.append(
                "DuckDB: column_masking is not supported natively. "
                "Classification tags are metadata-only; apply masking in the query layer."
            )
        if not caps.streaming_ingest and spec.source.load_mode == LoadMode.cdc:
            warnings.append(
                "DuckDB: CDC/streaming ingest is not supported. "
                "Pipeline will run in full-extract mode."
            )

        ddl = self._compile_ddl(spec)
        transforms = self._compile_transforms(spec)
        dq_checks = self._compile_dq(spec)

        artifacts = CompiledArtifacts(
            target="duckdb",
            ddl=ddl,
            transforms=transforms,
            dq_checks=dq_checks,
            metadata={
                "spec_name": spec.name,
                "spec_version": spec.version,
                "source_table": spec.source.table,
                "bronze_table": spec.bronze.table,
                "models": [m.name for m in spec.models],
            },
            warnings=warnings,
        )
        self._last_spec = spec
        self._last_artifacts = artifacts
        return artifacts

    def _compile_ddl(self, spec: PipelineSpec) -> list[str]:
        stmts: list[str] = []

        # Bronze table: mirrors source schema with metadata columns
        cols = self._source_columns_ddl(spec)
        bronze_cols = cols + [
            "    _extracted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP",
            "    _load_mode VARCHAR NOT NULL",
        ]
        stmts.append(
            f"CREATE OR REPLACE TABLE {spec.bronze.table} (\n"
            + ",\n".join(bronze_cols)
            + "\n);"
        )

        # Quarantine table
        stmts.append(
            f"CREATE OR REPLACE TABLE {spec.bronze.table}_quarantine (\n"
            "    qid INTEGER NOT NULL,\n"
            "    source_row JSON NOT NULL,\n"
            "    reason_code VARCHAR NOT NULL,\n"
            "    detected_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP\n"
            ");"
        )

        # Model tables (shell; populated by transform SQL)
        for model in spec.models:
            if model.fields:
                field_defs = [
                    f"    {f.name} {_map_type(f.data_type)}"
                    + ("" if f.nullable else " NOT NULL")
                    for f in model.fields
                ]
                stmts.append(
                    f"CREATE OR REPLACE TABLE {model.name} (\n"
                    + ",\n".join(field_defs)
                    + "\n);"
                )
            else:
                stmts.append(
                    f"CREATE OR REPLACE TABLE {model.name} AS\n"
                    f"SELECT * FROM ({model.sql}) __model LIMIT 0;"
                )

        return stmts

    def _source_columns_ddl(self, spec: PipelineSpec) -> list[str]:
        # Derive column list from the first model's fields or fall back to a generic row
        if spec.models and spec.models[0].fields:
            return [
                f"    {f.name} {_map_type(f.data_type)}"
                + ("" if f.nullable else " NOT NULL")
                for f in spec.models[0].fields
                if not f.name.startswith("_")
            ]
        return ["    _raw JSON NOT NULL"]

    def _compile_transforms(self, spec: PipelineSpec) -> list[str]:
        stmts: list[str] = []
        for model in spec.models:
            stmts.append(
                f"-- Transform: {model.name}\n"
                f"INSERT INTO {model.name}\n"
                f"{model.sql};"
            )
        return stmts

    def _compile_dq(self, spec: PipelineSpec) -> list[str]:
        checks: list[str] = []
        for rule in spec.dq_rules:
            sql = self._dq_rule_to_sql(rule, spec)
            if sql:
                checks.append(sql)
        return checks

    def _dq_rule_to_sql(self, rule, spec: PipelineSpec) -> str | None:
        sev = rule.severity.value
        model = rule.model
        field = rule.field

        if rule.check == DQCheck.not_null:
            return (
                f"-- DQ [{sev}] {rule.name}: {field} must not be null\n"
                f"SELECT '{rule.name}' AS rule_name, '{sev}' AS severity,\n"
                f"       COUNT(*) AS violation_count\n"
                f"FROM {model} WHERE {field} IS NULL;"
            )
        elif rule.check == DQCheck.unique:
            return (
                f"-- DQ [{sev}] {rule.name}: {field} must be unique\n"
                f"SELECT '{rule.name}' AS rule_name, '{sev}' AS severity,\n"
                f"       COUNT(*) - COUNT(DISTINCT {field}) AS violation_count\n"
                f"FROM {model};"
            )
        elif rule.check == DQCheck.row_count_gt:
            threshold = rule.params.get("value", 0)
            return (
                f"-- DQ [{sev}] {rule.name}: row count must be > {threshold}\n"
                f"SELECT '{rule.name}' AS rule_name, '{sev}' AS severity,\n"
                f"       CASE WHEN COUNT(*) > {threshold} THEN 0 ELSE 1 END AS violation_count\n"
                f"FROM {model};"
            )
        elif rule.check == DQCheck.min_value:
            threshold = rule.params.get("value", 0)
            return (
                f"-- DQ [{sev}] {rule.name}: {field} must be >= {threshold}\n"
                f"SELECT '{rule.name}' AS rule_name, '{sev}' AS severity,\n"
                f"       COUNT(*) AS violation_count\n"
                f"FROM {model} WHERE {field} < {threshold};"
            )
        elif rule.check == DQCheck.max_value:
            threshold = rule.params.get("value")
            return (
                f"-- DQ [{sev}] {rule.name}: {field} must be <= {threshold}\n"
                f"SELECT '{rule.name}' AS rule_name, '{sev}' AS severity,\n"
                f"       COUNT(*) AS violation_count\n"
                f"FROM {model} WHERE {field} > {threshold};"
            )
        elif rule.check == DQCheck.accepted_values:
            values = rule.params.get("values", [])
            val_list = ", ".join(f"'{v}'" for v in values)
            return (
                f"-- DQ [{sev}] {rule.name}: {field} must be in ({val_list})\n"
                f"SELECT '{rule.name}' AS rule_name, '{sev}' AS severity,\n"
                f"       COUNT(*) AS violation_count\n"
                f"FROM {model} WHERE {field} NOT IN ({val_list});"
            )
        elif rule.check == DQCheck.referential_integrity:
            ref_table = rule.params.get("ref_table")
            ref_field = rule.params.get("ref_field", field)
            return (
                f"-- DQ [{sev}] {rule.name}: {field} must exist in {ref_table}.{ref_field}\n"
                f"SELECT '{rule.name}' AS rule_name, '{sev}' AS severity,\n"
                f"       COUNT(*) AS violation_count\n"
                f"FROM {model} t\n"
                f"WHERE t.{field} IS NOT NULL\n"
                f"  AND NOT EXISTS (SELECT 1 FROM {ref_table} r WHERE r.{ref_field} = t.{field});"
            )
        return None

    def deploy(self, artifacts: CompiledArtifacts, env: dict[str, str]) -> None:
        import duckdb

        db_path = env.get("DUCKDB_PATH", ":memory:")
        self._db_path = db_path

        conn = duckdb.connect(db_path)
        try:
            for stmt in artifacts.ddl:
                conn.execute(stmt)
        finally:
            conn.close()

    def run(self) -> dict[str, Any]:
        if not self._last_artifacts or not self._db_path:
            raise RuntimeError("call deploy() before run()")

        import duckdb

        conn = duckdb.connect(self._db_path)
        results: dict[str, Any] = {"transforms": {}, "dq": []}
        try:
            for stmt in self._last_artifacts.transforms:
                conn.execute(stmt)

            for stmt in self._last_artifacts.dq_checks:
                rows = conn.execute(stmt).fetchall()
                for row in rows:
                    if len(row) >= 3:
                        results["dq"].append({
                            "rule_name": row[0],
                            "severity": row[1],
                            "violation_count": row[2],
                        })

            if self._last_spec:
                for model in self._last_spec.models:
                    count = conn.execute(f"SELECT COUNT(*) FROM {model.name}").fetchone()[0]
                    results["transforms"][model.name] = {"row_count": count}

        finally:
            conn.close()

        return results

    def status(self) -> dict[str, Any]:
        if not self._db_path:
            return {"state": "not_deployed"}
        return {"state": "deployed", "db_path": self._db_path}

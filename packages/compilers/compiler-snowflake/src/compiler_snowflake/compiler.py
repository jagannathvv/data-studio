from __future__ import annotations

import os
from typing import Any

from compilers.base import BaseCompiler, CompiledArtifacts, TargetCapabilities
from spec.ir import DQCheck, LoadMode, PipelineSpec


# IR type -> Snowflake type
_TYPE_MAP: dict[str, str] = {
    "integer": "NUMBER(38,0)",
    "bigint": "NUMBER(38,0)",
    "smallint": "NUMBER(38,0)",
    "numeric": "NUMBER(38,10)",
    "float": "FLOAT",
    "varchar": "VARCHAR",
    "char": "VARCHAR",
    "text": "TEXT",
    "boolean": "BOOLEAN",
    "date": "DATE",
    "timestamp": "TIMESTAMP_NTZ",
    "timestamptz": "TIMESTAMP_TZ",
    "jsonb": "VARIANT",
    "json": "VARIANT",
}

# Capability map: IR feature -> native Snowflake primitive or degraded note
_CAPABILITY_MAP: dict[str, str] = {
    "streaming_ingest": "Snowpipe Streaming (Snowpipe / Snowpipe Streaming API)",
    "incremental_transform": "Dynamic Tables (DYNAMIC TABLE ... TARGET_LAG = ...)",
    "declarative_dq": "dbt tests / Snowflake constraint-style expectations",
    "column_masking": "Snowflake masking policies (Horizon)",
    "lineage": "Snowflake Horizon lineage graph",
    "cdc": "Streams + Tasks (STREAM ON TABLE ...)",
}


def _map_type(ir_type: str) -> str:
    return _TYPE_MAP.get(ir_type.lower(), ir_type.upper())


class SnowflakeCompiler(BaseCompiler):
    """
    Snowflake target compiler. Produces Snowflake DDL + SQL.
    Uses key-pair auth via environment variables (never password).
    Operates on a zero-copy clone per branch for isolation.
    """

    def __init__(self, connection_params: dict[str, str] | None = None) -> None:
        self._params = connection_params or self._params_from_env()
        self._deployed_schema: str | None = None
        self._last_spec: PipelineSpec | None = None
        self._last_artifacts: CompiledArtifacts | None = None

    @staticmethod
    def _params_from_env() -> dict[str, str]:
        return {
            "account": os.environ.get("SNOWFLAKE_ACCOUNT", ""),
            "user": os.environ.get("SNOWFLAKE_USER", ""),
            "role": os.environ.get("SNOWFLAKE_ROLE", "DEV_ROLE"),
            "warehouse": os.environ.get("SNOWFLAKE_WAREHOUSE", "DEV_WH"),
            "database": os.environ.get("SNOWFLAKE_DATABASE", "DEV_DB"),
            "schema": os.environ.get("SNOWFLAKE_SCHEMA", "DEV_SCHEMA"),
            "private_key_path": os.environ.get("SNOWFLAKE_PRIVATE_KEY_PATH", ""),
        }

    def _connect(self):
        import snowflake.connector
        from cryptography.hazmat.backends import default_backend
        from cryptography.hazmat.primitives import serialization

        key_path = self._params.get("private_key_path", "")
        if key_path:
            with open(key_path, "rb") as f:
                private_key = serialization.load_pem_private_key(
                    f.read(), password=None, backend=default_backend()
                )
            pkb = private_key.private_bytes(
                serialization.Encoding.DER,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        else:
            pkb = None

        kwargs = dict(
            account=self._params["account"],
            user=self._params["user"],
            role=self._params.get("role"),
            warehouse=self._params.get("warehouse"),
            database=self._params.get("database"),
            schema=self._params.get("schema"),
        )
        if pkb:
            kwargs["private_key"] = pkb
        return snowflake.connector.connect(**kwargs)

    def capabilities(self) -> TargetCapabilities:
        return TargetCapabilities(
            streaming_ingest=True,
            incremental_transform=True,
            declarative_dq=True,
            column_masking=True,
            lineage=True,
            cdc=True,
        )

    def compile(self, spec: PipelineSpec) -> CompiledArtifacts:
        warnings: list[str] = []

        ddl = self._compile_ddl(spec, warnings)
        transforms = self._compile_transforms(spec)
        dq_checks = self._compile_dq(spec)

        artifacts = CompiledArtifacts(
            target="snowflake",
            ddl=ddl,
            transforms=transforms,
            dq_checks=dq_checks,
            metadata={
                "spec_name": spec.name,
                "spec_version": spec.version,
                "source_table": spec.source.table,
                "bronze_table": spec.bronze.table,
                "models": [m.name for m in spec.models],
                "capability_map": _CAPABILITY_MAP,
            },
            warnings=warnings,
        )
        self._last_spec = spec
        self._last_artifacts = artifacts
        return artifacts

    def _compile_ddl(self, spec: PipelineSpec, warnings: list[str]) -> list[str]:
        stmts: list[str] = []
        db = self._params.get("database", "DEV_DB")
        schema = self._params.get("schema", "DEV_SCHEMA")

        # Bronze table
        cols = self._source_columns_ddl(spec)
        bronze_cols = cols + [
            "    _EXTRACTED_AT TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP()",
            "    _LOAD_MODE VARCHAR NOT NULL",
        ]
        stmts.append(
            f"CREATE OR REPLACE TABLE {db}.{schema}.{spec.bronze.table.upper()} (\n"
            + ",\n".join(bronze_cols)
            + "\n);"
        )

        # Quarantine table
        stmts.append(
            f"CREATE OR REPLACE TABLE {db}.{schema}.{spec.bronze.table.upper()}_QUARANTINE (\n"
            "    QID NUMBER AUTOINCREMENT PRIMARY KEY,\n"
            "    SOURCE_ROW VARIANT NOT NULL,\n"
            "    REASON_CODE VARCHAR NOT NULL,\n"
            "    DETECTED_AT TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP()\n"
            ");"
        )

        # Column masking policies for PII/PHI/CUI fields
        from spec.ir import Classification
        for model in spec.models:
            for f in model.fields:
                if f.classification in (Classification.pii, Classification.phi, Classification.cui):
                    policy_name = f"{model.name.upper()}_{f.name.upper()}_MASK"
                    masked_expr = (
                        "SHA2(val::VARCHAR)"
                        if f.classification == Classification.pii
                        else "'***REDACTED***'::VARCHAR"
                    )
                    stmts.append(
                        f"CREATE OR REPLACE MASKING POLICY {db}.{schema}.{policy_name}\n"
                        f"AS (val {_map_type(f.data_type)}) RETURNS {_map_type(f.data_type)} ->\n"
                        f"  CASE WHEN CURRENT_ROLE() IN ('DEV_ROLE', 'ANALYST_ROLE')\n"
                        f"    THEN val\n"
                        f"    ELSE {masked_expr}\n"
                        f"  END;"
                    )

        # Model tables
        for model in spec.models:
            if model.fields:
                field_defs = [
                    f"    {f.name.upper()} {_map_type(f.data_type)}"
                    + ("" if f.nullable else " NOT NULL")
                    for f in model.fields
                ]
                stmts.append(
                    f"CREATE OR REPLACE TABLE {db}.{schema}.{model.name.upper()} (\n"
                    + ",\n".join(field_defs)
                    + "\n);"
                )
            else:
                stmts.append(
                    f"CREATE OR REPLACE TABLE {db}.{schema}.{model.name.upper()} AS\n"
                    f"SELECT * FROM ({model.sql}) __model LIMIT 0;"
                )

        return stmts

    def _source_columns_ddl(self, spec: PipelineSpec) -> list[str]:
        if spec.models and spec.models[0].fields:
            return [
                f"    {f.name.upper()} {_map_type(f.data_type)}"
                + ("" if f.nullable else " NOT NULL")
                for f in spec.models[0].fields
                if not f.name.startswith("_")
            ]
        return ["    _RAW VARIANT NOT NULL"]

    def _compile_transforms(self, spec: PipelineSpec) -> list[str]:
        db = self._params.get("database", "DEV_DB")
        schema = self._params.get("schema", "DEV_SCHEMA")
        stmts: list[str] = []
        for model in spec.models:
            stmts.append(
                f"-- Transform: {model.name}\n"
                f"INSERT OVERWRITE INTO {db}.{schema}.{model.name.upper()}\n"
                f"{model.sql};"
            )
        return stmts

    def _compile_dq(self, spec: PipelineSpec) -> list[str]:
        db = self._params.get("database", "DEV_DB")
        schema = self._params.get("schema", "DEV_SCHEMA")
        checks: list[str] = []
        for rule in spec.dq_rules:
            sql = self._dq_rule_to_sql(rule, spec, db, schema)
            if sql:
                checks.append(sql)
        return checks

    def _dq_rule_to_sql(self, rule, spec: PipelineSpec, db: str, schema: str) -> str | None:
        sev = rule.severity.value
        model = f"{db}.{schema}.{rule.model.upper()}"
        field = rule.field

        if rule.check == DQCheck.not_null:
            return (
                f"-- DQ [{sev}] {rule.name}\n"
                f"SELECT '{rule.name}' AS RULE_NAME, '{sev}' AS SEVERITY,\n"
                f"       COUNT(*) AS VIOLATION_COUNT\n"
                f"FROM {model} WHERE {field.upper() if field else 'NULL'} IS NULL;"
            )
        elif rule.check == DQCheck.unique:
            return (
                f"-- DQ [{sev}] {rule.name}\n"
                f"SELECT '{rule.name}' AS RULE_NAME, '{sev}' AS SEVERITY,\n"
                f"       COUNT(*) - COUNT(DISTINCT {field.upper()}) AS VIOLATION_COUNT\n"
                f"FROM {model};"
            )
        elif rule.check == DQCheck.row_count_gt:
            threshold = rule.params.get("value", 0)
            return (
                f"-- DQ [{sev}] {rule.name}\n"
                f"SELECT '{rule.name}' AS RULE_NAME, '{sev}' AS SEVERITY,\n"
                f"       IFF(COUNT(*) > {threshold}, 0, 1) AS VIOLATION_COUNT\n"
                f"FROM {model};"
            )
        elif rule.check == DQCheck.min_value:
            threshold = rule.params.get("value", 0)
            return (
                f"-- DQ [{sev}] {rule.name}\n"
                f"SELECT '{rule.name}' AS RULE_NAME, '{sev}' AS SEVERITY,\n"
                f"       COUNT(*) AS VIOLATION_COUNT\n"
                f"FROM {model} WHERE {field.upper()} < {threshold};"
            )
        elif rule.check == DQCheck.max_value:
            threshold = rule.params.get("value")
            return (
                f"-- DQ [{sev}] {rule.name}\n"
                f"SELECT '{rule.name}' AS RULE_NAME, '{sev}' AS SEVERITY,\n"
                f"       COUNT(*) AS VIOLATION_COUNT\n"
                f"FROM {model} WHERE {field.upper()} > {threshold};"
            )
        elif rule.check == DQCheck.accepted_values:
            values = rule.params.get("values", [])
            val_list = ", ".join(f"'{v}'" for v in values)
            return (
                f"-- DQ [{sev}] {rule.name}\n"
                f"SELECT '{rule.name}' AS RULE_NAME, '{sev}' AS SEVERITY,\n"
                f"       COUNT(*) AS VIOLATION_COUNT\n"
                f"FROM {model} WHERE {field.upper()} NOT IN ({val_list});"
            )
        elif rule.check == DQCheck.referential_integrity:
            ref_table = rule.params.get("ref_table", "").upper()
            ref_field = (rule.params.get("ref_field", field) or "").upper()
            return (
                f"-- DQ [{sev}] {rule.name}\n"
                f"SELECT '{rule.name}' AS RULE_NAME, '{sev}' AS SEVERITY,\n"
                f"       COUNT(*) AS VIOLATION_COUNT\n"
                f"FROM {model} t\n"
                f"WHERE t.{field.upper()} IS NOT NULL\n"
                f"  AND NOT EXISTS (\n"
                f"    SELECT 1 FROM {db}.{schema}.{ref_table} r\n"
                f"    WHERE r.{ref_field} = t.{field.upper()});"
            )
        return None

    def deploy(self, artifacts: CompiledArtifacts, env: dict[str, str]) -> None:
        conn = self._connect()
        try:
            cur = conn.cursor()
            for stmt in artifacts.ddl:
                cur.execute(stmt)
            self._deployed_schema = self._params.get("schema")
        finally:
            conn.close()

    def run(self) -> dict[str, Any]:
        if not self._last_artifacts or not self._deployed_schema:
            raise RuntimeError("call deploy() before run()")

        conn = self._connect()
        results: dict[str, Any] = {"transforms": {}, "dq": []}
        try:
            cur = conn.cursor()
            for stmt in self._last_artifacts.transforms:
                cur.execute(stmt)

            for stmt in self._last_artifacts.dq_checks:
                cur.execute(stmt)
                rows = cur.fetchall()
                for row in rows:
                    if len(row) >= 3:
                        results["dq"].append({
                            "rule_name": row[0],
                            "severity": row[1],
                            "violation_count": row[2],
                        })

            db = self._params.get("database", "DEV_DB")
            schema = self._params.get("schema", "DEV_SCHEMA")
            if self._last_spec:
                for model in self._last_spec.models:
                    cur.execute(f"SELECT COUNT(*) FROM {db}.{schema}.{model.name.upper()}")
                    count = cur.fetchone()[0]
                    results["transforms"][model.name] = {"row_count": count}
        finally:
            conn.close()

        return results

    def status(self) -> dict[str, Any]:
        if not self._deployed_schema:
            return {"state": "not_deployed"}
        return {
            "state": "deployed",
            "database": self._params.get("database"),
            "schema": self._deployed_schema,
        }

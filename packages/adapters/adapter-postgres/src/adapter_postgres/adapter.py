from __future__ import annotations

import os
import re
from typing import Any, Generator

from adapters.base import BaseAdapter, FieldProfile, SourceCapabilities, SourceProfile
from spec.ir import LoadMode

_PII_PATTERNS = re.compile(
    r"(ssn|social_security|dob|date_of_birth|birth_date|patient_id|"
    r"first_name|last_name|full_name|email|phone|address|zip)",
    re.IGNORECASE,
)
_CUI_PATTERNS = re.compile(
    r"(npi|diagnosis|procedure|icd|cpt|claim_amount|paid_amount|"
    r"payment|salary|tax_id|ein)",
    re.IGNORECASE,
)

# Postgres -> canonical data type mapping (simplified)
_PG_TYPE_MAP: dict[str, str] = {
    "integer": "integer",
    "bigint": "bigint",
    "smallint": "smallint",
    "serial": "integer",
    "bigserial": "bigint",
    "numeric": "numeric",
    "decimal": "numeric",
    "real": "float",
    "double precision": "float",
    "varchar": "varchar",
    "character varying": "varchar",
    "char": "char",
    "character": "char",
    "text": "text",
    "boolean": "boolean",
    "date": "date",
    "timestamp without time zone": "timestamp",
    "timestamp with time zone": "timestamptz",
    "jsonb": "jsonb",
    "json": "json",
}


def _map_pg_type(pg_type: str) -> str:
    return _PG_TYPE_MAP.get(pg_type.lower(), pg_type.lower())


class PostgresAdapter(BaseAdapter):
    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn or self._dsn_from_env()

    @staticmethod
    def _dsn_from_env() -> str:
        host = os.environ.get("POSTGRES_HOST", "localhost")
        port = os.environ.get("POSTGRES_PORT", "5433")
        user = os.environ.get("POSTGRES_USER", "studio")
        password = os.environ.get("POSTGRES_PASSWORD", "studio_dev_only")
        db = os.environ.get("POSTGRES_DB", "source")
        return f"host={host} port={port} user={user} password={password} dbname={db}"

    def _connect(self):
        import psycopg2
        return psycopg2.connect(self._dsn)

    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            cdc=False,
            incremental=True,
            schema_evolution=True,
            streaming=False,
        )

    def discover(self, table: str, schema: str = "public") -> SourceProfile:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) FROM information_schema.tables
                WHERE table_schema = %s AND table_name = %s
                """,
                (schema, table),
            )
            if cur.fetchone()[0] == 0:
                raise ValueError(f"Table {schema}.{table} does not exist")

            cur.execute(f'SELECT COUNT(*) FROM "{schema}"."{table}"')
            row_count = cur.fetchone()[0]

            cur.execute(
                """
                SELECT column_name, data_type, is_nullable
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                ORDER BY ordinal_position
                """,
                (schema, table),
            )
            columns = cur.fetchall()

            fields: list[FieldProfile] = []
            for col_name, col_type, is_nullable in columns:
                null_count, distinct_count, samples = self._profile_column(
                    cur, schema, table, col_name, row_count
                )
                fields.append(
                    FieldProfile(
                        name=col_name,
                        data_type=_map_pg_type(col_type),
                        nullable=(is_nullable == "YES"),
                        row_count=row_count,
                        null_count=null_count,
                        distinct_count=distinct_count,
                        sample_values=samples,
                        candidate_pii=bool(_PII_PATTERNS.search(col_name)),
                        candidate_cui=bool(_CUI_PATTERNS.search(col_name)),
                    )
                )

        return SourceProfile(
            adapter="postgres",
            schema_name=schema,
            table=table,
            row_count=row_count,
            fields=fields,
        )

    def _profile_column(
        self,
        cur,
        schema: str,
        table: str,
        col: str,
        row_count: int,
    ) -> tuple[int, int, list[Any]]:
        null_count = 0
        distinct_count = 0
        samples: list[Any] = []

        if row_count == 0:
            return null_count, distinct_count, samples

        cur.execute(
            f'SELECT COUNT(*) FROM "{schema}"."{table}" WHERE "{col}" IS NULL'
        )
        null_count = cur.fetchone()[0]

        cur.execute(
            f'SELECT COUNT(DISTINCT "{col}") FROM "{schema}"."{table}"'
        )
        distinct_count = cur.fetchone()[0]

        cur.execute(
            f'SELECT "{col}" FROM "{schema}"."{table}" WHERE "{col}" IS NOT NULL LIMIT 5'
        )
        samples = [row[0] for row in cur.fetchall()]

        return null_count, distinct_count, samples

    def extract(
        self,
        table: str,
        mode: LoadMode,
        schema: str = "public",
        watermark_col: str | None = None,
        watermark_value: Any = None,
        batch_size: int = 1000,
    ) -> Generator[dict[str, Any], None, None]:
        if mode == LoadMode.cdc:
            raise NotImplementedError("CDC not yet implemented for Postgres adapter")

        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                ORDER BY ordinal_position
                """,
                (schema, table),
            )
            col_names = [row[0] for row in cur.fetchall()]

            if mode == LoadMode.incremental:
                if not watermark_col:
                    raise ValueError("incremental extract requires watermark_col")
                where = f'WHERE "{watermark_col}" > %s' if watermark_value is not None else ""
                params = (watermark_value,) if watermark_value is not None else ()
            else:
                where = ""
                params = ()

            query = f'SELECT * FROM "{schema}"."{table}" {where}'
            cur.execute(query, params)

            while True:
                rows = cur.fetchmany(batch_size)
                if not rows:
                    break
                for row in rows:
                    yield dict(zip(col_names, row))

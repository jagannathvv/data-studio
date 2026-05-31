"""
DataLoader: streams rows from a source adapter into a target's bronze table.
Target-agnostic — writes via a simple INSERT protocol that both DuckDB and
Snowflake compilers expose through their connection helpers.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Generator

from spec.ir import LoadMode


@dataclass
class LoadStats:
    table: str
    rows_loaded: int = 0
    rows_quarantined: int = 0
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None
    errors: list[str] = field(default_factory=list)


class DataLoader:
    """
    Streams rows from adapter.extract() into a target bronze table.
    Handles batching and augments each row with metadata columns.
    """

    def __init__(self, batch_size: int = 500) -> None:
        self.batch_size = batch_size

    def load_to_duckdb(
        self,
        adapter,
        table: str,
        bronze_table: str,
        db_path: str,
        mode: LoadMode = LoadMode.full,
        col_names: list[str] | None = None,
        **extract_kwargs: Any,
    ) -> LoadStats:
        import duckdb

        stats = LoadStats(table=bronze_table)
        conn = duckdb.connect(db_path)
        try:
            if col_names is None:
                col_names = self._get_duckdb_columns(conn, bronze_table)

            source_cols = [c for c in col_names if not c.startswith("_")]
            placeholders = ", ".join("?" * (len(source_cols) + 2))
            insert_sql = (
                f"INSERT INTO {bronze_table} "
                f"({', '.join(source_cols)}, _extracted_at, _load_mode) "
                f"VALUES ({placeholders})"
            )

            batch: list[tuple] = []
            now = datetime.now(timezone.utc)

            for row in adapter.extract(table, mode, **extract_kwargs):
                values = tuple(row.get(c) for c in source_cols)
                batch.append(values + (now, mode.value))
                if len(batch) >= self.batch_size:
                    conn.executemany(insert_sql, batch)
                    stats.rows_loaded += len(batch)
                    batch = []

            if batch:
                conn.executemany(insert_sql, batch)
                stats.rows_loaded += len(batch)

        except Exception as e:
            stats.errors.append(str(e))
            raise
        finally:
            stats.finished_at = datetime.now(timezone.utc)
            conn.close()

        return stats

    def load_to_snowflake(
        self,
        adapter,
        table: str,
        bronze_table: str,
        snowflake_conn,
        db: str,
        schema: str,
        mode: LoadMode = LoadMode.full,
        col_names: list[str] | None = None,
        **extract_kwargs: Any,
    ) -> LoadStats:
        stats = LoadStats(table=bronze_table)
        cur = snowflake_conn.cursor()
        qualified = f"{db}.{schema}.{bronze_table.upper()}"

        try:
            if col_names is None:
                col_names = self._get_snowflake_columns(cur, db, schema, bronze_table)

            source_cols = [c for c in col_names if not c.startswith("_")]
            sf_cols = [c.upper() for c in source_cols]
            placeholders = ", ".join(["%s"] * (len(source_cols) + 2))
            insert_sql = (
                f"INSERT INTO {qualified} "
                f"({', '.join(sf_cols)}, _EXTRACTED_AT, _LOAD_MODE) "
                f"VALUES ({placeholders})"
            )

            batch: list[tuple] = []
            now = datetime.now(timezone.utc)

            for row in adapter.extract(table, mode, **extract_kwargs):
                values = tuple(row.get(c) for c in source_cols)
                batch.append(values + (now, mode.value))
                if len(batch) >= self.batch_size:
                    cur.executemany(insert_sql, batch)
                    stats.rows_loaded += len(batch)
                    batch = []

            if batch:
                cur.executemany(insert_sql, batch)
                stats.rows_loaded += len(batch)

        except Exception as e:
            stats.errors.append(str(e))
            raise
        finally:
            stats.finished_at = datetime.now(timezone.utc)
            cur.close()

        return stats

    def _get_duckdb_columns(self, conn, table: str) -> list[str]:
        result = conn.execute(f"DESCRIBE {table}").fetchall()
        return [row[0] for row in result]

    def _get_snowflake_columns(self, cur, db: str, schema: str, table: str) -> list[str]:
        cur.execute(f"DESCRIBE TABLE {db}.{schema}.{table.upper()}")
        return [row[0].lower() for row in cur.fetchall()]

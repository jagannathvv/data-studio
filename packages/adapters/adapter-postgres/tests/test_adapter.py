from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from adapter_postgres.adapter import PostgresAdapter
from adapters.base import SourceProfile
from spec.ir import LoadMode


def _make_adapter() -> PostgresAdapter:
    return PostgresAdapter(dsn="host=localhost port=5433 user=studio password=x dbname=source")


def _mock_conn(describe_rows, data_rows, row_count=10):
    """Return a context-manager mock wrapping a cursor mock."""
    cur = MagicMock()
    cur.__enter__ = lambda s: s
    cur.__exit__ = MagicMock(return_value=False)

    call_count = 0

    def fetchone_side_effect():
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return (1,)          # table exists check
        if call_count == 2:
            return (row_count,)  # COUNT(*)
        return (row_count,)      # per-column COUNT NULL / COUNT DISTINCT

    cur.fetchone.side_effect = fetchone_side_effect
    cur.fetchall.side_effect = [
        describe_rows,           # information_schema columns
        *[[]] * 100,             # per-column samples (return empty)
    ]

    conn = MagicMock()
    conn.__enter__ = lambda s: s
    conn.__exit__ = MagicMock(return_value=False)
    conn.cursor.return_value = cur
    return conn, cur


class TestPostgresAdapterCapabilities:
    def test_capabilities(self):
        adapter = _make_adapter()
        caps = adapter.capabilities()
        assert caps.incremental is True
        assert caps.cdc is False
        assert caps.streaming is False


class TestPostgresAdapterDiscover:
    def test_discover_returns_profile(self):
        adapter = _make_adapter()
        describe_rows = [
            ("claim_id", "integer", "NO"),
            ("member_id", "integer", "YES"),
            ("claim_amount", "numeric", "YES"),
            ("ssn", "char", "YES"),
        ]

        cur = MagicMock()
        cur.__enter__ = lambda s: s
        cur.__exit__ = MagicMock(return_value=False)

        fetchone_results = iter([
            (1,),   # table exists
            (13,),  # row count
            (0,), (12,),   # claim_id: null_count, distinct
            (1,), (12,),   # member_id
            (2,), (10,),   # claim_amount
            (3,), (13,),   # ssn
        ])
        cur.fetchone.side_effect = lambda: next(fetchone_results)

        fetchall_results = iter([
            describe_rows,
            [],  # claim_id samples
            [],  # member_id samples
            [],  # claim_amount samples
            [],  # ssn samples
        ])
        cur.fetchall.side_effect = lambda: next(fetchall_results)

        conn = MagicMock()
        conn.__enter__ = lambda s: s
        conn.__exit__ = MagicMock(return_value=False)
        conn.cursor.return_value = cur

        with patch.object(adapter, "_connect", return_value=conn):
            profile = adapter.discover("claims")

        assert isinstance(profile, SourceProfile)
        assert profile.table == "claims"
        assert profile.row_count == 13
        assert len(profile.fields) == 4

        ssn_field = next(f for f in profile.fields if f.name == "ssn")
        assert ssn_field.candidate_pii is True

        amount_field = next(f for f in profile.fields if f.name == "claim_amount")
        assert amount_field.candidate_cui is True

        claim_id_field = next(f for f in profile.fields if f.name == "claim_id")
        assert claim_id_field.nullable is False

    def test_discover_nonexistent_table_raises(self):
        adapter = _make_adapter()

        cur = MagicMock()
        cur.__enter__ = lambda s: s
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchone.return_value = (0,)  # table not found

        conn = MagicMock()
        conn.__enter__ = lambda s: s
        conn.__exit__ = MagicMock(return_value=False)
        conn.cursor.return_value = cur

        with patch.object(adapter, "_connect", return_value=conn):
            with pytest.raises(ValueError, match="does not exist"):
                adapter.discover("nonexistent_table")


class TestPostgresAdapterExtract:
    def test_full_extract_yields_dicts(self):
        adapter = _make_adapter()

        cur = MagicMock()
        cur.__enter__ = lambda s: s
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchall.return_value = [("claim_id", "integer", "NO"),
                                     ("claim_amount", "numeric", "YES")]
        cur.fetchmany.side_effect = [
            [(1, 100.0), (2, 200.0)],
            [],  # end of stream
        ]

        conn = MagicMock()
        conn.__enter__ = lambda s: s
        conn.__exit__ = MagicMock(return_value=False)
        conn.cursor.return_value = cur

        with patch.object(adapter, "_connect", return_value=conn):
            rows = list(adapter.extract("claims", LoadMode.full))

        assert rows == [
            {"claim_id": 1, "claim_amount": 100.0},
            {"claim_id": 2, "claim_amount": 200.0},
        ]

    def test_incremental_without_watermark_raises(self):
        adapter = _make_adapter()

        cur = MagicMock()
        cur.__enter__ = lambda s: s
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchall.return_value = [("claim_id", "integer", "NO")]
        cur.fetchmany.return_value = []

        conn = MagicMock()
        conn.__enter__ = lambda s: s
        conn.__exit__ = MagicMock(return_value=False)
        conn.cursor.return_value = cur

        with patch.object(adapter, "_connect", return_value=conn):
            with pytest.raises(ValueError, match="watermark_col"):
                list(adapter.extract("claims", LoadMode.incremental))

    def test_cdc_not_implemented(self):
        adapter = _make_adapter()
        with pytest.raises(NotImplementedError):
            list(adapter.extract("claims", LoadMode.cdc))

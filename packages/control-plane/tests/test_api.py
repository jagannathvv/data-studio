"""
Tests for the FastAPI control plane API.

Run from repo root:
  .venv/Scripts/python -m pytest packages/control-plane/tests/ --import-mode=importlib -v --tb=short
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Minimal valid PipelineSpec payload for tests
# ---------------------------------------------------------------------------
MINIMAL_SPEC = {
    "name": "test_pipeline",
    "version": "0.1.0",
    "source": {
        "adapter": "postgres",
        "connection_ref": "pg_dev",
        "table": "orders",
        "load_mode": "full",
    },
    "bronze": {
        "table": "bronze_orders",
    },
    "models": [
        {
            "name": "silver_orders",
            "sql": "SELECT id, amount FROM bronze_orders WHERE amount > 0",
            "fields": [
                {"name": "id", "data_type": "integer"},
                {"name": "amount", "data_type": "numeric"},
            ],
        }
    ],
    "dq_rules": [],
}


# ---------------------------------------------------------------------------
# Fixture: patch SPECS_DIR and AUDIT_LOG to temp dirs so tests are isolated
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    """Redirect SPECS_DIR and AUDIT_LOG to a tmp dir for each test."""
    import control_plane.api as api_module

    specs_dir = tmp_path / "specs"
    specs_dir.mkdir()
    audit_log = tmp_path / "audit.log"

    monkeypatch.setattr(api_module, "SPECS_DIR", specs_dir)
    monkeypatch.setattr(api_module, "AUDIT_LOG", audit_log)
    # Clear in-memory run results between tests
    api_module._run_results.clear()
    yield specs_dir, audit_log


@pytest.fixture()
def client(isolated_storage):
    from control_plane.api import app
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


# ---------------------------------------------------------------------------
# Helper: store a spec via the API
# ---------------------------------------------------------------------------
def _post_spec(client, spec=None):
    if spec is None:
        spec = MINIMAL_SPEC
    return client.post("/specs", json=spec)


# ---------------------------------------------------------------------------
# /health
# ---------------------------------------------------------------------------
class TestHealth:
    def test_health_ok(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "specs_count" in data

    def test_health_counts_specs(self, client):
        _post_spec(client)
        resp = client.get("/health")
        assert resp.json()["specs_count"] == 1


# ---------------------------------------------------------------------------
# POST /specs
# ---------------------------------------------------------------------------
class TestCreateSpec:
    def test_create_returns_201(self, client):
        resp = _post_spec(client)
        assert resp.status_code == 201

    def test_create_returns_name_and_version(self, client):
        resp = _post_spec(client)
        data = resp.json()
        assert data["name"] == "test_pipeline"
        assert data["version"] == "0.1.0"

    def test_create_writes_file(self, client, isolated_storage):
        specs_dir, _ = isolated_storage
        _post_spec(client)
        assert (specs_dir / "test_pipeline.json").exists()

    def test_create_invalid_spec_returns_422(self, client):
        bad = {"name": "", "source": {}, "bronze": {}}
        resp = client.post("/specs", json=bad)
        assert resp.status_code == 422

    def test_create_missing_required_fields_returns_422(self, client):
        resp = client.post("/specs", json={"name": "oops"})
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# GET /specs
# ---------------------------------------------------------------------------
class TestListSpecs:
    def test_list_empty(self, client):
        resp = client.get("/specs")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_list_returns_stored_spec(self, client):
        _post_spec(client)
        resp = client.get("/specs")
        assert resp.status_code == 200
        items = resp.json()
        assert len(items) == 1
        assert items[0]["name"] == "test_pipeline"
        assert "version" in items[0]

    def test_list_multiple_specs(self, client):
        _post_spec(client)
        spec2 = dict(MINIMAL_SPEC, name="another_pipeline")
        client.post("/specs", json=spec2)
        resp = client.get("/specs")
        names = [i["name"] for i in resp.json()]
        assert "test_pipeline" in names
        assert "another_pipeline" in names


# ---------------------------------------------------------------------------
# GET /specs/{name}
# ---------------------------------------------------------------------------
class TestGetSpec:
    def test_get_existing_spec(self, client):
        _post_spec(client)
        resp = client.get("/specs/test_pipeline")
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "test_pipeline"

    def test_get_missing_spec_returns_404(self, client):
        resp = client.get("/specs/does_not_exist")
        assert resp.status_code == 404

    def test_get_returns_full_spec(self, client):
        _post_spec(client)
        resp = client.get("/specs/test_pipeline")
        data = resp.json()
        assert "source" in data
        assert "bronze" in data
        assert "models" in data


# ---------------------------------------------------------------------------
# DELETE /specs/{name}
# ---------------------------------------------------------------------------
class TestDeleteSpec:
    def test_delete_existing_spec(self, client):
        _post_spec(client)
        resp = client.delete("/specs/test_pipeline")
        assert resp.status_code == 200
        assert resp.json()["deleted"] == "test_pipeline"

    def test_delete_removes_file(self, client, isolated_storage):
        specs_dir, _ = isolated_storage
        _post_spec(client)
        assert (specs_dir / "test_pipeline.json").exists()
        client.delete("/specs/test_pipeline")
        assert not (specs_dir / "test_pipeline.json").exists()

    def test_delete_missing_spec_returns_404(self, client):
        resp = client.delete("/specs/no_such_spec")
        assert resp.status_code == 404

    def test_delete_then_get_returns_404(self, client):
        _post_spec(client)
        client.delete("/specs/test_pipeline")
        resp = client.get("/specs/test_pipeline")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# POST /specs/{name}/compile  (mocked compiler)
# ---------------------------------------------------------------------------
class TestCompileSpec:
    def _mock_artifacts(self):
        artifacts = MagicMock()
        artifacts.target = "duckdb"
        artifacts.ddl = ["CREATE TABLE bronze_orders (id INTEGER, amount DECIMAL);"]
        artifacts.transforms = ["INSERT INTO silver_orders SELECT id, amount FROM bronze_orders WHERE amount > 0;"]
        artifacts.dq_checks = []
        artifacts.warnings = []
        return artifacts

    def test_compile_duckdb_returns_ddl(self, client):
        _post_spec(client)
        with patch("compiler_duckdb.compiler.DuckDBCompiler.compile", return_value=self._mock_artifacts()):
            resp = client.post("/specs/test_pipeline/compile?target=duckdb")
        assert resp.status_code == 200
        data = resp.json()
        assert data["target"] == "duckdb"
        assert isinstance(data["ddl"], list)
        assert len(data["ddl"]) > 0
        assert isinstance(data["transforms"], list)
        assert isinstance(data["warnings"], list)

    def test_compile_returns_dq_checks_key(self, client):
        _post_spec(client)
        with patch("compiler_duckdb.compiler.DuckDBCompiler.compile", return_value=self._mock_artifacts()):
            resp = client.post("/specs/test_pipeline/compile?target=duckdb")
        data = resp.json()
        assert "dq_checks" in data

    def test_compile_missing_spec_returns_404(self, client):
        resp = client.post("/specs/ghost/compile?target=duckdb")
        assert resp.status_code == 404

    def test_compile_invalid_target_returns_422(self, client):
        _post_spec(client)
        resp = client.post("/specs/test_pipeline/compile?target=badtarget")
        assert resp.status_code == 422

    def test_compile_default_target_is_duckdb(self, client):
        _post_spec(client)
        with patch("compiler_duckdb.compiler.DuckDBCompiler.compile", return_value=self._mock_artifacts()):
            resp = client.post("/specs/test_pipeline/compile")
        assert resp.status_code == 200
        assert resp.json()["target"] == "duckdb"


# ---------------------------------------------------------------------------
# POST /specs/{name}/run  (mocked pipeline runner)
# ---------------------------------------------------------------------------
class TestRunSpec:
    def _make_pipeline_result(self, spec_name="test_pipeline"):
        from runtime.pipeline import PipelineResult
        from runtime.loader import LoadStats
        from datetime import datetime, timezone
        result = PipelineResult(
            spec_name=spec_name,
            target="duckdb",
            load_stats=LoadStats(table="bronze_orders", rows_loaded=42),
            dq_results=[],
            row_counts={"silver_orders": 42},
            warnings=[],
            fail_violations=[],
            success=True,
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
        )
        return result

    def test_run_returns_success(self, client):
        _post_spec(client)
        mock_result = self._make_pipeline_result()
        with patch("control_plane.api.run_pipeline_full", return_value=mock_result), \
             patch("control_plane.api.PostgresAdapter") as mock_adapter_cls:
            mock_adapter_cls.return_value = MagicMock()
            resp = client.post("/specs/test_pipeline/run?target=duckdb&db_path=:memory:")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["spec_name"] == "test_pipeline"
        assert data["target"] == "duckdb"

    def test_run_stores_result_in_memory(self, client):
        import control_plane.api as api_module
        _post_spec(client)
        mock_result = self._make_pipeline_result()
        with patch("control_plane.api.run_pipeline_full", return_value=mock_result), \
             patch("control_plane.api.PostgresAdapter") as mock_adapter_cls:
            mock_adapter_cls.return_value = MagicMock()
            client.post("/specs/test_pipeline/run?target=duckdb")
        assert "test_pipeline" in api_module._run_results

    def test_run_missing_spec_returns_404(self, client):
        resp = client.post("/specs/ghost/run?target=duckdb")
        assert resp.status_code == 404

    def test_run_returns_row_counts(self, client):
        _post_spec(client)
        mock_result = self._make_pipeline_result()
        with patch("control_plane.api.run_pipeline_full", return_value=mock_result), \
             patch("control_plane.api.PostgresAdapter") as mock_adapter_cls:
            mock_adapter_cls.return_value = MagicMock()
            resp = client.post("/specs/test_pipeline/run?target=duckdb")
        data = resp.json()
        assert "row_counts" in data
        assert data["row_counts"]["silver_orders"] == 42


# ---------------------------------------------------------------------------
# GET /specs/{name}/status
# ---------------------------------------------------------------------------
class TestSpecStatus:
    def test_status_no_run_returns_404(self, client):
        _post_spec(client)
        resp = client.get("/specs/test_pipeline/status")
        assert resp.status_code == 404

    def test_status_after_run_returns_result(self, client):
        import control_plane.api as api_module
        _post_spec(client)
        # Seed the in-memory store directly (simulating a completed run)
        api_module._run_results["test_pipeline"] = {
            "spec_name": "test_pipeline",
            "target": "duckdb",
            "success": True,
            "row_counts": {"silver_orders": 10},
            "dq_results": [],
            "fail_violations": [],
        }
        resp = client.get("/specs/test_pipeline/status")
        assert resp.status_code == 200
        assert resp.json()["success"] is True


# ---------------------------------------------------------------------------
# GET /audit
# ---------------------------------------------------------------------------
class TestAudit:
    def test_audit_empty_log(self, client):
        # The /health call in isolated_storage fixture writes to audit already,
        # so just ensure we get a valid response
        resp = client.get("/audit")
        assert resp.status_code == 200
        assert "lines" in resp.json()

    def test_audit_records_spec_creation(self, client, isolated_storage):
        _, audit_log = isolated_storage
        _post_spec(client)
        resp = client.get("/audit")
        lines = resp.json()["lines"]
        assert any("POST /specs" in line for line in lines)

    def test_audit_has_spec_name_in_entry(self, client, isolated_storage):
        _, audit_log = isolated_storage
        _post_spec(client)
        resp = client.get("/audit")
        lines = resp.json()["lines"]
        assert any("test_pipeline" in line for line in lines)

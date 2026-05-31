"""
FastAPI control-plane API for Data Studio.

Endpoints:
  POST   /specs                   — save a PipelineSpec JSON body
  GET    /specs                   — list stored specs (names + versions)
  GET    /specs/{name}            — return a stored spec
  DELETE /specs/{name}            — delete a stored spec
  POST   /specs/{name}/compile    — compile spec; query param target=duckdb|snowflake
  POST   /specs/{name}/run        — full run (load+transform+DQ)
  GET    /specs/{name}/status     — last run result for this spec
  GET    /audit                   — last 100 lines of audit.log
  GET    /health                  — {status: ok, specs_count: N}
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query

# ---------------------------------------------------------------------------
# Runtime dependencies — imported at module level so they can be patched in
# tests. The root conftest.py ensures all package src dirs are on sys.path.
# ---------------------------------------------------------------------------
from spec.ir import PipelineSpec
from runtime.pipeline import run_pipeline_full, run_pipeline_snowflake
from runtime.env_loader import postgres_dsn, snowflake_params
from adapter_postgres.adapter import PostgresAdapter
from compiler_duckdb.compiler import DuckDBCompiler
from compiler_snowflake.compiler import SnowflakeCompiler

# ---------------------------------------------------------------------------
# Storage paths
# ---------------------------------------------------------------------------
# Resolve from __file__: .../packages/control-plane/src/control_plane/api.py
#   parents[0] = control_plane/
#   parents[1] = src/
#   parents[2] = control-plane/
#   parents[3] = packages/
#   parents[4] = data-studio/  (repo root)
_REPO_ROOT = Path(__file__).parents[4]
SPECS_DIR = _REPO_ROOT / "specs"
AUDIT_LOG = _REPO_ROOT / "audit.log"

SPECS_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# In-memory run results store: {spec_name: dict}  (plain dict, JSON-serialisable)
# ---------------------------------------------------------------------------
_run_results: dict[str, dict[str, Any]] = {}

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(title="Data Studio Control Plane", version="0.1.0")


# ---------------------------------------------------------------------------
# Audit helper
# ---------------------------------------------------------------------------
def _audit(method: str, path: str, spec: str = "-") -> None:
    ts = datetime.now(timezone.utc).isoformat()
    line = f"{ts} | endpoint={method} {path} | spec={spec}\n"
    with open(AUDIT_LOG, "a", encoding="utf-8") as f:
        f.write(line)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def _spec_path(name: str) -> Path:
    return SPECS_DIR / f"{name}.json"


def _load_spec_dict(name: str) -> dict:
    p = _spec_path(name)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"Spec '{name}' not found")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _pipeline_result_to_dict(result) -> dict[str, Any]:
    """Convert a PipelineResult dataclass to a JSON-serialisable dict."""
    load_stats = None
    if result.load_stats is not None:
        ls = result.load_stats
        load_stats = {
            "table": ls.table,
            "rows_loaded": ls.rows_loaded,
            "rows_quarantined": ls.rows_quarantined,
            "errors": ls.errors,
        }
    return {
        "spec_name": result.spec_name,
        "target": result.target,
        "success": result.success,
        "load_stats": load_stats,
        "dq_results": result.dq_results,
        "row_counts": result.row_counts,
        "warnings": getattr(result, "warnings", []),
        "fail_violations": result.fail_violations,
        "started_at": result.started_at.isoformat() if result.started_at else None,
        "finished_at": result.finished_at.isoformat() if result.finished_at else None,
        "summary": result.summary() if hasattr(result, "summary") else None,
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.post("/specs", status_code=201)
def create_spec(body: dict) -> dict:
    """Save a PipelineSpec JSON body to disk."""
    try:
        spec = PipelineSpec(**body)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    name = spec.name
    p = _spec_path(name)
    spec.to_json_file(str(p))
    _audit("POST", "/specs", name)
    return {"name": name, "version": spec.version, "stored": str(p)}


@app.get("/specs")
def list_specs() -> list[dict]:
    """List all stored specs (name + version)."""
    _audit("GET", "/specs")
    results = []
    for p in sorted(SPECS_DIR.glob("*.json")):
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            results.append({"name": data.get("name", p.stem), "version": data.get("version", "unknown")})
        except Exception:
            results.append({"name": p.stem, "version": "unknown"})
    return results


@app.get("/specs/{name}")
def get_spec(name: str) -> dict:
    """Return a stored spec by name."""
    _audit("GET", f"/specs/{name}", name)
    return _load_spec_dict(name)


@app.delete("/specs/{name}", status_code=200)
def delete_spec(name: str) -> dict:
    """Delete a stored spec."""
    p = _spec_path(name)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"Spec '{name}' not found")
    p.unlink()
    _run_results.pop(name, None)
    _audit("DELETE", f"/specs/{name}", name)
    return {"deleted": name}


@app.post("/specs/{name}/compile")
def compile_spec(
    name: str,
    target: str = Query(default="duckdb", pattern="^(duckdb|snowflake)$"),
) -> dict:
    """Compile a spec and return DDL, transforms, DQ checks, and warnings."""
    _audit("POST", f"/specs/{name}/compile", name)
    spec_dict = _load_spec_dict(name)

    try:
        spec = PipelineSpec(**spec_dict)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    compiler = DuckDBCompiler() if target == "duckdb" else SnowflakeCompiler()

    try:
        artifacts = compiler.compile(spec)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Compilation failed: {exc}")

    return {
        "target": artifacts.target,
        "ddl": artifacts.ddl,
        "transforms": artifacts.transforms,
        "dq_checks": artifacts.dq_checks,
        "warnings": artifacts.warnings,
    }


@app.post("/specs/{name}/run")
def run_spec(
    name: str,
    target: str = Query(default="duckdb", pattern="^(duckdb|snowflake)$"),
    db_path: str = Query(default=":memory:"),
) -> dict:
    """Full pipeline run: load + transform + DQ. Returns PipelineResult as JSON."""
    _audit("POST", f"/specs/{name}/run", name)
    spec_dict = _load_spec_dict(name)

    try:
        spec = PipelineSpec(**spec_dict)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    try:
        adapter = PostgresAdapter(dsn=postgres_dsn())
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not initialise Postgres adapter: {exc}")

    if target == "duckdb":
        compiler = DuckDBCompiler()
        deploy_env = {"DUCKDB_PATH": db_path}
        try:
            result = run_pipeline_full(spec, adapter, compiler, deploy_env, db_path=db_path, target="duckdb")
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Pipeline run failed: {exc}")
    else:
        params = snowflake_params()
        compiler = SnowflakeCompiler(connection_params=params)
        try:
            import snowflake.connector
            snowflake_conn = snowflake.connector.connect(**{
                k: v for k, v in params.items()
                if k in ("account", "user", "role", "warehouse", "database", "schema")
            })
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Could not connect to Snowflake: {exc}")
        try:
            result = run_pipeline_snowflake(spec, adapter, compiler, snowflake_conn)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Pipeline run failed: {exc}")

    result_dict = _pipeline_result_to_dict(result)
    _run_results[name] = result_dict
    return result_dict


@app.get("/specs/{name}/status")
def spec_status(name: str) -> dict:
    """Return the last run result for this spec (in-memory)."""
    _audit("GET", f"/specs/{name}/status", name)
    if name not in _run_results:
        raise HTTPException(status_code=404, detail=f"No run result found for spec '{name}'")
    return _run_results[name]


@app.get("/audit")
def get_audit() -> dict:
    """Return the last 100 lines of audit.log."""
    _audit("GET", "/audit")
    if not AUDIT_LOG.exists():
        return {"lines": []}
    with open(AUDIT_LOG, encoding="utf-8") as f:
        lines = f.readlines()
    return {"lines": [line.rstrip("\n") for line in lines[-100:]]}


@app.get("/health")
def health() -> dict:
    """Return API health status and count of stored specs."""
    _audit("GET", "/health")
    count = len(list(SPECS_DIR.glob("*.json")))
    return {"status": "ok", "specs_count": count}

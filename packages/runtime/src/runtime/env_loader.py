from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

_ROOT = Path(__file__).parents[4]  # repo root: runtime/src/runtime -> runtime/src -> runtime -> packages -> repo


def load_env(env_path: str | None = None) -> None:
    path = env_path or str(_ROOT / ".env")
    load_dotenv(path, override=False)


def postgres_dsn() -> str:
    load_env()
    host = os.environ.get("POSTGRES_HOST", "localhost")
    port = os.environ.get("POSTGRES_PORT", "5433")
    user = os.environ.get("POSTGRES_USER", "studio")
    password = os.environ.get("POSTGRES_PASSWORD", "studio_dev_only")
    db = os.environ.get("POSTGRES_DB", "source")
    return f"host={host} port={port} user={user} password={password} dbname={db}"


def snowflake_params() -> dict[str, str]:
    load_env()
    return {
        "account": os.environ["SNOWFLAKE_ACCOUNT"],
        "user": os.environ["SNOWFLAKE_USER"],
        "role": os.environ.get("SNOWFLAKE_ROLE", "STUDIO_DEV_ROLE"),
        "warehouse": os.environ.get("SNOWFLAKE_WAREHOUSE", "STUDIO_DEV_WH"),
        "database": os.environ.get("SNOWFLAKE_DATABASE", "STUDIO_DEV"),
        "schema": os.environ.get("SNOWFLAKE_SCHEMA", "DEV"),
        "private_key_path": os.environ.get("SNOWFLAKE_PRIVATE_KEY_PATH", ""),
    }

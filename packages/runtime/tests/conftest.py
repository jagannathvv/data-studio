# Root conftest.py handles sys.path setup.
import pytest

def pytest_configure(config):
    config.addinivalue_line("markers", "integration: requires live Docker Postgres on port 5433")
    config.addinivalue_line("markers", "snowflake: requires live Snowflake credentials in .env")

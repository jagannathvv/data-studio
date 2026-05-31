import sys
import os

ROOT = os.path.dirname(__file__)

# Add all package src paths so tests can import across packages without install
_paths = [
    "packages/spec/src",
    "packages/compilers/src",
    "packages/compilers/compiler-duckdb/src",
    "packages/compilers/compiler-snowflake/src",
    "packages/adapters/src",
    "packages/adapters/adapter-postgres/src",
    "packages/control-plane/src",
    "packages/runtime/src",
]
for p in _paths:
    full = os.path.join(ROOT, p)
    if full not in sys.path:
        sys.path.insert(0, full)

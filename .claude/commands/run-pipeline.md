---
name: run-pipeline
description: Compile + deploy + run + assert a pipeline against a target. Usage: /run-pipeline --target duckdb|snowflake
---
Parse $ARGUMENTS for --target value (default: duckdb).
Run:
  python -m control_plane.runner --target $TARGET --spec $SPEC
This compiles the IR, deploys to the target, runs the pipeline, and asserts
row counts and DQ pass rate. Report results and any DQ quarantine counts.

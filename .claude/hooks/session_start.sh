#!/usr/bin/env bash
# Injected at every session start. Reminds the agent of project rules.
cat <<'MSG'
=== DATA STUDIO SESSION START ===
Rules:
  - Never execute against a prod target. Dev only.
  - Select a skill before acting.
  - IR is the only stable contract. Do not bake target-specific assumptions into it.
  - DuckDB inner loop -> Snowflake real check. Run pytest before committing.
  - Every field needs a classification tag before spec is finalized.
=================================
MSG

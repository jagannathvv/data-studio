#!/usr/bin/env bash
# PostToolUse: Bash|Edit|Write
# Appends an audit entry and runs linters/tests when source files change.
set -euo pipefail

TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
TOOL="${CLAUDE_TOOL_NAME:-unknown}"
TARGET="${CLAUDE_TOOL_TARGET:-unknown}"
AUDIT_LOG="audit.log"

echo "${TIMESTAMP} | tool=${TOOL} | target=${TARGET}" >> "$AUDIT_LOG"

# Run tests only when Python source files change
if echo "$TARGET" | grep -qE "\.(py)$"; then
  if command -v pytest &>/dev/null; then
    echo "--- Running pytest ---"
    pytest packages/ -q --tb=short 2>&1 | tail -20 || true
  fi
fi

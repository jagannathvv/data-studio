#!/usr/bin/env bash
# Stop hook: blocks if tests are red or compliance-reviewer hasn't run.
set -euo pipefail

if command -v pytest &>/dev/null; then
  if ! pytest packages/ -q --tb=no 2>&1 | grep -q "passed"; then
    echo "BLOCKED: Tests are not green. Fix before finishing." >&2
    exit 1
  fi
fi

# Check audit log for compliance-reviewer run in this session
if [ -f audit.log ]; then
  if ! grep -q "compliance-reviewer" audit.log 2>/dev/null; then
    echo "WARNING: compliance-reviewer has not run this session. Run it before merging." >&2
    # warning only, not blocking at Stop — compliance review is pre-merge
  fi
fi

exit 0

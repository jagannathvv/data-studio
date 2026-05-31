#!/usr/bin/env bash
# PreToolUse: Bash commands.
# Blocks execution if command targets a prod target or stages secrets.
set -euo pipefail

COMMAND="${CLAUDE_TOOL_INPUT:-}"

# Block prod target connections
if echo "$COMMAND" | grep -qiE "(SNOWFLAKE_ACCOUNT_PROD|role=SYSADMIN|database=PROD_|_PROD\b)"; then
  echo "BLOCKED: Command appears to target a production target. Dev only." >&2
  exit 1
fi

# Block secret patterns being echoed/printed
if echo "$COMMAND" | grep -qiE "(password\s*=\s*['\"][^'\"]{4,}|private_key\s*=|SNOWFLAKE_PASSWORD|AWS_SECRET)"; then
  echo "BLOCKED: Command contains or exposes a secret. Use .env file instead." >&2
  exit 1
fi

exit 0

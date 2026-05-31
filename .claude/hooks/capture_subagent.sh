#!/usr/bin/env bash
# SubagentStop: capture subagent output into the audit trail.
TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
AGENT="${CLAUDE_SUBAGENT_NAME:-unknown}"
echo "${TIMESTAMP} | subagent=${AGENT} | stop" >> audit.log

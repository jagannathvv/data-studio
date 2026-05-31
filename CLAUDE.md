# Data Studio — operating rules

## What we are building
A source-agnostic, target-agnostic data engineering studio. The canonical spec (IR) is the
ONLY stable contract. Source adapters and target compilers are plugins that conform to it.
Snowflake is the first target; Postgres-in-Docker the first source; DuckDB the local dev target.

## Non-negotiables
- The LLM proposes; deterministic compilers and hooks dispose. Everything lands in git first.
- NEVER execute against a production target. Dev database only. The PreToolUse hook enforces this.
- Every field carries a classification tag (PII/PHI/CUI/PUBLIC/INTERNAL). Tags drive masking and log redaction.
- No silent data loss: bad records are quarantined with a reason code, never dropped.
- The IR is target-neutral and a superset. Compilers map features to native primitives or
  degrade gracefully WITH a surfaced warning. Never bake target-specific assumptions into the IR.

## Dev loop
- Inner loop compiles to DuckDB (fast, local, zero cloud cost). Real check compiles to Snowflake on a zero-copy clone.
- Golden-file tests pin IR -> compiled SQL. A diff in output must be intentional and reviewed.
- Run `pytest packages/` before any commit.

## Workflow
- Select a skill before acting. Delegate bounded work to the right subagent.
- After a milestone, distill repeatable steps into a new skill. Add eval cases for it.

## Where things live
- IR schema:       packages/spec/
- Source adapters: packages/adapters/
- Compilers:       packages/compilers/
- Control plane:   packages/control-plane/
- Skills:          .claude/skills/
- Subagents:       .claude/agents/
- Hooks:           .claude/hooks/  (wired via .claude/settings.json)
- Evals/golden:    evals/golden/
- Docker source:   docker/

## Compiler interface (every compiler must implement)
compile(spec) -> CompiledArtifacts
deploy(artifacts, env) -> None
run() -> dict
status() -> dict
capabilities() -> TargetCapabilities

## Adapter interface (every adapter must implement)
discover(table) -> SourceProfile
extract(table, mode) -> Generator[dict]
capabilities() -> SourceCapabilities

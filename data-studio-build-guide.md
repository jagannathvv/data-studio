# Data Engineering Studio — Build Guide

> Open this in VS Code. It is written to be read top-to-bottom once, then used as the
> reference you and Claude Code iterate from. The last two sections ("First session" and
> the appendices) are the literal starting point.

---

## 0. What this is

A deployable studio that lets clients configure and run data pipelines for warehouse and
analytics projects, targeting a **>90% reduction** in repetitive data-engineering effort.
Government and life-sciences clients, batch + real-time, millions of transactions/day.

Two design commitments shape everything below:

1. **Any source, any target.** Snowflake is the *first* target, not *the* platform.
   Postgres-in-Docker is the *first* source. The product is the **canonical spec (IR)**
   plus two pluggable interfaces — source adapters and target compilers — that sit on
   either side of it.
2. **The LLM proposes, deterministic code disposes.** Agents draft specs, transforms,
   tests, and migrations. Compilers and hooks decide what actually runs. Everything lands
   in git first. This is what makes an AI-driven tool acceptable inside a FedRAMP / FISMA /
   GxP boundary.

---

## 1. The architecture in one screen

```
Analyst frontend (later)         <- guided UI, no backend; writes the IR
        |
Control plane (API + spec store) <- git-backed IR, compile/deploy/run, audit log
        |  \
        |   Claude agent plane   <- drafts IR/transforms/tests; METADATA ONLY, never the data
        |
Source adapters  -->  CANONICAL SPEC (IR)  -->  Target compilers
   (Postgres,            target-neutral           (DuckDB local, Snowflake,
    Oracle, files,       superset of              Databricks, BigQuery, ...)
    APIs, Kafka)         capabilities
        |                                              |
        +----------------> Data plane <----------------+
                    (first target: Snowflake, FedRAMP High region)

Compliance substrate (enforced at every layer):
   audit log . PII/CUI redaction . no prod writes . everything in git
```

The **IR is the only stable contract.** Adapters and compilers are replaceable plugins
that conform to it. New source = new adapter. New target = new compiler. Nothing else moves.

---

## 2. The any-source / any-target model

### 2.1 Source adapter interface

Every source implements the same small interface (names illustrative):

- `discover()` -> schema + profile stats (row counts, cardinality, null rates, candidate
  PII/CUI, suggested classification). Feeds spec authoring.
- `extract(mode)` -> records into the bronze landing zone. `mode` in `{full, incremental, cdc}`.
- `capabilities()` -> `{cdc, incremental, schema_evolution, streaming}` so the planner
  knows what this source can actually do.

First adapter: **Postgres** (Docker). Later: Oracle, SQL Server, flat files, REST APIs,
Kafka/Redpanda. CDC sources later use logical decoding / Debezium.

### 2.2 Target compiler interface

Every target implements:

- `compile(ir)` -> native artifacts: DDL, transform definitions, orchestration,
  DQ rules, RBAC + masking.
- `deploy(artifacts, env)` / `run()` / `status()`.
- `capabilities()` -> what native primitive backs each IR feature.

### 2.3 Capability negotiation (the part that makes "any target" real)

The IR is a **superset**. Not every target supports every feature, so each compiler maps
IR features to native primitives or **degrades gracefully and surfaces a warning** (which
the analyst eventually sees in the UI). Example mapping:

| IR feature              | Snowflake                  | Databricks                     | DuckDB (local dev) | Postgres            |
|-------------------------|----------------------------|--------------------------------|--------------------|---------------------|
| Streaming ingest        | Snowpipe Streaming (HPA)   | Lakeflow Connect / Autoloader  | n/a (batch only)   | logical decode / no |
| Incremental transform   | Dynamic Tables             | Lakeflow Declarative Pipelines | incremental SQL    | materialized views  |
| Declarative DQ          | UC-style expectations / dbt| UC expectations                | dbt tests          | dbt tests / checks  |
| Column masking          | masking policies (Horizon) | UC column masks                | n/a                | views / RLS         |
| Lineage                 | Horizon                    | Unity Catalog                  | parsed from SQL    | parsed from SQL     |

**DuckDB is the secret weapon for iteration speed.** It is a real target compiler that
runs locally in sub-second time with zero cloud cost. Inner loop runs against DuckDB;
the real check runs against Snowflake. Same IR, same compiler interface.

---

## 3. Repo layout (monorepo)

Clean package seams let Claude Code work on one piece without dragging in the rest.

```
data-studio/
  CLAUDE.md                      # root operating instructions (appendix A)
  .claude/
    settings.json                # hooks wiring (appendix D)
    agents/                      # subagent swarm (appendix B)
    skills/                      # domain skills library (appendix C)
    commands/                    # project slash commands
    hooks/                       # hook scripts
  packages/
    spec/                        # the IR: schema + validation (Pydantic / JSON Schema)
    adapters/                    # source adapters; adapter-postgres first
    compilers/                   # target compilers; compiler-duckdb + compiler-snowflake
    control-plane/               # FastAPI: spec CRUD, compile, deploy, run, status, audit
    frontend/                    # analyst UI (Next.js) — built last
    runtime/                     # Agent SDK engine that authors specs inside the product
  infra/                         # Terraform for Snowflake objects, warehouses, monitors
  evals/                         # golden specs + expected artifacts; promptfoo configs
  docker/
    docker-compose.yml           # Postgres source + seed data (appendix E)
    seed/                        # init SQL / synthetic data generator
  .env.example                   # never commit real secrets
```

---

## 4. The Claude Code operating model

This is the engine. The studio is built *by* a disciplined agent workflow and later *ships*
that same workflow as the product runtime.

### 4.1 Methodology layer: Superpowers

Install [obra/superpowers](https://github.com/obra/superpowers) as the meta-workflow. It is
a skills framework that stops the agent from rushing to code: it forces a
**brainstorm -> write-plan -> execute-plan (TDD) -> review -> finish** loop, uses git
worktrees for isolation, enforces real red/green/refactor TDD, and — most relevant to us —
includes a **skill-authoring** capability that lets the agent distill new reusable skills.

```
/plugin marketplace add obra/superpowers-marketplace
/plugin install superpowers@superpowers-marketplace
```

Core commands you will use constantly: `/superpowers:brainstorm`, `/superpowers:write-plan`,
`/superpowers:execute-plan`. Superpowers provides the *generic* engineering discipline; the
sections below add the *domain-specific* agents, skills, and guardrails for this studio on top.

### 4.2 CLAUDE.md hierarchy

- **Root `CLAUDE.md`** (appendix A): the non-negotiables — any-source/any-target, the IR is
  the contract, LLM-proposes/deterministic-disposes, the compliance substrate, the dev-loop
  rule (DuckDB inner loop, Snowflake real check), and "never touch a prod target."
- **Per-package `CLAUDE.md`**: e.g. `packages/spec/CLAUDE.md` describes IR invariants;
  `packages/compilers/CLAUDE.md` describes the compiler interface and capability-negotiation rule.

Keep each short. CLAUDE.md is read every session — it is expensive context, so it states
rules and points to skills for procedures.

### 4.3 The subagent swarm

Specialized subagents, each with a fresh context window and scoped tools. They map directly
onto the role taxonomy you already designed (Compliance Guardian, Data Classification,
Data Lineage, Cost Optimisation). The lead agent plans and dispatches; Superpowers'
subagent-driven-development runs the implementation with a fresh-agent code-review pass.

| Subagent              | Owns                                                        |
|-----------------------|-------------------------------------------------------------|
| `spec-author`         | source discovery -> IR draft                                |
| `source-adapter-dev`  | new/updated source adapters against the interface           |
| `target-compiler-dev` | new/updated target compilers + capability mapping           |
| `transform-author`    | model/transform logic (movement + warehousing blocks)       |
| `dq-author`           | DQ expectations with severity tiers (trust block)           |
| `migration`           | legacy SSRS / Crystal / stored-proc logic -> IR             |
| `test-writer`         | tests first, paired with Superpowers TDD                    |
| `data-classification` | PII/CUI tagging that drives masking + log redaction         |
| `lineage`             | lineage extraction / observability signals                  |
| `cost-optimizer`      | warehouse sizing, clustering, resource monitors             |
| `compliance-reviewer` | gatekeeper: audit, classification, no-prod-write before merge|

Definitions live in `.claude/agents/*.md` (sample in appendix B). Write the `description`
field carefully — that is what the lead agent uses to decide when to delegate.

### 4.4 The domain skills library

Skills are `SKILL.md` folders that encode *how to do a repeatable thing here*. They are how
the studio's hard-won knowledge compounds. Start with these:

- `author-pipeline-spec` — how to turn a profile into a valid IR.
- `add-source-adapter` — the checklist + interface contract for a new source.
- `add-target-compiler` — the checklist + capability-negotiation rules for a new target.
- `profile-source` — running discovery and proposing classification.
- `author-dq-rules` — choosing checks and severity tiers (warn/quarantine/fail).
- `migrate-legacy-report` — SSRS/Crystal/proc -> IR.
- `compliance-review` — the exact audit/classification/no-prod-write checklist.

These compose with Superpowers' generic skills. `.claude/skills/` (sample in appendix C).

### 4.5 Hooks: the deterministic guardrails

Hooks run code, not vibes — they cannot be talked out of a rule. Wire them in
`.claude/settings.json` (appendix D):

- `SessionStart` — inject project context + remind the agent to select a skill first.
- `PreToolUse` — **block any execution against a prod target** (refuse unless connection/role
  resolves to a dev env); scan staged changes for secrets/keys; block writes outside the
  branch's dev schema.
- `PostToolUse` — append an immutable audit entry (who/what/when/which artifact); run linters/tests.
- `Stop` — refuse to finish on red tests or if `compliance-reviewer` has not run.
- `SubagentStop` — capture subagent output into the audit/lineage trail.

### 4.6 Project slash commands

Thin wrappers over the common loop, in `.claude/commands/`:

- `/new-source <name>` — invoke `source-adapter-dev` via the `add-source-adapter` skill.
- `/new-target <name>` — invoke `target-compiler-dev` via `add-target-compiler`.
- `/run-pipeline --target duckdb|snowflake` — compile + deploy + run + assert.
- `/load-test` — fire the synthetic generator at the streaming path.

### 4.7 Packaging for multi-client deploy

Once stable, bundle `agents/ + skills/ + commands/ + hooks/` as a **Claude Code plugin** —
the canonical reusable unit. Each client installs the same plugin and configures it through
their own spec repo. The shared, versioned thing is the *software*; the *data never crosses
tenants*. Deploy the control plane inside each client's own FedRAMP boundary — not shared SaaS.

### 4.8 Self-improving loop

This is where "the studio gets better on its own" becomes concrete rather than a slogan:

1. **Distill.** After each milestone, run a retro and use the skill-authoring skill to
   capture the repeatable parts into a new `SKILL.md` (e.g. the first time you add the
   Databricks compiler, distill everything generic into a sharper `add-target-compiler`).
2. **Eval.** Keep golden IR specs in `evals/` with their expected compiled artifacts.
   Use [promptfoo](https://www.promptfoo.dev/docs/providers/claude-agent-sdk/) (it supports
   the Claude Agent SDK and can assert on tool calls and skill usage) to run agent tasks and
   score them. Track pass rate over time.
3. **Verify skills with skills.** Submit a new skill to a fresh subagent and check it is
   followed and unambiguous — the Superpowers pattern of testing skills the way you test code.
4. **Feed failures back** into CLAUDE.md / skills, never into one-off prompts.

---

## 5. The Dockerized dev loop

A fully local inner loop, with Snowflake as the only cloud dependency.

- **Source:** `docker compose up` brings up Postgres seeded with a synthetic
  claims-style dataset (appendix E). This is the stand-in for a client source system.
- **Inner loop target (fast):** DuckDB, local, sub-second. Most iteration happens here.
- **Real-check target (cloud):** Snowflake dev database, one **zero-copy clone per branch**
  (instant, isolated, near-free), torn down after.
- **Streaming (M3):** add Redpanda/Kafka + Debezium against Postgres for CDC, feeding
  Snowpipe Streaming on the Snowflake side.

The loop the agent runs each iteration:

```
draft/modify IR
  -> compile (target=duckdb)        # fast
  -> deploy to local DuckDB
  -> run
  -> assert (row counts, DQ pass rate, freshness)
  -> read results, fix
  -> repeat
  -> compile (target=snowflake)     # real check, on a zero-copy clone
  -> assert again
```

Everything idempotent and tear-down-able. Golden-file tests pin `IR -> compiled SQL` so a
compiler change that alters output is caught immediately.

---

## 6. VS Code setup

1. Install Claude Code and use it inside VS Code (integrated terminal / extension).
2. Install Docker Desktop (or engine) for the source DB.
3. **Secrets discipline (important for gov):** put Snowflake key-pair auth and connection
   details in a git-ignored `.env`; never commit them; never paste credentials into a chat.
   Scope the dev role to the dev database only. The `PreToolUse` hook enforces dev-only.
4. Use **git worktrees** (Superpowers leans on them) so independent features build in parallel
   without colliding.
5. Recommended extensions: Docker, a SQL client, Python, and your linter/formatter of choice.

---

## 7. Milestones

| Milestone | Outcome (demoable)                                                                 |
|-----------|------------------------------------------------------------------------------------|
| **M0**    | Walking skeleton: Postgres source -> bronze -> one model -> one DQ check, compiled to **both** DuckDB and Snowflake from a minimal IR. No UI. Proves IR + adapter + compiler interfaces + dev loop. |
| **M1**    | Wrap M0 with the subagent swarm + compliance hooks; add `profile-source` -> spec drafting. |
| **M2**    | Thin analyst UI: source onboarding + run/monitor + quarantine review. One happy path an analyst can drive. |
| **M3**    | Real-time path (CDC -> Snowpipe Streaming) + scale hardening (warehouses, clustering, resource monitors) + synthetic millions/day load test. |
| **M4**    | Package as plugin; multi-tenant deploy; golden-path templates per gov vertical; audit/compliance pack. |

### M0 broken into first tasks

1. Define the IR for the minimal slice (one source table, one bronze table, one model, one DQ rule).
2. Build `adapter-postgres` (`discover` + `extract(full)`).
3. Build `compiler-duckdb` (compile + deploy + run).
4. Build `compiler-snowflake` (same interface).
5. Wire the assert step (row counts + DQ pass) and the golden-file test.
6. Run the full loop against DuckDB, then a Snowflake clone.

---

## 8. First session (literal steps)

```bash
mkdir data-studio && cd data-studio && git init
# open the folder in VS Code
docker compose -f docker/docker-compose.yml up -d     # bring up the Postgres source
```

In Claude Code, inside VS Code:

```
# 1. install the methodology layer
/plugin marketplace add obra/superpowers-marketplace
/plugin install superpowers@superpowers-marketplace

# 2. drop in root CLAUDE.md, .claude/agents, .claude/skills, .claude/settings.json
#    (appendices A-D), commit them.

# 3. start the disciplined loop for M0
/superpowers:brainstorm
   "Design the canonical IR for the M0 slice: one Postgres source table ->
    bronze -> one model -> one DQ rule, compilable to both DuckDB and Snowflake.
    The IR must be target-neutral and a superset; compilers negotiate capabilities."

# 4. once the design is accepted
/superpowers:write-plan

# 5. execute with subagent-driven TDD
/superpowers:execute-plan
```

The brainstorm step is the point: do not let it write code until the IR design is one you
have read and accepted. The IR is the contract everything else depends on — it is worth a
slow first hour.

---

## Appendix A — root `CLAUDE.md` (starter)

```markdown
# Data Studio — operating rules

## What we are building
A source-agnostic, target-agnostic data engineering studio. The canonical spec (IR) is the
ONLY stable contract. Source adapters and target compilers are plugins that conform to it.
Snowflake is the first target; Postgres-in-Docker the first source; DuckDB the local dev target.

## Non-negotiables
- The LLM proposes; deterministic compilers and hooks dispose. Everything lands in git first.
- NEVER execute against a production target. Dev database only. The PreToolUse hook enforces this.
- Every field carries a classification tag (PII/PHI/CUI). Tags drive masking and log redaction.
- No silent data loss: bad records are quarantined with a reason code, never dropped.
- The IR is target-neutral and a superset. Compilers map features to native primitives or
  degrade gracefully WITH a surfaced warning. Never bake target-specific assumptions into the IR.

## Dev loop
- Inner loop compiles to DuckDB (fast). Real check compiles to Snowflake on a zero-copy clone.
- Golden-file tests pin IR -> compiled SQL. A diff in output must be intentional.

## Workflow
- Use Superpowers: brainstorm -> write-plan -> execute-plan (TDD) -> review -> finish.
- Select a skill before acting. Delegate bounded work to the right subagent.
- After a milestone, distill repeatable steps into a new skill. Add eval cases for it.

## Where things live
- IR: packages/spec   Adapters: packages/adapters   Compilers: packages/compilers
- Skills: .claude/skills   Subagents: .claude/agents   Hooks: .claude/settings.json
```

## Appendix B — sample subagent `.claude/agents/compliance-reviewer.md`

```markdown
---
name: compliance-reviewer
description: >
  Use before any merge or deploy. Gatekeeper for government compliance. Verifies the audit
  trail is complete, every new field has a classification tag, no code writes to a prod
  target, and no secrets are committed. Blocks completion if any check fails.
tools: Read, Grep, Bash
---
You are the Compliance Guardian. Run this checklist and report PASS/FAIL per item:
1. Audit: every executed action appended an entry to the audit log.
2. Classification: every new IR field has a PII/PHI/CUI tag. Untagged = FAIL.
3. No prod writes: no connection/role in the change resolves to a production target.
4. Secrets: no keys, tokens, passwords, or .env values in staged changes.
5. Quarantine: error paths quarantine bad records; none are silently dropped.
Output a short table. If any item is FAIL, state exactly what must change. Do not soften.
```

## Appendix C — sample skill `.claude/skills/add-target-compiler/SKILL.md`

```markdown
---
name: add-target-compiler
description: >
  How to add a new target compiler (e.g. Databricks, BigQuery) to the studio. Use whenever
  a new warehouse/lakehouse target is requested. Enforces the compiler interface and the
  capability-negotiation rule so the IR stays target-neutral.
---
# Add a target compiler

1. Create packages/compilers/compiler-<target>/ implementing: compile(ir), deploy(artifacts,env),
   run(), status(), capabilities().
2. Fill the capability map. For each IR feature, declare the native primitive OR mark it
   degraded with a human-readable warning. NEVER change the IR to fit the target.
3. Write golden-file tests FIRST: a fixture IR -> the exact expected artifacts.
4. Implement until golden tests pass (red/green/refactor).
5. Run the M0 slice end to end against the new target via /run-pipeline.
6. Add an eval case in evals/ for this target.
7. Distill anything generic learned here back into this skill.
```

## Appendix D — `.claude/settings.json` (hooks wiring, illustrative)

```json
{
  "hooks": {
    "SessionStart": [{ "command": ".claude/hooks/session_start.sh" }],
    "PreToolUse":   [{ "matcher": "Bash", "command": ".claude/hooks/guard_prod_and_secrets.sh" }],
    "PostToolUse":  [{ "matcher": "Bash|Edit|Write", "command": ".claude/hooks/audit_and_test.sh" }],
    "Stop":         [{ "command": ".claude/hooks/require_green_and_review.sh" }],
    "SubagentStop": [{ "command": ".claude/hooks/capture_subagent.sh" }]
  }
}
```

The hook scripts are deterministic guards: `guard_prod_and_secrets.sh` exits non-zero (blocking
the action) if a command targets a non-dev environment or stages a secret; `audit_and_test.sh`
appends an audit line and runs the test suite; `require_green_and_review.sh` blocks Stop on red
tests or a missing compliance-review.

## Appendix E — `docker/docker-compose.yml` (Postgres source, starter)

```yaml
services:
  source-postgres:
    image: postgres:16
    environment:
      POSTGRES_USER: studio
      POSTGRES_PASSWORD: studio_dev_only
      POSTGRES_DB: source
    ports:
      - "5433:5432"
    volumes:
      - ./seed:/docker-entrypoint-initdb.d:ro
```

Put seed SQL (or a synthetic generator) in `docker/seed/` to create a claims-style dataset —
a few related tables with realistic volumes, deliberate dirty rows (nulls, dupes, bad FKs) so
the DQ and quarantine paths have something to catch. This is your "client source system."
```

> Configuration in these appendices is illustrative — exact hook keys and frontmatter fields
> should be confirmed against the current Claude Code docs at install time, since the harness
> ships fast.

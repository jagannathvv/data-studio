---
name: author-pipeline-spec
description: >
  How to turn a SourceProfile (from discover()) into a valid PipelineSpec IR. Used when
  onboarding a new source table or drafting a pipeline for review.
---
# Author a pipeline spec

1. Run `discover()` on the source adapter to get a SourceProfile.
2. Delegate classification to the `data-classification` subagent.
3. Delegate DQ rule drafting to the `dq-author` subagent.
4. Assemble a PipelineSpec JSON:
   - source: adapter, connection_ref, table, load_mode, primary_key
   - bronze: table name = `raw_<source_table>`, schema_evolution = "additive"
   - models: at minimum one SELECT * with typed field list
   - dq_rules: at minimum PK not_null + row_count_gt(0)
5. Validate with `python -c "from spec.ir import PipelineSpec; import json; PipelineSpec(**json.load(open('spec.json')))"`.
6. Write to `evals/golden/<pipeline_name>/spec.json` for traceability.
7. Present to the human for review before any compile or deploy step.

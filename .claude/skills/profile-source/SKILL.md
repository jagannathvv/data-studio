---
name: profile-source
description: >
  How to run source discovery and propose field classification. First step in onboarding
  any new source table.
---
# Profile a source

1. Ensure the source adapter is running (docker compose up if local).
2. Instantiate the adapter with connection details from the .env.
3. Call `adapter.discover(table_name)` — this returns a SourceProfile.
4. Print or save the profile as JSON.
5. Delegate classification to `data-classification` subagent.
6. Review candidate PII/CUI fields — flag anything the agent marked REVIEW_REQUIRED.
7. Pass the classified profile to `author-pipeline-spec`.

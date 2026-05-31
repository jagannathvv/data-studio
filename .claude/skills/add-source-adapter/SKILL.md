---
name: add-source-adapter
description: >
  How to add a new source adapter (Oracle, SQL Server, flat files, REST APIs, Kafka).
  Enforces the adapter interface so the IR stays source-neutral.
---
# Add a source adapter

1. Create `packages/adapters/adapter-<source>/` implementing `BaseAdapter`:
   `discover(table)`, `extract(table, mode)`, `capabilities()`.
2. `discover()` must return a `SourceProfile` with row counts, cardinality, null rates,
   and candidate PII/CUI flags for every field.
3. `extract()` must yield dicts row-by-row (not load into memory). Support at minimum `full`.
   Mark `incremental` and `cdc` in capabilities() only if actually implemented.
4. Write tests first: mock the connection, assert SourceProfile shape and extract output.
5. Add a docker-compose service for the source if it needs a local daemon.
6. Add a discover fixture to `evals/golden/<source>/` for eval regression.

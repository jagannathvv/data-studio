---
name: author-dq-rules
description: >
  How to choose DQ checks and assign severity tiers (warn/quarantine/fail) for a model.
---
# Author DQ rules

Severity tiers:
- **fail**: pipeline halts. Use for PK nullability, PK uniqueness.
- **quarantine**: bad rows routed to `<table>_quarantine` with reason_code. Use for FK violations, out-of-range dates.
- **warn**: pipeline continues, alert surfaced. Use for value-set checks, soft range limits.

Minimum set for any table:
- `not_null` on every primary_key field → severity: fail
- `row_count_gt(0)` on the table → severity: fail
- `unique` on primary_key (composite if needed) → severity: fail

For financial/claims tables add:
- `min_value(0)` on amount fields → severity: warn
- `accepted_values` on status/type fields → severity: quarantine

Output JSON matching the DQRule model from packages/spec/src/spec/ir.py.

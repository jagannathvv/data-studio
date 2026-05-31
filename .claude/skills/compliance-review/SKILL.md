---
name: compliance-review
description: >
  The exact compliance checklist to run before any merge or deploy. Mandatory for
  government (FedRAMP/FISMA/GxP) contexts.
---
# Compliance review checklist

Run the `compliance-reviewer` subagent, which checks:
1. Audit trail complete (every action logged).
2. All IR fields have classification tags.
3. No prod-target connections in changed code.
4. No secrets in staged diff.
5. Error paths quarantine bad records.

If all pass: approve.
If any fail: state exactly what must change. Do not merge.

---
name: add-target-compiler
description: >
  How to add a new target compiler (e.g. Databricks, BigQuery) to the studio. Use whenever
  a new warehouse/lakehouse target is requested. Enforces the compiler interface and the
  capability-negotiation rule so the IR stays target-neutral.
---
# Add a target compiler

1. Create `packages/compilers/compiler-<target>/` with `src/compiler_<target>/compiler.py`
   implementing: `compile(spec)`, `deploy(artifacts, env)`, `run()`, `status()`, `capabilities()`.
2. Fill the capability map in `capabilities()`. For each IR feature declare the native
   primitive OR mark it degraded with a human-readable warning string.
   NEVER change the IR to fit the target.
3. Write golden-file tests FIRST in `packages/compilers/compiler-<target>/tests/`:
   load a fixture IR, call `compile()`, assert the output matches `evals/golden/<target>/`.
4. Implement until golden tests are green (red → green → refactor).
5. Run the M0 slice end to end: `python -m control_plane.runner --target <target>`.
6. Add an eval case in `evals/golden/<target>/` for this target.
7. Distill anything generic learned here back into this skill.

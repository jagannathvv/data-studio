---
name: new-target
description: Add a new target compiler. Invokes target-compiler-dev via the add-target-compiler skill.
---
Invoke the `target-compiler-dev` subagent following the `add-target-compiler` skill.
Target name: $ARGUMENTS
Steps:
1. Create packages/compilers/compiler-$ARGUMENTS/
2. Implement BaseCompiler (compile, deploy, run, status, capabilities)
3. Fill capability map
4. Write golden-file tests first
5. Run pytest

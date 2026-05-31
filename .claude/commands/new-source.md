---
name: new-source
description: Onboard a new source adapter. Invokes source-adapter-dev via the add-source-adapter skill.
---
Invoke the `source-adapter-dev` subagent following the `add-source-adapter` skill.
Source name: $ARGUMENTS
Steps:
1. Create packages/adapters/adapter-$ARGUMENTS/
2. Implement BaseAdapter (discover, extract, capabilities)
3. Write tests first
4. Run pytest

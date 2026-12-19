---
description: Show what a token saver would really take off your Claude Code bill, from your own history
disable-model-invocation: true
argument-hint: "[--since 30d] [--project NAME]"
---

Run this with the Bash tool and show its output as it is, in a code block:

```sh
"${CLAUDE_PLUGIN_ROOT}/scripts/sidechain" check --no-color $ARGUMENTS
```

Without Bash, use `sidechain.cmd` in the same folder. Don't use another `sidechain` found on the PATH; it can be an older version.

Then say in two or three plain sentences what stands out and which one change is worth making first. Use only numbers from the output. Dollars are API list prices, not what a subscription charges. If the savings are small, say so.

For more detail, run the same command with `audit` in place of `check`.

---
description: "Review how the loop's agents are performing (token waste, retry loops, blockers) and fix the cause"
allowed-tools: ["Read", "Glob", "Grep", "Bash", "Edit"]
---

# Agent performance

`$ARGUMENTS`: empty, a number of days, or an agent type.

```bash
python3 .claude/tools/agent_perf.py --since 7
python3 .claude/tools/agent_perf.py --agent implementer --top 15
```

The script reads subagent transcripts and prints aggregates only. There are four signals, each with its fix:

| Signal | Fix |
|---|---|
| Blockers: permission denials, missing binaries, timeouts, conflicts | Fix the environment. A permission rule is Edwin's to add, so tell him. |
| Repeated identical calls (a retry loop) | Tell the agent what to do when that call fails. |
| High tool-result bytes | Tell it to grep or `head` instead of reading whole files. |
| Many turns, few tool calls | Sharpen the spec. |

Also check the worktree count (`git worktree list | wc -l`) and remove merged, clean ones.

Report real numbers, the one change you made and why (so the next review can attribute it), and anything that needs Edwin.

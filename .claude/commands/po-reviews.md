---
description: "Batch PO review: run po-review on each in-review PR that lacks one"
allowed-tools: ["Read", "Glob", "Grep", "Bash", "Agent", "SendMessage"]
---

# Batch: /po-review

Find PRs at `status:in-review` with no `PO Review` on their issue since the last push. Dispatch one agent per item running `/po-review`, in its own worktree, within the five-agent cap in `.claude/dev-loop.md` (count the agents already running). Collect the four-line reports and summarise them: done, blocked, and decisions needed with recommendations. Batch agents never merge.

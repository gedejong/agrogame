---
description: "Batch address review feedback: run dev-address-review on each PR with requested changes"
allowed-tools: ["Read", "Glob", "Grep", "Bash", "Agent", "SendMessage"]
---

# Batch: /dev-address-review

Find open PRs whose latest review requests changes or whose PO review says REVISE. Dispatch one agent per item running `/dev-address-review`, in its own worktree, within the five-agent cap in `.claude/dev-loop.md` (count the agents already running). Collect the four-line reports and summarise them: done, blocked, and decisions needed with recommendations. Batch agents never merge.

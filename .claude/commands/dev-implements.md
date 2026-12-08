---
description: "Batch implement: pick the top unblocked to-do issues and run dev-implement on each"
allowed-tools: ["Read", "Glob", "Grep", "Bash", "Agent", "SendMessage"]
---

# Batch: /dev-implement

Find `status:to-do` issues with no open PR, by the order in `.claude/dev-loop.md` (priority, phase, dependencies merged), choosing ones that do not touch the same files. Dispatch one agent per item running `/dev-implement`, in its own worktree, within the five-agent cap in `.claude/dev-loop.md` (count the agents already running). Collect the four-line reports and summarise them: done, blocked, and decisions needed with recommendations. Batch agents never merge.

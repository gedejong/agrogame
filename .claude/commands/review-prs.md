---
description: "Batch tech review: run review-pr on each open PR that lacks a current technical review"
allowed-tools: ["Read", "Glob", "Grep", "Bash", "Agent", "SendMessage"]
---

# Batch: /review-pr

Find non-draft PRs with no `Tech Review` since the last push. Dispatch one agent per item running `/review-pr`, in its own worktree, within the five-agent cap in `.claude/dev-loop.md` (count the agents already running). Collect the four-line reports and summarise them: done, blocked, and decisions needed with recommendations. Batch agents never merge.

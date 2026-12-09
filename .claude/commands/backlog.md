---
description: "Show project status: open PRs, issues by status, blocked work, and what to pick next"
allowed-tools: ["Bash", "Grep"]
---

# Backlog status

`$ARGUMENTS`: an optional focus area.

Gather:
- open PRs with CI, merge state and review status (`gh pr list --json number,title,isDraft,mergeStateStatus,statusCheckRollup,reviewDecision`);
- issues by status label (in-progress, in-review, in-test, to-do, to-refine), plus `priority:high`;
- main's latest CI.

Report a 30-second scan:
1. what can merge now;
2. what waits for review;
3. what is blocked, and on which issue or which decision of Edwin's;
4. the next highest-value unblocked item, per the order in `.claude/dev-loop.md`.

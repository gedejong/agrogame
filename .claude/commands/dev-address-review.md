---
description: "Address PR review feedback: fix the blocking items, push, reply"
allowed-tools: ["Read", "Write", "Edit", "Glob", "Grep", "Bash", "Agent"]
---

# Address review feedback

`$ARGUMENTS`: a PR number. Shared rules are in `.claude/dev-loop.md`.

1. Read the reviews, inline comments, PR comments and the linked issue's latest comments (`gh pr view <n> --comments`; `gh api repos/gedejong/agrogame/pulls/<n>/comments`).
2. Fix every blocking item at its cause, never by weakening a test or threshold. Non-blocking notes are your call; take the cheap ones.
3. If you disagree with a blocking item, reply with evidence in the thread and report to the manager instead of complying silently.
4. If `main` has moved, merge it in (no force-push) and re-run what it affects. Re-run the targeted tests and gates, plus `/visual-check` for client changes.
5. Push, reply to each thread with what changed (commit SHA), and report in four lines.

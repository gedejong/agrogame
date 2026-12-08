---
description: "Execute an issue's Validation Plan against its PR and record the result; the manager (or Edwin) merges"
allowed-tools: ["Read", "Glob", "Grep", "Bash", "Agent", "WebFetch"]
---

# Validate (and merge)

`$ARGUMENTS`: a PR or issue number. Shared rules, the merge gate and the "Edwin decides" list are in `.claude/dev-loop.md`.

1. Confirm: base `main`; mergeable; the issue at `status:in-test` with both a `Tech Review — Approve` and a `PO Review — ACCEPT` on record.
2. Check CI honestly: green on the head commit, no reruns, no skipped jobs that should have run, and no overlapping merge since the run.
3. Run the Validation Plan for real in a worktree at the PR head, including `test_realism.py` for science changes and `/visual-check` for player-visible ones. Quote the numbers.
4. Check each criterion against the diff, not the description: met or not, with evidence.
5. Post a `## Validation` comment on the PR with the CI notes, the plan's real output, the criteria table and a verdict.
6. **A reviewer subagent stops here** and reports "approved, validated". **The manager**, or Edwin running this by hand, then applies the dev loop's merge gate and runs `gh pr merge <n> --merge --delete-branch` and `gh issue edit <issue> --remove-label status:in-test --add-label status:done`. Anything on the "Edwin decides" list escalates instead, with the PR left open.

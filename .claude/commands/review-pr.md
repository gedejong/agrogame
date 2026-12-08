---
description: "Technical PR review: correctness, science fidelity, architecture, tests, regressions, docs"
allowed-tools: ["Read", "Glob", "Grep", "Bash", "Agent", "WebFetch"]
---

# Technical review

`$ARGUMENTS`: a PR number. Load `review-craft` first: only what would actually go wrong blocks. Shared rules are in `.claude/dev-loop.md`.

1. Read the PR body, the full diff, existing comments, and each changed file in full. For changed symbols with many consumers, `graphify query "what depends on <Symbol>"` shows what lies outside the diff.
2. Look for:
   - **Correctness:** equations faithful to the cited source, units, edge cases (zero, empty, saturation), state leaking across seasons or patches.
   - **Architecture:** `*Params`/`*State`, ADR-008 layering (`lint-imports`), ADR-010 phase order, declared runtime memory (#585, #616), event contracts.
   - **Tests:** each new path is asserted with tight, cited bounds, and mutation makes them fail.
   - **Regressions:** behaviour other modules or the client rely on; performance in per-day hot paths.
   - **Docs:** `docs/` pages, `docs/api.md` and `mkdocs.yml` stay true to the change.
   - **Client:** for a player-visible change, `/visual-check` shows it where the refinement says.
3. Post the review:
   - approve: `gh pr review <n> --comment` with a body starting `## Tech Review — Approve` (`--approve` fails on the shared account);
   - otherwise: `gh pr review <n> --request-changes` with `## Tech Review — Request Changes` and numbered blocking items, each with a file, a line and the reason.

   Notes go under a separate, explicitly non-blocking heading.
